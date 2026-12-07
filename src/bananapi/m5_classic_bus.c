// SPDX-License-Identifier: MPL-2.0
// Classic EPM240 wire protocol; matching-number M5/PiStorm 40-pin header.
// Legacy checked/timed implementation retained for setup, cleanup and
// reference. Native callers use the inline implementation in m5_bus_native.h.
#define M5_BUS_LEGACY_IMPLEMENTATION 1
#include "platform/m5_classic_bus.h"

#define X_DIR 0xff634458UL
#define X_OUT 0xff63445cUL
#define RD (1U << 15)
#define WR (1U << 16)
#define SELECT (3U << 17)
#define CONTROL (RD | WR | SELECT)
#define TXN (1U << 14)
#define MCLK_F 0xff66001cUL
#define MCLK_PAD 0xff660020UL

static const struct {
    uintptr_t direction, output, input;
    uint32_t data;
} banks[] = {
    { X_DIR, X_OUT, 0xff634460, 0x83fc9 },
    { 0xff800024, 0xff800034, 0xff800028, 0x590 },
    { 0xff634464, 0xff634468, 0xff63446c, 0x20 },
};

static const uint8_t data_bank[16] = {0,0,0,0,0,0,0,0,2,0,1,1,1,1,0,0};
static const uint8_t data_bit[16] = {10,9,8,11,19,6,12,13,5,3,8,7,10,4,7,0};
static const struct { uintptr_t address; uint32_t mask; bool set; } setup[] = {
    { X_DIR,0xfffff,true }, { 0xff800024,0x790,true },
    { 0xff634464,0x20,true }, { 0xff634480,0xc000,true },
    { 0xff634528,0xfffff,false }, { 0xff800030,0x790,false },
    { 0xff63452c,0x20,false }, { 0xff634534,0xc000,false },
    { 0xff6346cc,0xffffffff,false }, { 0xff6346d0,0xffffffff,false },
    { 0xff6346d4,0xffff,false }, { 0xff800014,0xf00f0000,false },
    { 0xff800018,0xfff,false }, { 0xff6346ec,0xf00000,false },
    { 0xff6346f8,0xff000000,false },
};

static uint32_t readReg(struct M5ClassicBus* bus, uintptr_t address)
{
    bus->io_reads++;
    return bus->io.read(bus->io.opaque,address);
}

static void writeReg(struct M5ClassicBus* bus, uintptr_t address, uint32_t value)
{
    bus->io_writes++;
    bus->io.write(bus->io.opaque,address,value);
}

static void delay(struct M5ClassicBus* bus, unsigned int us)
{
    bus->io.delay_us(bus->io.opaque,us);
}

static bool fault(struct M5ClassicBus* bus, unsigned int stage, uintptr_t address,
                  uint32_t expected, uint32_t observed, uint32_t mask)
{
    if (!bus->error) {
        bus->error=stage;
        bus->reg=address;
        bus->expected=expected;
        bus->observed=observed;
        bus->mask=mask;
    }
    return false;
}

static bool expect(struct M5ClassicBus* bus, uintptr_t address, uint32_t mask,
                   uint32_t expected, unsigned int stage)
{
    if (bus->error) return false;
    uint32_t observed=readReg(bus,address);
    return !((observed ^ expected) & mask) || fault(bus,stage,address,expected,observed,mask);
}

static void rawUpdate(struct M5ClassicBus* bus, uintptr_t address, uint32_t mask, uint32_t value)
{
    writeReg(bus,address,(readReg(bus,address) & ~mask) | (value & mask));
}

static bool update(struct M5ClassicBus* bus, uintptr_t address, uint32_t mask,
                   uint32_t value, unsigned int stage)
{
    if (bus->error) return false;
    if (bus->optimized) {
        for (unsigned int i=0;i<3;i++) {
            unsigned int slot;
            if (address==banks[i].direction) slot=2*i;
            else if (address==banks[i].output) slot=2*i+1;
            else continue;
            uint32_t expected=(bus->gpio_latches[slot] & ~mask) | (value & mask);
            if (expected!=bus->gpio_latches[slot]) {
                writeReg(bus,address,expected);
                bus->gpio_latches[slot]=expected;
            }
            return true;
        }
    }
    uint32_t observed=readReg(bus,address);
    uint32_t expected=(observed & ~mask) | (value & mask);
    // These are plain level/latch registers, not command/FIFO registers.
    // Retain a hardware read, but avoid rewriting and rereading an already
    // correct value. Explicit packet setup/strobe/settle guards remain.
    if (expected==observed) return true;
    writeReg(bus,address,expected);
    return expect(bus,address,mask,expected,stage);
}

uint32_t m5BusInputs(struct M5ClassicBus* bus, unsigned int bank)
{
    return readReg(bus,bank < 3 ? banks[bank].input : 0xff634488);
}

bool m5BusAudit(struct M5ClassicBus* bus)
{
    if (bus->error) return false;
    if (!bus->optimized) return true;
    for (unsigned int i=0;i<3;i++) {
        uint32_t owned=banks[i].data | (i==0 ? CONTROL : 0);
        if (!expect(bus,banks[i].direction,owned,bus->gpio_latches[2*i],0x370+2*i) ||
            !expect(bus,banks[i].output,owned,bus->gpio_latches[2*i+1],0x371+2*i)) return false;
    }
    bus->packets_since_audit=0;
    return true;
}

bool m5BusSetOptimized(struct M5ClassicBus* bus, bool enabled)
{
    if (!m5BusAudit(bus) || !expect(bus,0xff634488,TXN,0,0x376) ||
        !expect(bus,X_OUT,RD|WR,0,0x377)) return false;
    bus->optimized=false;
    if (enabled) {
        for (unsigned int i=0;i<3;i++) {
            bus->gpio_latches[2*i]=readReg(bus,banks[i].direction);
            bus->gpio_latches[2*i+1]=readReg(bus,banks[i].output);
        }
        bus->packets_since_audit=0;
        bus->optimized=true;
    }
    return true;
}

static bool periodicAudit(struct M5ClassicBus* bus)
{
    if (!bus->optimized || ++bus->packets_since_audit<256) return !bus->error;
    return m5BusAudit(bus);
}

static uint16_t sampleData(struct M5ClassicBus* bus)
{
    uint32_t inputs[3];
    for (unsigned int i=0;i<3;i++) inputs[i]=readReg(bus,banks[i].input);
    uint16_t value=0;
    for (unsigned int bit=0;bit<16;bit++) {
        if (inputs[data_bank[bit]] & (1U << data_bit[bit])) value |= 1U << bit;
    }
    return value;
}

static bool dataInput(struct M5ClassicBus* bus)
{
    for (unsigned int i=0;i<3;i++) {
        if (!update(bus,banks[i].direction,banks[i].data,banks[i].data,0x310+i)) return false;
    }
    return true;
}

static bool selectRegister(struct M5ClassicBus* bus, unsigned int selector)
{
    // With both strobes low the CPLD does not drive SD. The optimized path
    // retains the direction across write packets; readers release it before RD.
    return update(bus,X_OUT,RD|WR,0,0x313) && (bus->optimized || dataInput(bus)) &&
           update(bus,X_OUT,SELECT,selector << 17,0x314);
}

static bool packetGuard(struct M5ClassicBus* bus)
{
    if (!bus->fast_packets) { delay(bus,2); return true; }
    uint64_t start=bus->io.ticks(bus->io.opaque);
    uint64_t ticks=(bus->io.frequency+1999999)/2000000; // ceil(500 ns)
    for (unsigned int poll=0;poll<65536;poll++) {
        if (bus->io.ticks(bus->io.opaque)-start>=ticks) return true;
    }
    return fault(bus,0x345,0,1,0,0xffffffff); // A stopped counter cannot hang a packet.
}

static bool packet(struct M5ClassicBus* bus, uint16_t value)
{
    for (unsigned int i=0;i<3;i++) {
        uint32_t packed=0;
        for (unsigned int bit=0;bit<16;bit++) {
            if (data_bank[bit]==i && (value & (1U << bit))) packed |= 1U << data_bit[bit];
        }
        if (!update(bus,banks[i].output,banks[i].data,packed,0x320+i)) return false;
    }
    for (unsigned int i=0;i<3;i++) {
        if (!update(bus,banks[i].direction,banks[i].data,0,0x323+i)) return false;
    }
    if (!packetGuard(bus)) return false;
    uint16_t actual=sampleData(bus);
    if (value!=actual) return fault(bus,0x326,0,value,actual,0xffff);
    if (!update(bus,X_OUT,WR,WR,0x327)) return false;
    if (!packetGuard(bus)) return false;
    if (!update(bus,X_OUT,WR,0,0x328)) return false;
    return packetGuard(bus);
}

bool m5BusStatusWrite(struct M5ClassicBus* bus, uint16_t value)
{
    // Classic INIT/reset bits only. Never program the CPLD or drive JTAG.
    if (value & ~3U) return fault(bus,0x329,0,3,value,0xffff);
    return periodicAudit(bus) && selectRegister(bus,3) && packet(bus,value) && dataInput(bus);
}

bool m5BusStatusRead(struct M5ClassicBus* bus, uint16_t* value)
{
    if (!periodicAudit(bus) || !selectRegister(bus,3) || (bus->optimized && !dataInput(bus)) ||
        !update(bus,X_OUT,RD,RD,0x330)) return false;
    delay(bus,2);
    uint16_t actual=sampleData(bus);
    if (!update(bus,X_OUT,RD,0,0x331)) return false;
    if (actual & 0x1fff) return fault(bus,0x332,0,0,actual,0x1fff);
    *value=actual;
    return true;
}

static bool transaction(struct M5ClassicBus* bus, uint32_t address, bool writing,
                        bool byte, uint16_t* value)
{
    if (!periodicAudit(bus)) return false;
    bus->last_address=address & 0xffffff;
    address &= 0xffffff;
    if (!expect(bus,0xff634488,TXN,0,0x340)) return false;
    if (writing && (!selectRegister(bus,0) || !packet(bus,*value))) return false;
    if (!selectRegister(bus,1) || !packet(bus,address & 0xffff)) return false;
    if (!expect(bus,0xff634488,TXN,TXN,0x341)) return false;
    uint16_t high=(address >> 16) | (writing ? 0 : 0x200) | (byte ? 0x100 : 0);
    if (!selectRegister(bus,2) || !packet(bus,high) || !selectRegister(bus,0)) return false;
    if (!writing && ((bus->optimized && !dataInput(bus)) || !update(bus,X_OUT,RD,RD,0x342))) return false;
    uint64_t start=bus->io.ticks(bus->io.opaque);
    uint64_t timeout=bus->io.frequency/10; // 100 ms and an independent poll bound
    unsigned int polls=0;
    while (readReg(bus,0xff634488) & TXN) {
        if (++polls>=65536 || bus->io.ticks(bus->io.opaque)-start>=timeout) {
            return fault(bus,0x343,0xff634488,0,TXN,TXN);
        }
    }
    // TXN clears before S7. Keep address/data stable through bus release.
    delay(bus,2);
    uint16_t result=writing ? 0 : sampleData(bus);
    if (!update(bus,X_OUT,RD|WR,0,0x344)) return false;
    if (!writing) *value=result;
    bus->cycles++;
    return true;
}

bool m5BusRead8(struct M5ClassicBus* bus, uint32_t address, uint8_t* value)
{
    uint16_t word;
    if (!transaction(bus,address,false,true,&word)) return false;
    *value=(address & 1) ? word & 255 : word >> 8;
    return true;
}

bool m5BusRead16(struct M5ClassicBus* bus, uint32_t address, uint16_t* value)
{
    if (address & 1) {
        uint8_t hi,lo;
        if (!m5BusRead8(bus,address,&hi) || !m5BusRead8(bus,address+1,&lo)) return false;
        *value=((uint16_t)hi << 8) | lo;
        return true;
    }
    return transaction(bus,address,false,false,value);
}

bool m5BusWrite8(struct M5ClassicBus* bus, uint32_t address, uint8_t value)
{
    uint16_t word=(uint16_t)value * 0x101;
    return transaction(bus,address,true,true,&word);
}

bool m5BusWrite16(struct M5ClassicBus* bus, uint32_t address, uint16_t value)
{
    if (address & 1) {
        return m5BusWrite8(bus,address,value >> 8) && m5BusWrite8(bus,address+1,value & 255);
    }
    return transaction(bus,address,true,false,&value);
}

bool m5BusRead32(struct M5ClassicBus* bus, uint32_t address, uint32_t* value)
{
    uint16_t hi,lo;
    if (!m5BusRead16(bus,address,&hi) || !m5BusRead16(bus,address+2,&lo)) return false;
    *value=((uint32_t)hi << 16) | lo;
    return true;
}

bool m5BusRead64(struct M5ClassicBus* bus, uint32_t address, uint64_t* value)
{
    uint32_t hi,lo;
    if (!m5BusRead32(bus,address,&hi) || !m5BusRead32(bus,address+4,&lo)) return false;
    *value=((uint64_t)hi << 32) | lo;
    return true;
}

bool m5BusRead128(struct M5ClassicBus* bus, uint32_t address, uint64_t* hi, uint64_t* lo)
{
    return m5BusRead64(bus,address,hi) && m5BusRead64(bus,address+8,lo);
}

bool m5BusWrite32(struct M5ClassicBus* bus, uint32_t address, uint32_t value)
{
    return m5BusWrite16(bus,address,value >> 16) && m5BusWrite16(bus,address+2,value & 0xffff);
}

bool m5BusWrite64(struct M5ClassicBus* bus, uint32_t address, uint64_t value)
{
    return m5BusWrite32(bus,address,value >> 32) && m5BusWrite32(bus,address+4,value);
}

bool m5BusWrite128(struct M5ClassicBus* bus, uint32_t address, uint64_t hi, uint64_t lo)
{
    return m5BusWrite64(bus,address,hi) && m5BusWrite64(bus,address+8,lo);
}

bool m5BusSetup(struct M5ClassicBus* bus)
{
    if (!bus->io.frequency) return fault(bus,0x300,0,1,0,0xffffffff);
    for (unsigned int i=0;i<sizeof(setup)/sizeof(setup[0]);i++) {
        if (!update(bus,setup[i].address,setup[i].mask,setup[i].set ? setup[i].mask : 0,0x301+i)) return false;
    }
    if (!update(bus,0xffd1a008,0x8005,0,0x350)) return false;
    if (!update(bus,0xff63c144,1,1,0x351) || !update(bus,0xffd01088,2,2,0x352)) return false;
    bus->audio_ready=true;
    if (!update(bus,MCLK_PAD,1U<<31,0,0x353) || !update(bus,MCLK_F,1U<<31,0,0x354)) return false;
    if ((readReg(bus,0xff6346c4) & 15)==4 || (readReg(bus,0xff6346f8) & (15U<<12))==(2U<<12)) {
        return fault(bus,0x355,0xff6346c4,0,readReg(bus,0xff6346c4),15);
    }
    if (!expect(bus,0xff63c2a0,0xb0000000,0x90000000,0x356) ||
        !update(bus,0xff63c2a4,1U<<22,1U<<22,0x357) ||
        !update(bus,MCLK_F,0xc700ffff,0x87000001,0x358) ||
        !update(bus,MCLK_PAD,0xe7ff0000,0x85000000,0x359)) return false;
    if (!update(bus,X_OUT,CONTROL,SELECT,0x35a) || !update(bus,X_DIR,CONTROL,0,0x35b) ||
        !update(bus,0xff6346cc,0xf00000,2U<<20,0x35c)) return false;
    static const uintptr_t pull[3]={0xff6344f0,0xff80002c,0xff6344f4};
    static const uintptr_t enable[3]={0xff634528,0xff800030,0xff63452c};
    for (unsigned int i=0;i<3;i++) {
        if (!update(bus,pull[i],banks[i].data,banks[i].data,0x360+i) ||
            !update(bus,enable[i],banks[i].data,banks[i].data,0x363+i)) return false;
    }
    delay(bus,2);
    uint16_t idle=sampleData(bus);
    if (idle!=0xffff) return fault(bus,0x366,0,0xffff,idle,0xffff);
    if (!m5BusStatusWrite(bus,0)) return false;
    delay(bus,30000);
    return expect(bus,0xff634460,1U<<14,1U<<14,0x367) && expect(bus,0xff634488,TXN,0,0x368);
}

void m5BusQuiesce(struct M5ClassicBus* bus)
{
    bus->optimized=false; // Cleanup always uses actual register reads.
    bool clock_active=bus->audio_ready && (readReg(bus,0xff6346cc) & 0xf00000)==(2U<<20) &&
                      (readReg(bus,MCLK_F) & 0xc700ffff)==0x87000001 &&
                      (readReg(bus,MCLK_PAD) & 0xe7ff0000)==0x85000000;
    if (clock_active) {
        // Preserve the clock while making one finite STATUS0 attempt.
        rawUpdate(bus,X_OUT,RD|WR,0);
        for (unsigned int i=0;i<3;i++) rawUpdate(bus,banks[i].direction,banks[i].data,banks[i].data);
        rawUpdate(bus,X_OUT,SELECT,SELECT);
        rawUpdate(bus,X_DIR,CONTROL,0);
        for (unsigned int i=0;i<3;i++) rawUpdate(bus,banks[i].output,banks[i].data,0);
        for (unsigned int i=0;i<3;i++) rawUpdate(bus,banks[i].direction,banks[i].data,0);
        delay(bus,2);
        rawUpdate(bus,X_OUT,WR,WR);
        delay(bus,2);
        rawUpdate(bus,X_OUT,WR,0);
        delay(bus,2);
    }
    rawUpdate(bus,X_OUT,RD|WR,0);
    for (unsigned int i=0;i<8;i++) rawUpdate(bus,setup[i].address,setup[i].mask,setup[i].set ? setup[i].mask : 0);
    rawUpdate(bus,0xff6346cc,0xf00000,0);
    if (bus->audio_ready) {
        rawUpdate(bus,MCLK_PAD,1U<<31,0);
        rawUpdate(bus,MCLK_F,1U<<31,0);
    }
}
