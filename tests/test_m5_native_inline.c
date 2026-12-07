// Same independent GPIO/CPLD model, exercising the native inline algorithm.
#define M5_NATIVE_MODEL_ONLY
#include "test_m5_native_bus.c"

int main(void)
{
    static struct Model model;
    struct M5ClassicBus bus;
    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusSetOptimized(&bus,true));
    bus.data_driving=false;
    assert(m5BusStatusWrite(&bus,2));
    for (unsigned int bit=0;bit<16;bit++) {
        uint16_t word;
        assert(m5BusWrite16(&bus,0x40000,1U<<bit));
        assert(m5BusRead16(&bus,0x40000,&word) && word==(1U<<bit));
    }
    for (unsigned int value=0;value<256;value++) {
        assert(m5BusWrite16(&bus,0x40000,0x55aa));
        assert(m5BusWrite8(&bus,0x40000,value));
        assert(model.memory[0x40000]==value && model.memory[0x40001]==0xaa);
        assert(m5BusWrite8(&bus,0x40001,value));
        assert(model.memory[0x40000]==value && model.memory[0x40001]==value);
    }
    for (unsigned int offset=0;offset<32;offset++) {
        uint32_t address=0xfffff0+offset;
        uint64_t hi,lo;
        assert(m5BusWrite128(&bus,address,0x0123456789abcdefULL,0xfedcba9876543210ULL));
        assert(m5BusRead128(&bus,address,&hi,&lo));
        assert(hi==0x0123456789abcdefULL && lo==0xfedcba9876543210ULL);
        for (unsigned int i=0;i<16;i++) {
            uint64_t half=i<8 ? hi : lo;
            assert(model.memory[(address+i)%MEM_SIZE]==((half>>(56-8*(i & 7))) & 255));
        }
    }
    for (unsigned int level=0;level<8;level++) {
        uint16_t status;
        model.irq=level;
        assert(m5BusStatusRead(&bus,&status) && status==(level<<13));
    }
    assert(m5BusAudit(&bus));
    m5BusQuiesce(&bus);
    released(&model);
#if M5_BUS_CHECKS
    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusSetOptimized(&bus,true));
    model.data_fault=7;
    assert(!m5BusStatusWrite(&bus,2) && bus.error==0x326);
    model.data_fault=-1;
    m5BusQuiesce(&bus);
    released(&model);
    init(&model,&bus);
    assert(m5BusSetup(&bus) && m5BusSetOptimized(&bus,true) && m5BusStatusWrite(&bus,2));
    model.timeout=true;
    uint16_t value;
    assert(!m5BusRead16(&bus,0xf80000,&value) && bus.error==0x343 && model.polls<=65536);
    unsigned int reads=model.read_count;
    assert(!m5BusRead16(&bus,0xf80002,&value) && model.read_count==reads);
    m5BusQuiesce(&bus);
    released(&model);
#endif
    printf("native inline model: checks=%u stats=%u strobe_writes=%u lanes/all bytes/odd/wide/wrap/IPL/cleanup PASS\n",
           M5_BUS_CHECKS,M5_BUS_STATS,M5_BUS_STROBE_WRITES);
}
