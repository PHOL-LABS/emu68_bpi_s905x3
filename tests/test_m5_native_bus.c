// Host electrical/protocol model for the production portable M5 bus code.
// It is not a measurement of a physical board or a test of AArch64 execution.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "platform/m5_classic_bus.h"

#define MEM_SIZE 0x100000
#define XDIR 0xff634458UL
#define XOUT 0xff63445cUL
#define RDPIN (1U<<15)
#define WRPIN (1U<<16)
static const uintptr_t dirs[]={XDIR,0xff800024,0xff634464};
static const uintptr_t outs[]={XOUT,0xff800034,0xff634468};
static const uintptr_t inputs[]={0xff634460,0xff800028,0xff63446c};
// Independently specified logical data0..15 -> physical40-pin contacts.
static const unsigned int contacts[]={24,21,19,23,32,33,8,10,36,11,12,35,38,40,15,16};
static const struct { unsigned int pin,bank,bit; } pads[]={
    {24,0,10},{21,0,9},{19,0,8},{23,0,11},{32,0,19},{33,0,6},{8,0,12},{10,0,13},
    {36,2,5},{11,0,3},{12,1,8},{35,1,7},{38,1,10},{40,1,4},{15,0,7},{16,0,0}};

struct Model {
    struct { uintptr_t address; uint32_t value,mask; } regs[48];
    unsigned int reg_count;
    uint8_t memory[MEM_SIZE];
    uint64_t time;
    uint16_t status,data_latch,address_low,bus_data;
    bool busy,pending,wr_high,rd_high,timeout,no_start,feedback_low,pll_unlocked,frozen_ticks;
    unsigned int irq,polls,write_count,read_count,io_writes;
    int data_fault;
    uintptr_t ignored_write;
};

static uint32_t* reg(struct Model* m, uintptr_t address)
{
    for (unsigned int i=0;i<m->reg_count;i++) if (m->regs[i].address==address) return &m->regs[i].value;
    assert(!"unexpected register");
    return NULL;
}

static void add(struct Model* m, uintptr_t address, uint32_t mask, uint32_t value)
{
    assert(m->reg_count<48);
    m->regs[m->reg_count].address=address;
    m->regs[m->reg_count].mask=mask;
    m->regs[m->reg_count++].value=value;
}

static uint32_t dataMask(unsigned int bank)
{
    uint32_t mask=0;
    for (unsigned int i=0;i<16;i++) if (pads[i].bank==bank) mask |= 1U << pads[i].bit;
    return mask;
}

static unsigned int selector(struct Model* m) { return (*reg(m,XOUT) >> 17) & 3; }
static bool rd(struct Model* m) { return !(*reg(m,XDIR)&RDPIN) && !!(*reg(m,XOUT)&RDPIN); }
static bool wr(struct Model* m) { return !(*reg(m,XDIR)&WRPIN) && !!(*reg(m,XOUT)&WRPIN); }

static uint16_t drivenData(struct Model* m)
{
    uint16_t value=0;
    for (unsigned int i=0;i<16;i++) {
        assert(pads[i].pin==contacts[i]);
        assert(!(*reg(m,dirs[pads[i].bank]) & (1U << pads[i].bit)));
        if (*reg(m,outs[pads[i].bank]) & (1U << pads[i].bit)) value |= 1U << i;
    }
    return value;
}

static uint32_t readIO(void* opaque, uintptr_t address)
{
    struct Model* m=opaque;
    for (unsigned int bank=0;bank<3;bank++) if (address==inputs[bank]) {
        uint32_t value=bank==0 && !m->feedback_low ? 1U<<14 : 0;
        for (unsigned int i=0;i<16;i++) if (pads[i].bank==bank) {
            unsigned int bit=pads[i].bit;
            bool level=true; // probe's verified pull-ups while inputs/released
            if (!(*reg(m,dirs[bank]) & (1U << bit))) {
                assert(!rd(m));
                level=!!(*reg(m,outs[bank]) & (1U << bit));
                if ((int)i==m->data_fault) level=!level;
            }
            else if (rd(m)) {
                uint16_t word=selector(m)==3 ? m->irq << 13 : m->bus_data;
                level=!!(word & (1U << i));
            }
            if (level) value |= 1U << bit;
        }
        return value;
    }
    if (address==0xff634488) {
        if (m->pending) {
            m->polls++;
            if (!m->timeout && m->polls>=2) { m->busy=false; m->pending=false; }
        }
        return (m->busy ? 1U<<14 : 0) | (m->irq==0 ? 1U<<15 : 0);
    }
    if (address==0xff63c2a0) return m->pll_unlocked ? 0x10000cfa : 0x90000cfa;
    return *reg(m,address);
}

static void writeIO(void* opaque, uintptr_t address, uint32_t value)
{
    struct Model* m=opaque;
    m->io_writes++;
    uint32_t* previous=reg(m,address);
    for (unsigned int i=0;i<m->reg_count;i++) if (m->regs[i].address==address) {
        assert(!((value ^ *previous) & ~m->regs[i].mask));
    }
    if (wr(m) && (address==XOUT || address==outs[1] || address==outs[2])) {
        uint32_t allowed=address==XOUT ? WRPIN : 0;
        assert(!((value ^ *previous) & ~allowed));
    }
    if (address!=m->ignored_write) *previous=value;
    assert((*reg(m,XDIR) & ((1U<<1)|(1U<<2)|(1U<<4)|(1U<<14)))==
           ((1U<<1)|(1U<<2)|(1U<<4)|(1U<<14))); // JTAG and reset feedback INPUT
    assert(*reg(m,dirs[1]) & (1U<<9)); // TCK INPUT
    assert(!(wr(m) && rd(m)));
    if (wr(m) || rd(m)) {
        assert((*reg(m,0xff6346cc) & 0xf00000)==0x200000);
        assert((*reg(m,0xff66001c) & 0xc700ffff)==0x87000001);
        assert((*reg(m,0xff660020) & 0xe7ff0000)==0x85000000);
    }
    if (rd(m)) for (unsigned int bank=0;bank<3;bank++) assert((*reg(m,dirs[bank]) & dataMask(bank))==dataMask(bank));
    if (wr(m) && !m->wr_high) {
        uint16_t data=drivenData(m);
        unsigned int selected=selector(m);
        if (selected==3) {
            assert((data & ~3U)==0);
            m->status=data;
        }
        else if (selected==0) { assert(!m->busy); m->data_latch=data; }
        else if (selected==1) {
            assert(!m->busy);
            m->address_low=data;
            m->busy=!m->no_start;
        }
        else {
            assert(m->busy);
            assert((data & ~0x3ffU)==0);
            unsigned int a=((data & 255U)<<16) | m->address_low;
            bool byte=!!(data & 0x100),read=!!(data & 0x200);
            unsigned int even=(a & ~1U) % MEM_SIZE;
            if (read) {
                m->bus_data=(uint16_t)m->memory[even] << 8 | m->memory[(even+1)%MEM_SIZE];
                m->read_count++;
            }
            else {
                assert((m->status & 2)!=0);
                if (!byte || !(a & 1)) m->memory[even]=m->data_latch >> 8;
                if (!byte || (a & 1)) m->memory[(even+1)%MEM_SIZE]=m->data_latch & 255;
                m->write_count++;
            }
            m->pending=true;
            m->polls=0;
        }
    }
    m->wr_high=wr(m);
    m->rd_high=rd(m);
}

static uint64_t readTicks(void* opaque)
{
    struct Model* m=opaque;
    if (!m->frozen_ticks) m->time+=24;
    return m->time;
}

static void delayUs(void* opaque, unsigned int us)
{
    struct Model* m=opaque;
    m->time+=(uint64_t)us*24;
}

static void init(struct Model* m, struct M5ClassicBus* bus)
{
    memset(m,0,sizeof(*m));
    memset(bus,0,sizeof(*bus));
    m->data_fault=-1;
    for (unsigned int i=0;i<MEM_SIZE;i++) m->memory[i]=(i*37U+i/257U) & 255;
    add(m,XDIR,0xfffff,0xffffffff);
    add(m,dirs[1],0x790,0xffffffff);
    add(m,dirs[2],0x20,0xffffffff);
    add(m,0xff634480,0xc000,0xffffffff);
    add(m,XOUT,dataMask(0) | (15U<<15),0);
    add(m,outs[1],dataMask(1),0);
    add(m,outs[2],dataMask(2),0);
    add(m,0xff634528,0xfffff,0xa5a5a5a5);
    add(m,0xff800030,0x790,0xa5a5a5a5);
    add(m,0xff63452c,0x20,0xa5a5a5a5);
    add(m,0xff634534,0xc000,0xa5a5a5a5);
    add(m,0xff6346cc,0xffffffff,0);
    add(m,0xff6346d0,0xffffffff,0);
    add(m,0xff6346d4,0xffff,0xa5a50000);
    add(m,0xff800014,0xf00f0000,0);
    add(m,0xff800018,0xfff,0);
    add(m,0xff6346ec,0xf00000,0);
    add(m,0xff6346f8,0xff00f000,0);
    add(m,0xff6346c4,0,0);
    add(m,0xffd1a008,0x8005,0xa5a5a5a5);
    add(m,0xff63c144,1,0);
    add(m,0xffd01088,2,0);
    add(m,0xff66001c,0xc700ffff,0);
    add(m,0xff660020,0xe7ff0000,0);
    add(m,0xff63c2a4,1U<<22,0xa5a5a5a5);
    add(m,0xff6344f0,dataMask(0),0xa5a5a5a5);
    add(m,0xff80002c,dataMask(1),0xa5a5a5a5);
    add(m,0xff6344f4,dataMask(2),0xa5a5a5a5);
    bus->io=(struct M5BusIO){m,readIO,writeIO,readTicks,delayUs,24000000};
}

static void released(struct Model* m)
{
    assert(!rd(m) && !wr(m));
    assert((*reg(m,XDIR) & 0xfffff)==0xfffff);
    assert((*reg(m,dirs[1]) & 0x790)==0x790);
    assert((*reg(m,dirs[2]) & 0x20)==0x20);
    assert((*reg(m,0xff6346cc) & 0xf00000)==0);
    assert((*reg(m,0xff66001c) & (1U<<31))==0);
    assert((*reg(m,0xff660020) & (1U<<31))==0);
}

#ifndef M5_NATIVE_MODEL_ONLY
int main(void)
{
    static struct Model model;
    struct M5ClassicBus bus;
    for (unsigned int profile=0;profile<4;profile++) {
        init(&model,&bus);
        assert(m5BusSetup(&bus));
        bus.fast_packets=profile & 1;
        assert(m5BusSetOptimized(&bus,!!(profile & 2)));
        assert(model.status==0 && !model.busy && !model.read_count && !model.write_count);
        unsigned int before=model.io_writes;
        assert(m5BusStatusWrite(&bus,0));
        assert(model.io_writes-before==8); // Same-state updates omit redundant writes.
        assert(m5BusStatusWrite(&bus,2));
        for (unsigned int bit=0;bit<16;bit++) {
            uint16_t actual;
            assert(m5BusWrite16(&bus,0x40000,1U<<bit));
            assert(m5BusRead16(&bus,0x40000,&actual) && actual==(1U<<bit));
        }
        for (unsigned int offset=0;offset<64;offset++) {
            uint32_t a=0x40000+offset;
            uint32_t v32;
            uint64_t hi,lo;
            assert(m5BusWrite128(&bus,a,0x0123456789abcdefULL,0xfedcba9876543210ULL));
            assert(m5BusRead128(&bus,a,&hi,&lo));
            assert(hi==0x0123456789abcdefULL && lo==0xfedcba9876543210ULL);
            assert(model.memory[a%MEM_SIZE]==1 && model.memory[(a+15)%MEM_SIZE]==0x10);
            assert(m5BusWrite32(&bus,a,0x1234fedc));
            assert(m5BusRead32(&bus,a,&v32) && v32==0x1234fedc);
            assert(model.memory[a%MEM_SIZE]==0x12 && model.memory[(a+3)%MEM_SIZE]==0xdc);
        }
        assert(m5BusWrite16(&bus,0x40000,0x55aa));
        assert(m5BusWrite8(&bus,0x40000,0xa5) && model.memory[0x40001]==0xaa);
        assert(m5BusWrite8(&bus,0x40001,0x5a) && model.memory[0x40000]==0xa5);
        uint32_t wrapped;
        assert(m5BusWrite32(&bus,0xfffffe,0x24681357));
        assert(m5BusRead32(&bus,0xfffffe,&wrapped) && wrapped==0x24681357);
        for (unsigned int level=0;level<8;level++) {
            model.irq=level;
            uint16_t status;
            assert(m5BusStatusRead(&bus,&status) && status==(level<<13));
        }
        assert(m5BusStatusWrite(&bus,0));
        assert(m5BusAudit(&bus));
        assert(m5BusSetOptimized(&bus,false));
        m5BusQuiesce(&bus);
        released(&model);
        puts("native M5 model: setup/no automatic Amiga cycles, all data bits, wide/odd/boundary byte ordering, lanes,24bit wrap, IPL0-7 PASS");
        puts("native M5 model: repeated STATUS0 uses8 MMIO writes PASS");
    }

    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusSetOptimized(&bus,true));
    *reg(&model,XDIR)^=1;
    assert(!m5BusAudit(&bus) && bus.error==0x370);
    m5BusQuiesce(&bus);
    released(&model);

    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusSetOptimized(&bus,true));
    *reg(&model,XOUT)^=1;
    bus.packets_since_audit=255;
    uint16_t audited;
    unsigned int previous_reads=model.read_count;
    assert(!m5BusRead16(&bus,0x40000,&audited) && bus.error==0x371);
    assert(model.read_count==previous_reads); // Audit failure precedes the Amiga cycle.
    m5BusQuiesce(&bus);
    released(&model);

    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusSetOptimized(&bus,true));
    model.ignored_write=XOUT;
    assert(!m5BusWrite16(&bus,0x40000,0x1234) && bus.error==0x326);
    model.ignored_write=0;
    m5BusQuiesce(&bus);
    released(&model);
    puts("native M5 model: four profiles, explicit/periodic latch audit, rejected output write, verified-profile restore PASS");

    uint64_t read_counts[2],write_counts[2];
    for (unsigned int optimized=0;optimized<2;optimized++) {
        init(&model,&bus);
        assert(m5BusSetup(&bus) && m5BusStatusWrite(&bus,2));
        assert(m5BusSetOptimized(&bus,optimized));
        uint64_t read_start=bus.io_reads,write_start=bus.io_writes;
        for (unsigned int i=0;i<512;i++) {
            uint16_t word;
            unsigned int address=0x40000+2*i;
            assert(m5BusRead16(&bus,address,&word));
            assert(word==((unsigned int)model.memory[address]<<8 | model.memory[address+1]));
        }
        read_counts[optimized]=bus.io_reads-read_start;
        write_counts[optimized]=bus.io_writes-write_start;
        assert(m5BusAudit(&bus));
        m5BusQuiesce(&bus);
        released(&model);
    }
    assert(read_counts[1]<read_counts[0] && write_counts[1]<write_counts[0]);
    printf("native M5 model:512 reads GPIO read/write counts verified=%llu/%llu optimized=%llu/%llu (operation counts, not hardware timings) PASS\n",
           (unsigned long long)read_counts[0],(unsigned long long)write_counts[0],
           (unsigned long long)read_counts[1],(unsigned long long)write_counts[1]);

    init(&model,&bus);
    assert(m5BusSetup(&bus));
    bus.fast_packets=true;
    model.frozen_ticks=true;
    assert(!m5BusStatusWrite(&bus,2) && bus.error==0x345);
    m5BusQuiesce(&bus);
    released(&model);
    puts("native M5 model: both packet profiles and frozen fast-guard counter cleanup PASS");

    for (unsigned int mode=0;mode<4;mode++) {
        init(&model,&bus);
        assert(m5BusSetup(&bus) && m5BusStatusWrite(&bus,2));
        assert(m5BusSetOptimized(&bus,!!(mode & 2)));
        model.timeout=true;
        model.frozen_ticks=mode & 1;
        uint16_t value;
        assert(!m5BusRead16(&bus,0xf80000,&value) && bus.error==0x343);
        assert(model.polls<=65536);
        unsigned int prior=model.read_count;
        assert(!m5BusRead16(&bus,0xf80002,&value) && model.read_count==prior);
        m5BusQuiesce(&bus);
        assert(model.status==0);
        released(&model);
    }
    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusStatusWrite(&bus,2));
    assert(m5BusSetOptimized(&bus,true));
    model.no_start=true;
    uint16_t value;
    assert(!m5BusRead16(&bus,0xf80000,&value) && bus.error==0x341);
    m5BusQuiesce(&bus);
    released(&model);
    for (unsigned int bit=0;bit<16;bit++) {
        init(&model,&bus);
        assert(m5BusSetup(&bus));
        assert(m5BusSetOptimized(&bus,true));
        model.data_fault=bit;
        assert(!m5BusStatusWrite(&bus,2) && bus.error==0x326);
        m5BusQuiesce(&bus);
        released(&model);
    }
    init(&model,&bus);
    model.pll_unlocked=true;
    assert(!m5BusSetup(&bus) && bus.error==0x356);
    m5BusQuiesce(&bus);
    released(&model);
    init(&model,&bus);
    model.ignored_write=0xff66001c;
    assert(!m5BusSetup(&bus) && bus.error==0x358);
    m5BusQuiesce(&bus);
    released(&model);
    init(&model,&bus);
    model.feedback_low=true;
    assert(!m5BusSetup(&bus) && bus.error==0x367);
    m5BusQuiesce(&bus);
    released(&model);
    puts("native M5 model: missing TXN start, bounded timeout/frozen timer, latched fault/no retry,16 stuck data bits, PLL/clock/reset faults, cleanup PASS");
    return 0;
}
#endif
