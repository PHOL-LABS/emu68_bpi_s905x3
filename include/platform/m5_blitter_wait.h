// SPDX-License-Identifier: MPL-2.0
#pragma once

#include <stdbool.h>
#include <stdint.h>

// Pre-boot real-blitter completion guard. Callbacks also allow testing the
// start/acknowledgement ordering on the host without an Amiga attached.
struct M5BlitterIO {
    void* opaque;
    uint16_t (*read16)(void*, uint32_t);
    void (*write16)(void*, uint32_t, uint16_t);
    void (*delay_us)(void*, unsigned int);
};

enum M5BlitterError {
    M5_BLIT_OK,
    M5_BLIT_IRQ_NOT_CLEARED,
    M5_BLIT_DMA_DISABLED,
    M5_BLIT_TIMEOUT,
};

struct M5BlitterResult {
    enum M5BlitterError error;
    uint16_t irq_before, irq_cleared, dma, irq;
    unsigned int polls;
    bool busy_seen;
};

static inline struct M5BlitterResult m5BlitterStartAndWait(
        const struct M5BlitterIO* io, uint16_t size, unsigned int max_polls)
{
    struct M5BlitterResult result={0};
    result.irq_before=io->read16(io->opaque,0xdff01e);
    io->write16(io->opaque,0xdff09c,0x40);
    result.irq_cleared=io->read16(io->opaque,0xdff01e);
    if (result.irq_cleared & 0x40) {
        result.error=M5_BLIT_IRQ_NOT_CLEARED;
        return result; // Never launch with stale completion feedback.
    }
    io->write16(io->opaque,0xdff058,size);
    // HRM recommends a dummy custom/Chip access before testing blitter busy
    // on older Agnus revisions. A short blit need not be observed busy.
    result.dma=io->read16(io->opaque,0xdff002);
    result.busy_seen=!!(result.dma & 0x4000);
    for (unsigned int poll=0;poll<max_polls;poll++) {
        result.polls=poll+1;
        result.dma=io->read16(io->opaque,0xdff002);
        result.irq=io->read16(io->opaque,0xdff01e);
        result.busy_seen |= !!(result.dma & 0x4000);
        if ((result.dma & 0x0240)!=0x0240) {
            result.error=M5_BLIT_DMA_DISABLED;
            return result;
        }
        if (!(result.dma & 0x4000) && (result.irq & 0x40)) {
            // Confirm idle and the newly asserted completion a second time
            // before the caller disables DMA or reads the destination.
            result.dma=io->read16(io->opaque,0xdff002);
            result.irq=io->read16(io->opaque,0xdff01e);
            result.busy_seen |= !!(result.dma & 0x4000);
            if (!(result.dma & 0x4000) && (result.irq & 0x40) &&
                (result.dma & 0x0240)==0x0240) return result;
        }
        io->delay_us(io->opaque,10);
    }
    result.error=M5_BLIT_TIMEOUT;
    return result;
}
