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
    M5_BLIT_DMA_NOT_CLEARED,
    M5_BLIT_BAD_ADDRESS,
};

struct M5BlitterResult {
    enum M5BlitterError error;
    uint16_t irq_before, irq_cleared, dma, irq;
    unsigned int polls;
    bool busy_seen;
};

struct M5BlitterIdle {
    uint16_t initial, final;
    unsigned int polls;
    bool drained, timeout;
};

// A pending power-on blit can remain busy with DMA disabled. Do not write
// its pointers/control/size until it has finished. This pre-boot operation
// may let inherited DMA change Chip RAM; it must precede saving test RAM.
static inline struct M5BlitterIdle m5BlitterEnsureIdle(
        const struct M5BlitterIO* io, unsigned int max_polls)
{
    struct M5BlitterIdle result={0};
    result.initial=io->read16(io->opaque,0xdff002);
    io->write16(io->opaque,0xdff09a,0x7fff);
    io->write16(io->opaque,0xdff096,0x7fff);
    result.final=io->read16(io->opaque,0xdff002);
    if ((result.initial | result.final) & 0x4000) {
        result.drained=true;
        io->write16(io->opaque,0xdff096,0x8240);
        for (unsigned int poll=0;poll<max_polls;poll++) {
            result.polls=poll+1;
            result.final=io->read16(io->opaque,0xdff002);
            if (!(result.final & 0x4000)) {
                result.final=io->read16(io->opaque,0xdff002);
                if (!(result.final & 0x4000)) break;
            }
            io->delay_us(io->opaque,10);
        }
        result.timeout=!!(result.final & 0x4000);
        io->write16(io->opaque,0xdff096,0x7fff);
    }
    // Acknowledge inherited completion only after settling the old operation.
    // No BLTCON, pointer, modulo or BLTSIZE writes occur in this function.
    if (!result.timeout) io->write16(io->opaque,0xdff09c,0x40);
    return result;
}

static inline struct M5BlitterResult m5BlitterWaitCompletion(
        const struct M5BlitterIO* io, unsigned int max_polls,
        struct M5BlitterResult result)
{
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

static inline struct M5BlitterResult m5BlitterStartAndWait(
        const struct M5BlitterIO* io, uint16_t size, unsigned int max_polls)
{
    struct M5BlitterResult result={0};
    result.irq_before=io->read16(io->opaque,0xdff01e);
    io->write16(io->opaque,0xdff09c,0x40);
    result.irq_cleared=io->read16(io->opaque,0xdff01e);
    if (result.irq_cleared & 0x40) {
        result.error=M5_BLIT_IRQ_NOT_CLEARED;
        return result;
    }
    io->write16(io->opaque,0xdff058,size);
    return m5BlitterWaitCompletion(io,max_polls,result);
}

struct M5BlitterInit {
    uint16_t initial, disabled;
    struct M5BlitterResult completion;
};

// One-time, pre-guest hardware initialization, not a way to interrupt a
// live application's blit. Cold BBUSY need not describe a drainable job.
// With DMA disabled, replace the unknown state with a one-word A-only
// operation. D stays disabled: this job requests no Chip RAM writes.
static inline struct M5BlitterInit m5BlitterInitialize(
        const struct M5BlitterIO* io, uint32_t source, unsigned int max_polls)
{
    struct M5BlitterInit init={0};
    init.initial=io->read16(io->opaque,0xdff002);
    io->write16(io->opaque,0xdff09a,0x7fff);
    io->write16(io->opaque,0xdff096,0x7fff);
    init.disabled=io->read16(io->opaque,0xdff002);
    if (init.disabled & 0x07ff) {
        init.completion.error=M5_BLIT_DMA_NOT_CLEARED;
        return init;
    }
    if ((source & 1) || source>0x7fffe) {
        init.completion.error=M5_BLIT_BAD_ADDRESS;
        return init;
    }
    init.completion.irq_before=io->read16(io->opaque,0xdff01e);
    io->write16(io->opaque,0xdff09c,0x40);
    init.completion.irq_cleared=io->read16(io->opaque,0xdff01e);
    if (init.completion.irq_cleared & 0x40) {
        init.completion.error=M5_BLIT_IRQ_NOT_CLEARED;
        return init;
    }
    io->write16(io->opaque,0xdff040,0); // Disable all channels first, including D.
    io->write16(io->opaque,0xdff042,0); // Area mode, no fill/descending/line.
    io->write16(io->opaque,0xdff044,0xffff);
    io->write16(io->opaque,0xdff046,0xffff);
    for (unsigned int offset=0x48;offset<=0x54;offset+=4) {
        io->write16(io->opaque,0xdff000+offset,source >> 16);
        io->write16(io->opaque,0xdff002+offset,source & 0xffff);
    }
    for (unsigned int offset=0x60;offset<=0x66;offset+=2)
        io->write16(io->opaque,0xdff000+offset,0);
    io->write16(io->opaque,0xdff070,0);
    io->write16(io->opaque,0xdff072,0);
    io->write16(io->opaque,0xdff074,0);
    io->write16(io->opaque,0xdff040,0x0800); // A read only; no destination DMA.
    io->write16(io->opaque,0xdff058,0x0041); // One word, one row, DMA still OFF.
    io->write16(io->opaque,0xdff096,0x8240);
    init.completion=m5BlitterWaitCompletion(io,max_polls,init.completion);
    io->write16(io->opaque,0xdff096,0x7fff);
    return init;
}
