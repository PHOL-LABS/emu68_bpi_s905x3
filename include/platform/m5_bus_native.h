// SPDX-License-Identifier: MPL-2.0
#pragma once

// Native caller specialization. No indirect calls or per-access DSBs.
// The host model substitutes MMIO here without duplicating the protocol.
#define M5_INLINE static inline __attribute__((always_inline))

M5_INLINE uint32_t m5NativeRead(struct M5ClassicBus* bus, uintptr_t physical)
{
#if M5_BUS_STATS
    bus->io_reads++;
#endif
#ifdef M5_BUS_HOST_NATIVE
    return bus->io.read(bus->io.opaque,physical);
#else
    (void)bus;
    return __builtin_bswap32(*(volatile uint32_t*)(physical-0x0d000000UL));
#endif
}

M5_INLINE void m5NativeWrite(struct M5ClassicBus* bus, uintptr_t physical, uint32_t value)
{
#if M5_BUS_STATS
    bus->io_writes++;
#endif
#ifdef M5_BUS_HOST_NATIVE
    bus->io.write(bus->io.opaque,physical,value);
#else
    (void)bus;
    *(volatile uint32_t*)(physical-0x0d000000UL)=__builtin_bswap32(value);
#endif
}

M5_INLINE bool m5NativeTxnBusy(struct M5ClassicBus* bus)
{
#ifdef M5_BUS_HOST_NATIVE
    return (m5NativeRead(bus,0xff634488) & (1U<<14))!=0;
#else
#if M5_BUS_STATS
    bus->io_reads++;
#else
    (void)bus;
#endif
    // Test the byte-swapped bit directly: the tight poll needs no REV.
    return (*(volatile uint32_t*)0xf2634488UL & (1U<<22))!=0;
#endif
}

M5_INLINE void m5NativeStoreOrder(void)
{
#ifndef M5_BUS_HOST_NATIVE
    __asm__ volatile("dmb oshst" ::: "memory");
#endif
}

M5_INLINE void m5NativeOrder(void)
{
#ifndef M5_BUS_HOST_NATIVE
    __asm__ volatile("dmb osh" ::: "memory");
#endif
}

M5_INLINE bool m5NativeFault(struct M5ClassicBus* bus, unsigned int error)
{
    bus->error=error;
    return false;
}

M5_INLINE void m5NativeControl(struct M5ClassicBus* bus, uint32_t mask, uint32_t value)
{
    uint32_t latch=(bus->gpio_latches[1] & ~mask) | value;
    bus->gpio_latches[1]=latch;
    m5NativeWrite(bus,0xff63445c,latch);
}

M5_INLINE void m5NativeDirection(struct M5ClassicBus* bus, bool output)
{
    if (bus->data_driving==output) return;
    uint32_t x=bus->gpio_latches[0],ao=bus->gpio_latches[2],h=bus->gpio_latches[4];
    if (output) { x &= ~0x83fc9U; ao &= ~0x590U; h &= ~0x20U; }
    else { x |= 0x83fc9U; ao |= 0x590U; h |= 0x20U; }
    bus->gpio_latches[0]=x;
    bus->gpio_latches[2]=ao;
    bus->gpio_latches[4]=h;
    m5NativeWrite(bus,0xff634458,x);
    m5NativeWrite(bus,0xff800024,ao);
    m5NativeWrite(bus,0xff634464,h);
    bus->data_driving=output;
}

M5_INLINE uint16_t m5NativeSample(struct M5ClassicBus* bus)
{
    uint32_t x=m5NativeRead(bus,0xff634460);
    uint32_t ao=m5NativeRead(bus,0xff800028);
    uint32_t h=m5NativeRead(bus,0xff63446c);
    return ((x >> 10) & 1) | ((x >> 8) & 2) | ((x >> 6) & 4) |
           ((x >> 8) & 8) | ((x >> 15) & 0x10) | ((x >> 1) & 0x20) |
           ((x >> 6) & 0xc0) | ((h << 3) & 0x100) | ((x << 6) & 0x200) |
           ((ao << 2) & 0x1400) | ((ao << 4) & 0x800) | ((ao << 9) & 0x2000) |
           ((x << 7) & 0x4000) | ((x << 15) & 0x8000);
}

M5_INLINE bool m5NativePacket(struct M5ClassicBus* bus, uint16_t word)
{
    // Bound temporary register pressure with zero-instruction compiler ties.
    // Guest GPRs are reserved: a large parallel OR tree otherwise spills LR
    // and packet temporaries even in these leaf functions.
    uint32_t x=((word & 1U) << 10) | ((word & 2U) << 8) | ((word & 4U) << 6);
    __asm__("" : "+r"(x));
    x |= ((word & 8U) << 8) | ((word & 0x10U) << 15) | ((word & 0x20U) << 1);
    __asm__("" : "+r"(x));
    x |= ((word & 0xc0U) << 6) | ((word & 0x200U) >> 6) |
         ((word & 0x4000U) >> 7) | ((word & 0x8000U) >> 15);
    uint32_t ao=((word & 0x1400U) >> 2) | ((word & 0x800U) >> 4) | ((word & 0x2000U) >> 9);
    uint32_t h=(word & 0x100U) >> 3;
    x |= bus->gpio_latches[1] & ~0x83fc9U;
    ao |= bus->gpio_latches[3] & ~0x590U;
    h |= bus->gpio_latches[5] & ~0x20U;
    bus->gpio_latches[1]=x;
    bus->gpio_latches[3]=ao;
    bus->gpio_latches[5]=h;
    m5NativeWrite(bus,0xff63445c,x);
    m5NativeWrite(bus,0xff800034,ao);
    m5NativeWrite(bus,0xff634468,h);
    m5NativeDirection(bus,true);
    m5NativeStoreOrder(); // Order all three banks before the WR strobe.
#if M5_BUS_CHECKS
    if (m5NativeSample(bus)!=word) return m5NativeFault(bus,0x326);
#endif
    // Legacy: packetGuard(); WR high; packetGuard(); WR low; packetGuard().
    // No timer/NOP waits. Repeated stores optionally mirror RPi's longer pulse.
    x |= 1U<<16;
    bus->gpio_latches[1]=x;
    m5NativeWrite(bus,0xff63445c,x);
#if M5_BUS_STROBE_WRITES == 3
    m5NativeWrite(bus,0xff63445c,x);
    m5NativeWrite(bus,0xff63445c,x);
#endif
    x &= ~(1U<<16);
    bus->gpio_latches[1]=x;
    m5NativeWrite(bus,0xff63445c,x);
#if M5_BUS_STROBE_WRITES == 3
    m5NativeWrite(bus,0xff63445c,x);
#endif
    return true;
}

M5_INLINE void m5NativeSelect(struct M5ClassicBus* bus, unsigned int selector)
{
    m5NativeControl(bus,(15U<<15),selector<<17); // RD/WR low, A0/A1 selected.
}

M5_INLINE uint32_t m5BusInputs(struct M5ClassicBus* bus, unsigned int bank)
{
    const uintptr_t address=bank==0 ? 0xff634460 : bank==1 ? 0xff800028 : bank==2 ? 0xff63446c : 0xff634488;
    return m5NativeRead(bus,address);
}

M5_INLINE bool m5BusStatusWrite(struct M5ClassicBus* bus, uint16_t value)
{
#if M5_BUS_CHECKS
    if (bus->error) return false;
    if (value & ~3U) return m5NativeFault(bus,0x329);
#endif
    m5NativeSelect(bus,3);
    if (!m5NativePacket(bus,value)) return false;
    m5NativeDirection(bus,false);
    return true;
}

M5_INLINE bool m5BusStatusRead(struct M5ClassicBus* bus, uint16_t* value)
{
#if M5_BUS_CHECKS
    if (bus->error) return false;
#endif
    m5NativeSelect(bus,3);
    m5NativeDirection(bus,false);
    m5NativeStoreOrder();
    m5NativeControl(bus,1U<<15,1U<<15);
    // RPi status reads stretch RD with repeated GPIO writes, not timer waits.
    m5NativeWrite(bus,0xff63445c,bus->gpio_latches[1]);
    m5NativeWrite(bus,0xff63445c,bus->gpio_latches[1]);
    m5NativeWrite(bus,0xff63445c,bus->gpio_latches[1]);
    m5NativeOrder();
    *value=m5NativeSample(bus);
    m5NativeOrder();
    m5NativeControl(bus,1U<<15,0);
#if M5_BUS_CHECKS
    if (*value & 0x1fff) return m5NativeFault(bus,0x332);
#endif
    return true;
}

M5_INLINE bool m5NativeTransaction(struct M5ClassicBus* bus, uint32_t address,
                                  bool writing, bool byte, uint16_t data, uint16_t* result)
{
    address &= 0xffffff;
#if M5_BUS_CHECKS
    if (bus->error) return false;
    bus->last_address=address;
    if (m5NativeTxnBusy(bus)) return m5NativeFault(bus,0x340);
#endif
    // Legacy periodicAudit/expect/update checks are retained in m5_classic_bus.c.
    if (writing) {
        m5NativeSelect(bus,0);
        if (!m5NativePacket(bus,data)) return false;
    }
    m5NativeSelect(bus,1);
    if (!m5NativePacket(bus,address)) return false;
#if M5_BUS_CHECKS
    if (!m5NativeTxnBusy(bus)) return m5NativeFault(bus,0x341);
#endif
    m5NativeSelect(bus,2);
    if (!m5NativePacket(bus,(address>>16) | (writing ? 0 : 0x200) | (byte ? 0x100 : 0))) return false;
    m5NativeSelect(bus,0);
    if (!writing) {
        m5NativeDirection(bus,false);
        m5NativeStoreOrder();
        m5NativeControl(bus,1U<<15,1U<<15);
    }
#if M5_BUS_CHECKS
    unsigned int polls=0;
#endif
    // Necessary protocol handshake. Default matches RPi: no timeout bookkeeping.
    while (m5NativeTxnBusy(bus)) {
#if M5_BUS_CHECKS
        if (++polls>=65536) return m5NativeFault(bus,0x343);
#endif
    }
    // Legacy: delay(bus,2) after TXN. No fixed post-TXN wait in native mode.
    m5NativeOrder();
    if (!writing) {
        *result=m5NativeSample(bus);
        m5NativeOrder();
    }
    m5NativeControl(bus,(3U<<15),0);
#if M5_BUS_STATS
    bus->cycles++;
#endif
    return true;
}

M5_INLINE bool m5BusRead8(struct M5ClassicBus* bus, uint32_t address, uint8_t* value)
{
    uint16_t word=0;
    if (!m5NativeTransaction(bus,address,false,true,0,&word)) return false;
    *value=(address & 1) ? word : word>>8;
    return true;
}

M5_INLINE bool m5BusRead16(struct M5ClassicBus* bus, uint32_t address, uint16_t* value)
{
    if (__builtin_expect(address & 1,0)) {
        uint8_t hi=0,lo=0;
        if (!m5BusRead8(bus,address,&hi) || !m5BusRead8(bus,address+1,&lo)) return false;
        *value=((uint16_t)hi<<8) | lo;
        return true;
    }
    return m5NativeTransaction(bus,address,false,false,0,value);
}

M5_INLINE bool m5BusWrite8(struct M5ClassicBus* bus, uint32_t address, uint8_t value)
{
    uint16_t word=(uint16_t)value | ((uint16_t)value<<8);
    return m5NativeTransaction(bus,address,true,true,word,(uint16_t*)0);
}

M5_INLINE bool m5BusWrite16(struct M5ClassicBus* bus, uint32_t address, uint16_t value)
{
    if (__builtin_expect(address & 1,0)) return m5BusWrite8(bus,address,value>>8) && m5BusWrite8(bus,address+1,value);
    return m5NativeTransaction(bus,address,true,false,value,(uint16_t*)0);
}

M5_INLINE bool m5BusRead32(struct M5ClassicBus* bus, uint32_t address, uint32_t* value)
{
    uint16_t hi=0,lo=0;
    if (!m5BusRead16(bus,address,&hi) || !m5BusRead16(bus,address+2,&lo)) return false;
    *value=((uint32_t)hi<<16) | lo;
    return true;
}
M5_INLINE bool m5BusRead64(struct M5ClassicBus* bus, uint32_t address, uint64_t* value)
{
    uint32_t hi=0,lo=0;
    if (!m5BusRead32(bus,address,&hi) || !m5BusRead32(bus,address+4,&lo)) return false;
    *value=((uint64_t)hi<<32) | lo;
    return true;
}
M5_INLINE bool m5BusRead128(struct M5ClassicBus* bus, uint32_t address, uint64_t* hi, uint64_t* lo)
{ return m5BusRead64(bus,address,hi) && m5BusRead64(bus,address+8,lo); }
M5_INLINE bool m5BusWrite32(struct M5ClassicBus* bus, uint32_t address, uint32_t value)
{ return m5BusWrite16(bus,address,value>>16) && m5BusWrite16(bus,address+2,value); }
M5_INLINE bool m5BusWrite64(struct M5ClassicBus* bus, uint32_t address, uint64_t value)
{ return m5BusWrite32(bus,address,value>>32) && m5BusWrite32(bus,address+4,value); }
M5_INLINE bool m5BusWrite128(struct M5ClassicBus* bus, uint32_t address, uint64_t hi, uint64_t lo)
{ return m5BusWrite64(bus,address,hi) && m5BusWrite64(bus,address+8,lo); }

#undef M5_INLINE
