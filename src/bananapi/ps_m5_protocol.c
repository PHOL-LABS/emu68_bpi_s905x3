// SPDX-License-Identifier: MPL-2.0
// Board-specific implementation of the existing classic PiStorm interface.
#include <stdint.h>
#include "support.h"
#include "M68k.h"
#include "cache.h"
#include "globals.h"
#include "boards.h"
#include "intc.h"
#include "ps_protocol.h"
#include "platform/m5_pistorm.h"
#include "platform/bananapi_m5.h"

struct M5ClassicBus m5_classic_bus;
volatile unsigned char bus_lock;
volatile int housekeeper_enabled;
volatile int ignore_reset;
static uint64_t counter_frequency;

static uint64_t ticks(void* opaque)
{
    (void)opaque;
    uint64_t value;
    __asm__ volatile("mrs %0, CNTPCT_EL0" : "=r"(value));
    return value;
}

void m5BusDelayUs(unsigned int us)
{
    uint64_t start=ticks(NULL);
    uint64_t duration=(counter_frequency*us+999999)/1000000;
    while (ticks(NULL)-start<duration) __asm__ volatile("yield");
}

static void delayUs(void* opaque, unsigned int us)
{
    (void)opaque;
    m5BusDelayUs(us);
}

static uint32_t readReg(void* opaque, uintptr_t address)
{
    (void)opaque;
    __asm__ volatile("dsb sy" ::: "memory");
    return rd32le(bpiM5PeripheralAddress(address));
}

static void writeReg(void* opaque, uintptr_t address, uint32_t value)
{
    (void)opaque;
    wr32le(bpiM5PeripheralAddress(address),value);
    __asm__ volatile("dsb sy" ::: "memory");
}

void m5BusStop(const char* reason)
{
    housekeeper_enabled=0;
    m5BusQuiesce(&m5_classic_bus);
    kprintf("[NB] STOP: %s\n",reason);
    if (m5_classic_bus.error) {
        kprintf("[NB] stage=%04x reg=%08lx expected=%08x observed=%08x mask=%08x bus=%06x\n",
                m5_classic_bus.error,m5_classic_bus.reg,m5_classic_bus.expected,
                m5_classic_bus.observed,m5_classic_bus.mask,m5_classic_bus.last_address);
    }
    kprintf("[NB] RESET assertion and GPIO/clock cleanup attempted; power OFF before retry. Scratch may be changed.\n");
    for (;;) __asm__ volatile("wfe");
}

void ps_setup_protocol(void)
{
    __asm__ volatile("mrs %0, CNTFRQ_EL0" : "=r"(counter_frequency));
    m5_classic_bus.io=(struct M5BusIO){NULL,readReg,writeReg,ticks,delayUs,counter_frequency};
    // Startup checks are outside the real-time path and remain mandatory.
    if (!m5BusSetup(&m5_classic_bus)) m5BusStop("classic bus setup failed");
    for (unsigned int i=0;i<3;i++) {
        static const uintptr_t direction[]={0xff634458,0xff800024,0xff634464};
        static const uintptr_t output[]={0xff63445c,0xff800034,0xff634468};
        m5_classic_bus.gpio_latches[2*i]=readReg(NULL,direction[i]);
        m5_classic_bus.gpio_latches[2*i+1]=readReg(NULL,output[i]);
    }
    m5_classic_bus.data_driving=false;
    m5_classic_bus.optimized=true; // Explicit pre-boot audits compare the live latches.
    kprintf("[NB] M5 native classic bus v1; nominal200MHz; RESET/HALT asserted; JTAG INPUT\n");
}

void ps_reset_state_machine(void)
{
    // Same classic reset request, no firmware load or JTAG activity.
    m5BusRequire(m5BusStatusWrite(&m5_classic_bus,0));
    m5BusDelayUs(30000);
}

unsigned int ps_read_status_reg(void)
{
    uint16_t value;
    m5BusRequire(m5BusStatusRead(&m5_classic_bus,&value));
    return value;
}

void ps_write_status_reg(unsigned int value)
{
    m5BusRequire(m5BusStatusWrite(&m5_classic_bus,value));
}

unsigned int ps_read_8_int(unsigned int address)
{
    uint8_t value;
    m5BusRequire(m5BusRead8(&m5_classic_bus,address,&value));
    return value;
}

unsigned int ps_read_16_int(unsigned int address)
{
    uint16_t value;
    m5BusRequire(m5BusRead16(&m5_classic_bus,address,&value));
    return value;
}

unsigned int ps_read_32_int(unsigned int address)
{
    uint32_t value;
    m5BusRequire(m5BusRead32(&m5_classic_bus,address,&value));
    return value;
}

void ps_write_8_int(unsigned int address, unsigned int value)
{
    m5BusRequire(m5BusWrite8(&m5_classic_bus,address,value));
}

void ps_write_16_int(unsigned int address, unsigned int value)
{
    m5BusRequire(m5BusWrite16(&m5_classic_bus,address,value));
}

void ps_write_32_int(unsigned int address, unsigned int value)
{
    m5BusRequire(m5BusWrite32(&m5_classic_bus,address,value));
}

extern struct M68KState* __m68k_state;

static void invalidate(uint32_t address, unsigned int size)
{
    if (__m68k_state) cache_invalidate_range(ICACHE,address,size);
}

static void blitterWait(uint32_t address, unsigned int size)
{
    if (!__m68k_state || !(__m68k_state->JIT_CONTROL2 & JC2F_BLITWAIT)) return;
    address &= 0xffffff;
    if (address>=0xdff076 || address+size<=0xdff040) return;
    uint64_t start=ticks(NULL);
    while ((ps_read_16_int(0xdff002) & 0x4240)==0x4240) {
        if (ticks(NULL)-start>=2*counter_frequency) m5BusStop("blitter wait timeout");
    }
}

unsigned int ps_read_8(unsigned int address) { return ps_read_8_int(address); }
unsigned int ps_read_16(unsigned int address) { return ps_read_16_int(address); }
unsigned int ps_read_32(unsigned int address) { return ps_read_32_int(address); }

uint64_t ps_read_64(unsigned int address)
{
    uint64_t value;
    m5BusRequire(m5BusRead64(&m5_classic_bus,address,&value));
    return value;
}

uint128_t ps_read_128(unsigned int address)
{
    uint128_t value;
    m5BusRequire(m5BusRead128(&m5_classic_bus,address,&value.hi,&value.lo));
    return value;
}

void ps_write_8(unsigned int address, unsigned int value)
{
    ps_write_8_int(address,value);
    invalidate(address,1);
}

void ps_write_16(unsigned int address, unsigned int value)
{
    blitterWait(address,2);
    ps_write_16_int(address,value);
    invalidate(address,2);
}

void ps_write_32(unsigned int address, unsigned int value)
{
    blitterWait(address,4);
    ps_write_32_int(address,value);
    invalidate(address,4);
}

void ps_write_64(unsigned int address, uint64_t value)
{
    ps_write_32(address,value >> 32);
    ps_write_32(address+4,value);
}

void ps_write_128(unsigned int address, uint128_t value)
{
    ps_write_64(address,value.hi);
    ps_write_64(address+8,value.lo);
}

unsigned int ps_get_ipl_zero(void)
{
    return rd32le(bpiM5PeripheralAddress(0xff634488)) & (1U << 15);
}

extern struct ExpansionBoard** board;
extern struct ExpansionBoard* __boards_start;
extern int board_idx;
extern uint32_t overlay;

void ps_pulse_reset(void)
{
    ignore_reset=1;
    ps_write_status_reg(0);
    m5BusDelayUs(30000);
    ps_write_status_reg(2);
    overlay=1;
    board=&__boards_start;
    board_idx=0;
    m5BusDelayUs(10000);
    ignore_reset=0;
}

void ps_send_reset(void)
{
    if (gic_available()) gic_local_disable();
    ps_pulse_reset();
}

void ps_housekeeper(void)
{
    kprintf("[HKEEP] M5 classic IPL/reset monitor; existing housekeeping core\n");
    for (;;) {
        if (__atomic_load_n(&housekeeper_enabled,__ATOMIC_ACQUIRE)) {
            uint32_t inputs=rd32le(bpiM5PeripheralAddress(0xff634488));
            __m68k_state->INTF.IPL=(inputs & (1U << 15)) ? 0 : 1;
            __asm__ volatile("dmb ishst; sev" ::: "memory");
            // External reset restarts this board through the same EL3 PSCI
            // interface used for M5 startup; no Raspberry Pi watchdog MMIO.
            if (!(rd32le(bpiM5PeripheralAddress(0xff634460)) & (1U << 14)) && !ignore_reset) {
                register uint64_t call __asm__("x0")=0x84000009;
                __asm__ volatile("smc #0" : "+r"(call) : : "x1","x2","x3","memory");
                for (;;) __asm__ volatile("wfe");
            }
        }
        // Poll only the two input registers; never contend for the data bus.
        m5BusDelayUs(5);
    }
}

void wb_init(void) { bus_lock=0; }
uint8_t pistorm_get_model(void) { return PISTORM_MODEL_16; }
void force_pistorm_model(uint8_t model) { (void)model; }
