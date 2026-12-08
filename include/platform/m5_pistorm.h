// SPDX-License-Identifier: MPL-2.0
#pragma once

#include "platform/m5_classic_bus.h"

extern struct M5ClassicBus m5_classic_bus;
void m5BusDelayUs(unsigned int us);
void m5BusStop(const char* reason);
static inline __attribute__((always_inline)) void m5BusRequire(bool success)
{
#if M5_BUS_CHECKS
    if (!success) m5BusStop("classic bus failure");
#else
    (void)success; // Evaluate the operation, omit the result branch entirely.
#endif
}
void m5BusPrepareRuntime(void);
void m5BusEnsureBlitterIdle(void);
#if M5_DIAGNOSTICS
void m5BusPrepareDiagnosticROM(void);
#endif
