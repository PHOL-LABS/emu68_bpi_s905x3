// SPDX-License-Identifier: MPL-2.0
#pragma once
#include <stdbool.h>

#ifdef M5_SD_BOOT
extern bool m5_sd_requested;
void m5SdBootPrepare(void);
#endif
