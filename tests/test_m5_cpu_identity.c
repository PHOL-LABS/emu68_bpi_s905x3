// SPDX-License-Identifier: MPL-2.0
// Host regression for the observed CPU1 MPIDR and expected M5 topology.
// CPU2/3 values below are synthetic test inputs, not hardware observations.

#include <stdio.h>

#include "platform/bananapi_m5.h"

int main(void)
{
    const struct {
        uint64_t mpidr;
        unsigned int expected_cpu;
    } cases[] = {
        { 0x81000100, 1 }, // CPU1 value captured at EL2 and EL1 on the M5.
        { 0x81000000, 0 },
        { 0x81000200, 2 },
        { 0x81000300, 3 },
        { 0x00000100, 1 }, // Non-affinity flags do not select a core.
        { 0x81000400, 4 }, // Unsupported core must not alias the boot CPU.
    };

    for (unsigned int i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        const unsigned int actual_cpu = bpiM5CpuId(cases[i].mpidr);
        if (actual_cpu != cases[i].expected_cpu) {
            fprintf(stderr, "MPIDR %llx: expected CPU%u, got CPU%u\n",
                    (unsigned long long)cases[i].mpidr, cases[i].expected_cpu, actual_cpu);
            return 1;
        }
    }
    puts("M5 CPU identity regression: PASS (host inputs; hardware retest required)");
    return 0;
}
