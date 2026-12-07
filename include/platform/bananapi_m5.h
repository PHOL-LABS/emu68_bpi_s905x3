// SPDX-License-Identifier: MPL-2.0
#pragma once

#include <stdint.h>

#define BPI_M5_UART_BASE 0xff803000UL
#define BPI_M5_RAM_START 0x10000000UL
#define BPI_M5_RAM_END   0x80000000UL

static inline uintptr_t bpiM5PeripheralAddress(uintptr_t physical)
{
#ifdef PISTORM_CLASSIC
    // Keep guest Zorro III addresses FFxxxxxx out of the M5 MMIO window.
    return physical-0xff000000UL+0xf2000000UL;
#else
    return physical;
#endif
}

void bpiM5UseMappedUART(void);
uintptr_t bpiM5UartAddress(void);

// The M5's Cortex-A55 cores use Aff1; Aff0 is the thread affinity.
#define BPI_M5_CPU_AFFINITY_SHIFT 8
#define BPI_M5_CPU_AFFINITY_MASK  0xff00

static inline unsigned int bpiM5CpuId(uint64_t mpidr)
{
    return (unsigned int)((mpidr & BPI_M5_CPU_AFFINITY_MASK) >> BPI_M5_CPU_AFFINITY_SHIFT);
}

void bpiM5PrepareMemory(void);
void bpiM5StartSecondary(unsigned int cpu_id, uintptr_t entry);
void bpiM5CheckSecondary(uint64_t entry_mpidr, uint64_t entry_el, uint64_t el1_mpidr);

