// SPDX-License-Identifier: MPL-2.0
#pragma once

#include "platform/m5_classic_bus.h"

extern struct M5ClassicBus m5_classic_bus;
void m5BusDelayUs(unsigned int us);
void m5BusRequire(bool success);
void m5BusStop(const char* reason);
void m5BusPrepareRuntime(void);
