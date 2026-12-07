// SPDX-License-Identifier: MPL-2.0
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifndef M5_BUS_CHECKS
#define M5_BUS_CHECKS 0
#endif
#ifndef M5_BUS_STATS
#define M5_BUS_STATS 0
#endif
#ifndef M5_BUS_STROBE_WRITES
#define M5_BUS_STROBE_WRITES 1
#endif

// Device accesses and the EL1 physical counter are supplied by the board.
// The same transport is exercised by a host GPIO/CPLD model; no guest API.
struct M5BusIO {
    void* opaque;
    uint32_t (*read)(void*, uintptr_t);
    void (*write)(void*, uintptr_t, uint32_t);
    uint64_t (*ticks)(void*);
    void (*delay_us)(void*, unsigned int);
    uint64_t frequency;
};

struct M5ClassicBus {
    struct M5BusIO io;
    unsigned int error;
    uintptr_t reg;
    uint32_t expected, observed, mask, last_address;
    uint64_t cycles;
    bool audio_ready;
    bool fast_packets; // Pre-boot 500 ns candidate; default retains 2 us.
    bool optimized;
    uint32_t gpio_latches[6]; // Three direction/output pairs; sole writer is CPU0.
    unsigned int packets_since_audit;
    uint64_t io_reads, io_writes;
    bool data_driving;
};

bool m5BusSetup(struct M5ClassicBus* bus);
bool m5BusSetOptimized(struct M5ClassicBus* bus, bool enabled);
bool m5BusAudit(struct M5ClassicBus* bus);
#if (defined(BANANAPI_M5) || defined(M5_BUS_HOST_NATIVE)) && !defined(M5_BUS_LEGACY_IMPLEMENTATION)
#define M5_BUS_NATIVE 1
#include "platform/m5_bus_native.h"
#else
bool m5BusStatusWrite(struct M5ClassicBus* bus, uint16_t value);
bool m5BusStatusRead(struct M5ClassicBus* bus, uint16_t* value);
bool m5BusRead8(struct M5ClassicBus* bus, uint32_t address, uint8_t* value);
bool m5BusRead16(struct M5ClassicBus* bus, uint32_t address, uint16_t* value);
bool m5BusRead32(struct M5ClassicBus* bus, uint32_t address, uint32_t* value);
bool m5BusRead64(struct M5ClassicBus* bus, uint32_t address, uint64_t* value);
bool m5BusRead128(struct M5ClassicBus* bus, uint32_t address, uint64_t* hi, uint64_t* lo);
bool m5BusWrite8(struct M5ClassicBus* bus, uint32_t address, uint8_t value);
bool m5BusWrite16(struct M5ClassicBus* bus, uint32_t address, uint16_t value);
bool m5BusWrite32(struct M5ClassicBus* bus, uint32_t address, uint32_t value);
bool m5BusWrite64(struct M5ClassicBus* bus, uint32_t address, uint64_t value);
bool m5BusWrite128(struct M5ClassicBus* bus, uint32_t address, uint64_t hi, uint64_t lo);
uint32_t m5BusInputs(struct M5ClassicBus* bus, unsigned int bank);
#endif
// Finite best effort: assert reset, lower strobes, release GPIO, stop clock.
// It does not abort an already latched CPLD Amiga bus cycle.
void m5BusQuiesce(struct M5ClassicBus* bus);

void m5BusValidationConsole(void);
