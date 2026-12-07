// SPDX-License-Identifier: MPL-2.0
// Pre-boot hardware tests, on CPU0, using the native classic bus backend.
// No guest control channel, emulated chips, firmware programming or new core.
#include <stdint.h>
#include "support.h"
#include "devicetree.h"
#include "ps_protocol.h"
#include "platform/bananapi_m5.h"
#include "platform/m5_pistorm.h"
#include "platform/m5_blitter_wait.h"
#include "A64.h"
#include "mmu.h"
#include "platform/m5_sd_boot.h"

#define SCRATCH 0x40000U
#define SCRATCH_SIZE 0x10000U
#define INTENA 0xdff09aU
#define INTREQ 0xdff09cU

static uint16_t saved_ram[SCRATCH_SIZE/2];
static bool tests_passed;
static bool shadow_requested;
static bool blitter_initialized;
static uint32_t verified_rom_crc;
static uint16_t rom_shadow[0x80000/2] __attribute__((aligned(4096)));

static uint64_t counter(void)
{
    return m5_classic_bus.io.ticks(m5_classic_bus.io.opaque);
}

static uint64_t microseconds(uint64_t ticks)
{
    return ticks*1000000/m5_classic_bus.io.frequency;
}

static void check(const char* stage, uint32_t address, uint64_t expected, uint64_t actual)
{
    if (expected!=actual) {
        kprintf("[NB] FAIL %s address=%08x expected=%016llx actual=%016llx\n",stage,address,expected,actual);
        m5BusStop(stage);
    }
}

static void assertReset(void)
{
    ps_write_status_reg(0);
    m5BusDelayUs(30000);
    check("reset assertion feedback",0xff634460,1,
          (m5BusInputs(&m5_classic_bus,0) >> 14) & 1);
}

static uint32_t crcByte(uint32_t crc, uint8_t value)
{
    crc ^= value;
    for (unsigned int i=0;i<8;i++) crc=(crc >> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
    return crc;
}

static void romTest(void)
{
    uint32_t first_crc=0;
    uint32_t initial_pc=ps_read_32_int(0xf80004);
    if ((initial_pc & 1) || initial_pc<0xe00000 || initial_pc>=0x1000000) {
        m5BusStop("ROM reset PC is not an aligned ROM address");
    }
    kprintf("[NB] ROM vectors SP=%08x PC=%08x\n",ps_read_32_int(0xf80000),initial_pc);
    for (unsigned int offset=0;offset<32;offset+=2) {
        uint16_t word=ps_read_16_int(0xf80000+offset);
        check("ROM high byte",offset,word >> 8,ps_read_8_int(0xf80000+offset));
        check("ROM low byte",offset+1,word & 255,ps_read_8_int(0xf80001+offset));
        if (offset<8) check("reset vector alias",offset,word,ps_read_16_int(offset));
    }
    for (unsigned int pass=0;pass<2;pass++) {
        uint32_t crc=0xffffffff;
        for (unsigned int offset=0;offset<0x80000;offset+=2) {
            uint16_t word=ps_read_16_int(0xf80000+offset);
            crc=crcByte(crc,word >> 8);
            crc=crcByte(crc,word & 255);
            if ((offset & 0x1ffff)==0) kprintf("[NB] ROM pass%u offset=%05x\n",pass+1,offset);
        }
        crc ^= 0xffffffff;
        kprintf("[NB] ROM pass%u CRC32=%08x\n",pass+1,crc);
        if (!pass) first_crc=crc;
        else check("full ROM stability",0xf80000,first_crc,crc);
    }
    uint32_t expected=dt_get_property_value_u32(dt_find_node("/emu68/m5"),"rom-crc32",0,0);
    if (expected) check("full ROM reference",0xf80000,expected,first_crc);
    verified_rom_crc=first_crc;
    kprintf("[NB] ROM512K PASS; two full reads, byte lanes and low reset vectors\n");
}

static void exposeRam(void)
{
    // Existing classic ps_memtest OVL setup, on the real CIAA.
    ps_write_8_int(0xbfe201,1);
    ps_write_8_int(0xbfe001,0);
    check("CIA OVL direction",0xbfe201,1,ps_read_8_int(0xbfe201) & 1);
    check("CIA OVL low",0xbfe001,0,ps_read_8_int(0xbfe001) & 1);
}

static void sparseAddressTest(void)
{
    uint32_t addresses[19];
    uint16_t original[19];
    unsigned int count=0;
    for (unsigned int bit=1;bit<19;bit++) addresses[count++]=1U << bit;
    addresses[count++]=0x7fffe;
    for (unsigned int i=0;i<count;i++) original[i]=ps_read_16_int(addresses[i]);
    for (unsigned int i=0;i<count;i++) ps_write_16_int(addresses[i],0x1021U*(i+1));
    for (unsigned int i=0;i<count;i++) check("RAM address lines",addresses[i],
                                           (0x1021U*(i+1)) & 0xffff,ps_read_16_int(addresses[i]));
    for (unsigned int i=0;i<count;i++) ps_write_16_int(addresses[i],original[i]);
    for (unsigned int i=0;i<count;i++) check("RAM sparse restore",addresses[i],original[i],ps_read_16_int(addresses[i]));
    kprintf("[NB] RAM address lines A1-A18 PASS; sparse words restored\n");
}

static uint16_t pattern(unsigned int pass, unsigned int offset)
{
    switch(pass) {
        case 0: return 0;
        case 1: return 0xffff;
        case 2: return 0xaa55;
        case 3: return 0x55aa;
        case 4: return (uint16_t)(offset*40503U+0x1739);
        default: return (uint16_t)~(offset*40503U+0x1739);
    }
}

static void widthTest(void)
{
    // Include odd accesses and splits across 16/32-byte boundaries.
    static const unsigned int offsets[]={0,1,2,3,7,15,16,17,31,32,33,63};
    for (unsigned int i=0;i<sizeof(offsets)/sizeof(offsets[0]);i++) {
        uint32_t address=SCRATCH+offsets[i];
        ps_write_32_int(address,0x1234fedc);
        check("RAM32",address,0x1234fedc,ps_read_32_int(address));
        ps_write_64(address,0x0123456789abcdefULL);
        check("RAM64",address,0x0123456789abcdefULL,ps_read_64(address));
        uint128_t value={0x13579bdf2468ace0ULL,0xfedcba9876543210ULL};
        ps_write_128(address,value);
        uint128_t actual=ps_read_128(address);
        check("RAM128 hi",address,value.hi,actual.hi);
        check("RAM128 lo",address+8,value.lo,actual.lo);
        // Every byte order is checked, rather than a symmetric wide round-trip.
        for (unsigned int byte=0;byte<16;byte++) {
            uint64_t half=byte<8 ? value.hi : value.lo;
            uint8_t expected=half >> (56-8*(byte & 7));
            check("RAM128 byte order",address+byte,expected,ps_read_8_int(address+byte));
        }
    }
    for (unsigned int bit=0;bit<16;bit++) {
        uint16_t one=1U << bit;
        ps_write_16_int(SCRATCH,one);
        check("walking one",SCRATCH,one,ps_read_16_int(SCRATCH));
        ps_write_16_int(SCRATCH,(uint16_t)~one);
        check("walking zero",SCRATCH,(uint16_t)~one,ps_read_16_int(SCRATCH));
    }
    ps_write_16_int(SCRATCH,0x55aa);
    ps_write_8_int(SCRATCH,0xa5);
    check("UDS preservation",SCRATCH,0xa5aa,ps_read_16_int(SCRATCH));
    ps_write_8_int(SCRATCH+1,0x5a);
    check("LDS preservation",SCRATCH,0xa55a,ps_read_16_int(SCRATCH));
    kprintf("[NB] RAM widths8/16/32/64/128, odd/cross-line, walking bits, UDS/LDS PASS\n");
}

// Keep the two bus-fault instructions separate so release verification can
// decode their actual opcodes and check them against the existing handler.
static __attribute__((noinline,noclone)) void probePairStore(uintptr_t pointer, uint64_t hi, uint64_t lo)
{
    __asm__ volatile("stp %x0, %x1, [%2]" :: "r"(hi),"r"(lo),"r"(pointer) : "memory");
}

static __attribute__((noinline,noclone)) uint128_t probePairLoad(uintptr_t pointer)
{
    uint128_t value;
    __asm__ volatile("ldp %x0, %x1, [%2]" : "=&r"(value.hi),"=&r"(value.lo) : "r"(pointer) : "memory");
    return value;
}

static void faultPathTest(void)
{
    // These are normal Amiga memory accesses. They exercise the unchanged
    // EL1 abort decoder and native ps_* calls, as used by the CPU engines.
    uint32_t address=SCRATCH+0x100;
    kprintf("[NB] MMU bus fault path BEGIN; real8/16/32/64 loads/stores\n");
    *(volatile uint8_t*)(uintptr_t)address=0x5a;
    check("fault store8",address,0x5a,ps_read_8_int(address));
    *(volatile uint16_t*)(uintptr_t)address=0xa55a;
    check("fault store16",address,0xa55a,ps_read_16_int(address));
    *(volatile uint32_t*)(uintptr_t)address=0x1234fedc;
    check("fault store32",address,0x1234fedc,ps_read_32_int(address));
    *(volatile uint64_t*)(uintptr_t)address=0x89abcdef01234567ULL;
    check("fault store64",address,0x89abcdef01234567ULL,ps_read_64(address));
    check("fault load8",address,0x89,*(volatile uint8_t*)(uintptr_t)address);
    check("fault load16",address,0x89ab,*(volatile uint16_t*)(uintptr_t)address);
    check("fault load32",address,0x89abcdef,*(volatile uint32_t*)(uintptr_t)address);
    check("fault load64",address,0x89abcdef01234567ULL,*(volatile uint64_t*)(uintptr_t)address);
    for (unsigned int offset=1;offset<4;offset++) {
        uintptr_t pointer=address+offset;
        uint32_t actual;
        __asm__ volatile("ldr %w0, [%1]" : "=r"(actual) : "r"(pointer) : "memory");
        check("fault odd load32",pointer,ps_read_32_int(pointer),actual);
    }
    kprintf("[NB] MMU scalar/odd accesses PASS; paired128 STP/LDP BEGIN\n");
    // The existing fault decoder handles integer STP/LDP pairs. Arbitrary
    // SIMD STR/LDR Q instructions are not supported on an unmapped bus page.
    const uint64_t expected_hi=0x071a2d405366798cULL;
    const uint64_t expected_lo=0x9fb2c5d8ebfe1124ULL;
    uintptr_t pointer=address+0x20;
    probePairStore(pointer,expected_hi,expected_lo);
    for (unsigned int i=0;i<16;i++) {
        uint64_t half=i<8 ? expected_hi : expected_lo;
        uint8_t expected=half >> (56-8*(i & 7));
        check("fault paired store128 byte",pointer+i,expected,ps_read_8_int(pointer+i));
    }
    uint128_t actual=probePairLoad(pointer);
    check("fault paired load128 hi",pointer,expected_hi,actual.hi);
    check("fault paired load128 lo",pointer+8,expected_lo,actual.lo);
    kprintf("[NB] MMU paired128 STP/LDP PASS\n");
    kprintf("[NB] MMU bus fault path8/16/32/64/128 PASS\n");
}

static uint16_t blitterRead(void* opaque, uint32_t address)
{
    (void)opaque;
    return ps_read_16_int(address);
}

static void blitterWrite(void* opaque, uint32_t address, uint16_t value)
{
    (void)opaque;
    ps_write_16_int(address,value);
}

static void blitterDelay(void* opaque, unsigned int us)
{
    (void)opaque;
    m5BusDelayUs(us);
}

static void ensureBlitterIdle(void)
{
    const struct M5BlitterIO io={NULL,blitterRead,blitterWrite,blitterDelay};
    if (!blitter_initialized) {
        kprintf("[BI] COLD INIT BEGIN; DMA off, A-only one word; destination DMA disabled\n");
        struct M5BlitterInit init=m5BlitterInitialize(&io,SCRATCH+0xf000,10000);
        struct M5BlitterResult done=init.completion;
        kprintf("[BI] initial=%04x disabled=%04x error=%u polls=%u busy_seen=%u IRQbefore=%04x IRQclear=%04x DMA=%04x IRQ=%04x\n",
                init.initial,init.disabled,done.error,done.polls,done.busy_seen,
                done.irq_before,done.irq_cleared,done.dma,done.irq);
        kprintf("[BI] DMACONR=%04x INTREQR=%04x VPOSR=%04x VHPOSR=%04x\n",
                ps_read_16_int(0xdff002),ps_read_16_int(0xdff01e),
                ps_read_16_int(0xdff004),ps_read_16_int(0xdff006));
        if (done.error) m5BusStop("cold A-only blitter initialization failed; no retry");
        check("cold initialization DMA disabled",0xdff002,0,ps_read_16_int(0xdff002) & 0x07ff);
        blitter_initialized=true;
        kprintf("[BI] COLD INIT COMPLETE; actual fill/copy results still required\n");
    }
    struct M5BlitterIdle idle=m5BlitterEnsureIdle(&io,10000);
    kprintf("[BD] INITIAL IDLE initial=%04x final=%04x drained=%u polls=%u timeout=%u\n",
            idle.initial,idle.final,idle.drained,idle.polls,idle.timeout);
    if (idle.timeout) m5BusStop("inherited blitter did not become idle; no blitter register programming attempted");
}

static void blitterDump(uint32_t source, uint32_t destination)
{
    kprintf("[BD] DMACONR=%04x INTREQR=%04x INTENAR=%04x\n",
            ps_read_16_int(0xdff002),ps_read_16_int(0xdff01e),ps_read_16_int(0xdff01c));
    for (unsigned int i=0;i<8;i++) kprintf("[BD] offset=%04x source=%04x destination=%04x\n",2*i,
                                         ps_read_16_int(source+2*i),ps_read_16_int(destination+2*i));
    kprintf("[BD] destination tail=%04x %04x; guards=%04x %04x\n",
            ps_read_16_int(destination+4092),ps_read_16_int(destination+4094),
            ps_read_16_int(destination-2),ps_read_16_int(destination+4096));
}

static void blitterTest(void)
{
    const uint32_t source=SCRATCH+0x2000,destination=SCRATCH+0x4000;
    const struct M5BlitterIO io={NULL,blitterRead,blitterWrite,blitterDelay};
    ensureBlitterIdle();
    for (unsigned int i=0;i<2048;i++) ps_write_16_int(source+2*i,pattern(4,i));
    for (unsigned int operation=0;operation<2;operation++) {
        // D-only constant fill, then A->D copy; real Agnus DMA, not CPU copies.
        ps_write_16_int(INTENA,0x7fff);
        ps_write_16_int(0xdff096,0x7fff); // DMACON clear
        uint16_t disabled=ps_read_16_int(0xdff002);
        kprintf("[BD] operation=%u DMA disabled=%04x; source=%08x destination=%08x\n",operation,disabled,source,destination);
        check("DMACON clear readback",0xdff002,0,disabled & 0x07ff);
        for (unsigned int i=0;i<2048;i++) ps_write_16_int(destination+2*i,0x1357U ^ i);
        ps_write_16_int(destination-2,0xa55a);
        ps_write_16_int(destination+4096,0x5aa5);
        ps_write_16_int(0xdff040,operation ? 0x09f0 : 0x01ff);
        ps_write_16_int(0xdff042,0);
        ps_write_16_int(0xdff044,0xffff); // A first/last word masks
        ps_write_16_int(0xdff046,0xffff);
        ps_write_32_int(0xdff050,source);
        ps_write_32_int(0xdff054,destination);
        ps_write_16_int(0xdff064,0); // A modulo
        ps_write_16_int(0xdff066,0); // D modulo
        ps_write_16_int(0xdff096,0x8240); // DMA master + blitter
        uint16_t enabled=ps_read_16_int(0xdff002);
        kprintf("[BD] DMA enabled=%04x; CON0=%04x CON1=0000 SIZE=1020\n",enabled,operation ? 0x09f0 : 0x01ff);
        check("DMACON enable readback",0xdff002,0x0240,enabled & 0x07ff);
        struct M5BlitterResult result=m5BlitterStartAndWait(&io,(64U<<6)|32,10000);
        kprintf("[BD] completion error=%u polls=%u busy_seen=%u IRQbefore=%04x IRQclear=%04x DMA=%04x IRQ=%04x\n",
                result.error,result.polls,result.busy_seen,result.irq_before,result.irq_cleared,result.dma,result.irq);
        if (result.error) {
            blitterDump(source,destination);
            m5BusStop("blitter completion guard; see BD readbacks");
        }
        ps_write_16_int(0xdff096,0x0240);
        unsigned int mismatches=0,first=0;
        uint16_t first_actual=0;
        for (unsigned int i=0;i<2048;i++) {
            uint16_t actual=ps_read_16_int(destination+2*i);
            uint16_t expected=operation ? pattern(4,i) : 0xffff;
            if (actual!=expected) {
                if (!mismatches) { first=i; first_actual=actual; }
                mismatches++;
            }
        }
        if (mismatches) {
            kprintf("[BD] operation=%u mismatched_words=%u/2048 first=%08x\n",operation,mismatches,destination+2*first);
            blitterDump(source,destination);
            check("blitter DMA result",destination+2*first,operation ? pattern(4,first) : 0xffff,first_actual);
        }
        check("blitter leading guard",destination-2,0xa55a,ps_read_16_int(destination-2));
        check("blitter trailing guard",destination+4096,0x5aa5,ps_read_16_int(destination+4096));
        ps_write_16_int(INTREQ,0x40);
        kprintf("[NB] Real blitter4K %s/DMA coherence PASS\n",operation ? "A-to-D copy" : "constant fill");
    }
}

static void blitterRepeatProbe(void)
{
    tests_passed=false;
    kprintf("[BD] REPEAT BEGIN; 8 rounds/16 blits; no ROM execution; does not unlock g\n");
    ps_pulse_reset();
    ensureBlitterIdle();
    exposeRam();
    for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) saved_ram[i]=ps_read_16_int(SCRATCH+2*i);
    for (unsigned int round=0;round<8;round++) {
        kprintf("[BD] ROUND %u/8 BEGIN\n",round+1);
        blitterTest();
        kprintf("[BD] ROUND %u/8 PASS\n",round+1);
    }
    for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) ps_write_16_int(SCRATCH+2*i,saved_ram[i]);
    for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) check("blitter probe RAM restore",SCRATCH+2*i,
                                                   saved_ram[i],ps_read_16_int(SCRATCH+2*i));
    assertReset();
    kprintf("[BD] REPEAT PASS; RAM restored; RESET asserted; run full t before g\n");
}

static void ramTest(void)
{
    exposeRam();
    sparseAddressTest();
    kprintf("[NB] RAM64K SAVE %08x-%08x\n",SCRATCH,SCRATCH+SCRATCH_SIZE-1);
    for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) saved_ram[i]=ps_read_16_int(SCRATCH+2*i);
    for (unsigned int pass=0;pass<6;pass++) {
        kprintf("[NB] RAM64K pattern%u BEGIN\n",pass);
        for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) ps_write_16_int(SCRATCH+2*i,pattern(pass,i));
        for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) check("RAM64K pattern",SCRATCH+2*i,
                                                       pattern(pass,i),ps_read_16_int(SCRATCH+2*i));
        kprintf("[NB] RAM64K pattern%u PASS\n",pass);
    }
    widthTest();
    faultPathTest();
    blitterTest();
    for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) ps_write_16_int(SCRATCH+2*i,saved_ram[i]);
    for (unsigned int i=0;i<SCRATCH_SIZE/2;i++) check("RAM64K restore",SCRATCH+2*i,
                                                   saved_ram[i],ps_read_16_int(SCRATCH+2*i));
    kprintf("[NB] RAM64K original restored/readback PASS\n");
}

static void waitIPL(unsigned int expected)
{
    for (unsigned int poll=0;poll<5000;poll++) {
        unsigned int level=ps_read_status_reg() >> 13;
        bool zero=!!ps_get_ipl_zero();
        if (level==expected && zero==(expected==0)) return;
        m5BusDelayUs(10);
    }
    kprintf("[NB] IPL timeout expected=%u status=%04x IPL_ZERO=%u\n",
            expected,ps_read_status_reg(),!!ps_get_ipl_zero());
    m5BusStop("IPL level/pin consistency");
}

static void interruptTest(void)
{
    ps_write_16_int(INTENA,0x7fff);
    ps_write_16_int(INTREQ,0x7fff);
    waitIPL(0);
    static const uint16_t requests[]={0x0004,0x0008,0x0020,0x0080,0x0800,0x2000};
    for (unsigned int i=0;i<6;i++) {
        uint16_t request=requests[i];
        ps_write_16_int(INTENA,0xc000 | request);
        check("INTENA readback",0xdff01c,0x4000 | request,ps_read_16_int(0xdff01c) & (0x4000 | request));
        ps_write_16_int(INTREQ,0x8000 | request);
        waitIPL(i+1);
        check("INTREQ readback",0xdff01e,request,ps_read_16_int(0xdff01e) & request);
        ps_write_16_int(INTREQ,request);
        waitIPL(0);
        ps_write_16_int(INTENA,0x7fff);
        kprintf("[NB] Paula IPL%u + IPL_ZERO assert/clear PASS\n",i+1);
    }
    // Real CIA timer/VPA cycles, separately exercising the level2 and6 paths.
    for (unsigned int chip=0;chip<2;chip++) {
        uint32_t base=chip ? 0xbfd000 : 0xbfe001;
        unsigned int timer=chip; // CIAA A, CIAB B
        uint32_t low=base+(timer ? 0x600 : 0x400);
        uint32_t control=base+(timer ? 0xf00 : 0xe00);
        uint32_t icr=base+0xd00;
        uint8_t flag=1U << timer;
        uint16_t request=chip ? 0x2000 : 0x0008;
        ps_write_16_int(INTREQ,0x7fff);
        ps_write_16_int(INTENA,0xc000 | request);
        ps_write_8_int(control,0);
        ps_write_8_int(icr,0x7f);
        (void)ps_read_8_int(icr);
        ps_write_8_int(low,0xff);
        ps_write_8_int(low+0x100,0x0f);
        ps_write_8_int(icr,0x80 | flag);
        ps_write_8_int(control,0x19); // PHI2, one-shot, force-load, START
        waitIPL(chip ? 6 : 2);
        uint8_t actual=ps_read_8_int(icr);
        check("CIA timer IRQ",icr,0x80 | flag,actual & (0x80 | flag));
        ps_write_8_int(control,0);
        ps_write_8_int(icr,0x7f);
        ps_write_16_int(INTREQ,request);
        waitIPL(0);
        ps_write_16_int(INTENA,0x7fff);
        kprintf("[NB] CIA%c timer%c/VPA IPL%u PASS\n",chip ? 'B':'A',timer ? 'B':'A',chip ? 6:2);
    }
    ps_write_16_int(INTREQ,0x7fff);
    ps_write_16_int(INTENA,0x7fff);
    waitIPL(0);
}

static void videoTest(void)
{
    uint16_t before=ps_read_16_int(0xdff006);
    m5BusDelayUs(1000);
    uint16_t after=ps_read_16_int(0xdff006);
    if (before==after) m5BusStop("Amiga beam counter did not move");
    kprintf("[NB] Real Amiga video: RED GREEN BLUE WHITE BLACK (RGB/composite output)\n");
    static const uint16_t colors[]={0xf00,0x0f0,0x00f,0xfff,0};
    for (unsigned int i=0;i<5;i++) {
        ps_write_16_int(0xdff180,colors[i]);
        m5BusDelayUs(400000);
    }
    kprintf("[NB] Beam counter changes; COLOR00 writes COMPLETE (confirm colors visually)\n");
}

static void runTests(void)
{
    tests_passed=false;
    kprintf("[NB] NATIVE TESTS BEGIN; no guest ROM execution\n");
    ps_pulse_reset();
    ensureBlitterIdle();
    romTest();
    ramTest();
    interruptTest();
    videoTest();
    assertReset();
    if (!m5BusAudit(&m5_classic_bus)) m5BusStop("GPIO audit failed");
    tests_passed=true;
    kprintf("[NB] NATIVE TESTS PASS; RESET/HALT asserted; g=boot fitted ROM\n");
}

static void benchmarkReads(const char* name, uint32_t address, unsigned int words)
{
    uint32_t checksum=0;
    uint64_t start=counter();
#if !defined(M5_BUS_NATIVE) || M5_BUS_STATS
    uint64_t cycles=m5_classic_bus.cycles,reads=m5_classic_bus.io_reads;
    uint64_t writes=m5_classic_bus.io_writes;
#endif
    for (unsigned int i=0;i<words;i++) checksum+=ps_read_16_int(address+2*i);
    uint64_t elapsed=counter()-start;
    kprintf("[BM] %s words=%u elapsed_us=%llu ticks_per_word=%llu checksum=%08x\n",
            name,words,microseconds(elapsed),elapsed/words,checksum);
#if !defined(M5_BUS_NATIVE) || M5_BUS_STATS
    kprintf("[BM] %s bus_cycles=%llu\n",name,m5_classic_bus.cycles-cycles);
    kprintf("[BM] %s GPIO reads=%llu writes=%llu optimized=%u\n",name,
            m5_classic_bus.io_reads-reads,m5_classic_bus.io_writes-writes,m5_classic_bus.optimized);
#else
    kprintf("[BM] GPIO/cycle instrumentation compiled out\n");
#endif
}

static void benchmark(void)
{
    tests_passed=false;
    ps_pulse_reset();
    // CPU reads need no blit. Keep this independent of cold blitter init
    // so bus timing can be measured even when that investigation stops t/b.
    ps_write_16_int(INTENA,0x7fff);
    ps_write_16_int(0xdff096,0x7fff);
    uint16_t dma=ps_read_16_int(0xdff002);
    check("benchmark DMA disabled",0xdff002,0,dma & 0x07ff);
    exposeRam();
    kprintf("[BM] Read-only probe; DMACONR=%04x; no blitter init/start or BUSY wait\n",dma);
#ifdef M5_BUS_NATIVE
    kprintf("[BM] Native inline GPIO; no fixed waits; checks=%u stats=%u strobe_writes=%u\n",
            M5_BUS_CHECKS,M5_BUS_STATS,M5_BUS_STROBE_WRITES);
#else
    kprintf("[BM] Physical reads; timer=%lluHz; packet_guard_ns=%u; RD/bus-release=2000ns; rerun t before boot\n",
            m5_classic_bus.io.frequency,m5_classic_bus.fast_packets ? 500 : 2000);
#endif
    benchmarkReads("ROM",0xf80000,4096);
    benchmarkReads("ChipRAM",SCRATCH,4096);
    uint64_t start=counter();
    uint32_t checksum=0;
    for (unsigned int i=0;i<1024;i++) checksum+=ps_read_16_int(0xdff002);
    kprintf("[BM] DMACONR reads=1024 elapsed_us=%llu checksum=%08x\n",microseconds(counter()-start),checksum);
    assertReset();
}

void m5BusPrepareRuntime(void)
{
    // Called at EL1 after the existing reset pulse, before either CPU engine.
    ensureBlitterIdle();
    if (!m5BusAudit(&m5_classic_bus)) m5BusStop("GPIO audit failed");
#ifdef M5_SD_BOOT
    if (m5_sd_requested) {
        m5SdBootPrepare();
        return;
    }
#endif
    if (!shadow_requested) {
        kprintf("[RS] Physical-ROM baseline; all ROM accesses remain on the bus\n");
        return;
    }
    if (!tests_passed) m5BusStop("ROM shadow requires full hardware test PASS");
    uintptr_t physical=mmu_virt2phys((uintptr_t)rom_shadow);
    if ((physical & 4095) || physical<BPI_M5_RAM_START ||
        physical>BPI_M5_RAM_END-sizeof(rom_shadow)) m5BusStop("ROM shadow backing outside reserved M5 RAM");
    for (unsigned int offset=0;offset<sizeof(rom_shadow);offset+=4096) {
        if (mmu_virt2phys((uintptr_t)rom_shadow+offset)!=physical+offset)
            m5BusStop("ROM shadow backing is not physically contiguous");
    }
    kprintf("[RS] Copy fitted512K ROM to reserved RAM at %p; physical bus timings unchanged\n",physical);
    uint64_t start=counter();
    uint32_t crc=0xffffffff;
    for (unsigned int i=0;i<sizeof(rom_shadow)/2;i++) {
        uint16_t word=ps_read_16_int(0xf80000+2*i);
        rom_shadow[i]=word;
        crc=crcByte(crc,word >> 8);
        crc=crcByte(crc,word & 255);
    }
    uint64_t copied=counter()-start;
    check("ROM shadow physical copy CRC",0xf80000,verified_rom_crc,crc ^ 0xffffffff);
    clear_entire_dcache();
    mmu_map(physical,0xf80000,sizeof(rom_shadow),
            MMU_ACCESS | MMU_ISHARE | MMU_ALLOW_EL0 | MMU_READ_ONLY | MMU_ATTR_CACHED,0);
    // Only the high fitted-ROM window is cached. Low overlay, Chip RAM and
    // custom registers continue to use the unchanged physical bus handlers.
    start=counter();
    crc=0xffffffff;
    volatile const uint16_t* view=(volatile const uint16_t*)0xf80000;
    for (unsigned int i=0;i<sizeof(rom_shadow)/2;i++) {
        uint16_t word=view[i];
        crc=crcByte(crc,word >> 8);
        crc=crcByte(crc,word & 255);
    }
    check("ROM shadow mapped CRC",0xf80000,verified_rom_crc,crc ^ 0xffffffff);
    check("ROM shadow first mapping",0xf80000,physical,mmu_virt2phys(0xf80000));
    check("ROM shadow last mapping",0xffffff,physical+sizeof(rom_shadow)-1,mmu_virt2phys(0xffffff));
    kprintf("[RS] Read-only ROM512K mapped PASS CRC=%08x; copy_us=%llu mapped_crc_us=%llu\n",
            verified_rom_crc,microseconds(copied),microseconds(counter()-start));
}

void m5BusValidationConsole(void)
{
    kprintf("[NB] Console v7; native inline GPIO; checks=%u stats=%u strobe_writes=%u; no fixed waits\n",
            M5_BUS_CHECKS,M5_BUS_STATS,M5_BUS_STROBE_WRITES);
    kprintf("[NB] t=full tests b=repeat blitter p=benchmark g=physical ROM G=cached ROM\n");
    kprintf("[NB] g uses real Amiga video; M5 HDMI/RTG driver not implemented\n");
#ifdef M5_SD_BOOT
    kprintf("[SD] SD boot v2 candidate; k=file Kickstart + pure68k SD after full t PASS\n");
#endif
    for (;;) {
#ifdef M5_SD_BOOT
        kprintf("[NB] READY (t/b/p/k/g/G/a/r/h)\n");
#else
        kprintf("[NB] READY (t/b/p/g/G/a/r/h)\n");
#endif
        while (rd32le(bpiM5UartAddress()+0xc) & (1U << 20)) __asm__ volatile("yield");
        char command=rd32le(bpiM5UartAddress()+4) & 255;
        if (command=='t') runTests();
        else if (command=='b') blitterRepeatProbe();
        else if (command=='p') benchmark();
#ifdef M5_SD_BOOT
        else if (command=='k') {
            if (!tests_passed) kprintf("[NB] BOOT REFUSED; run t and require complete PASS\n");
            else {
                m5_sd_requested=true;
                kprintf("[SD] File Kickstart + real SD requested; reset then existing68k runtime\n");
                return;
            }
        }
#endif
#ifdef M5_BUS_NATIVE
        else if (command=='o' || command=='v' || command=='f' || command=='c') {
            kprintf("[NB] Native path uses compile-time options; no runtime delay/profile dispatch\n");
        }
#else
        else if (command=='o' || command=='v') {
            assertReset();
            tests_passed=false;
            m5BusRequire(m5BusSetOptimized(&m5_classic_bus,command=='o'));
            kprintf("[BM] GPIO optimized=%u; timings unchanged; o=cached latches v=verified writes; run p then full t\n",
                    m5_classic_bus.optimized);
        }
        else if (command=='f' || command=='c') {
            assertReset();
            tests_passed=false;
            m5_classic_bus.fast_packets=command=='f';
            kprintf("[BM] Packet guard=%uns; RD/bus-release remain2000ns; run p then full t; no hardware timing claim\n",
                    m5_classic_bus.fast_packets ? 500 : 2000);
        }
#endif
        else if (command=='g' || command=='G') {
            if (!tests_passed) kprintf("[NB] BOOT REFUSED; run t and require complete PASS\n");
            else {
                shadow_requested=command=='G';
                kprintf("[NB] BOOT fitted ROM requested; reset pulse then existing68k runtime\n");
                return;
            }
        }
        else if (command=='a') { assertReset(); tests_passed=false; }
        else if (command=='r') kprintf("[NB] STATUS=%04x X=%08x A=%08x cycles=%llu\n",
                                      ps_read_status_reg(),m5BusInputs(&m5_classic_bus,0),
                                      m5BusInputs(&m5_classic_bus,3),m5_classic_bus.cycles);
        else if (command=='h') kprintf("[NB] t=full suite b=16 blits p=benchmark; b/p invalidate PASS; g/G boot after full PASS; a=assert r=status\n");
    }
}

void ps_memtest(unsigned int size)
{
    (void)size;
    runTests();
}

void ps_buptest(unsigned int size, unsigned int iterations)
{
    (void)size;
    (void)iterations;
    runTests();
}
