// SPDX-License-Identifier: MPL-2.0
// Pre-guest hardware initialization shared by automatic and diagnostic boots.
#include "support.h"
#include "ps_protocol.h"
#include "platform/m5_pistorm.h"
#include "platform/m5_blitter_wait.h"
#include "platform/m5_sd_boot.h"

static bool blitter_initialized;

static uint16_t blitterRead(void* opaque, uint32_t address)
{
    (void)opaque;
    return ps_read_16_int(address);
}

static void blitterWrite(void* opaque, uint32_t address, uint16_t value)
{
    (void)opaque;
    ps_write_16_int(address,value);
}

static void blitterDelay(void* opaque, unsigned int us)
{
    (void)opaque;
    m5BusDelayUs(us);
}

void m5BusEnsureBlitterIdle(void)
{
    const struct M5BlitterIO io={NULL,blitterRead,blitterWrite,blitterDelay};
    if (!blitter_initialized) {
        struct M5BlitterInit init=m5BlitterInitialize(&io,0x4f000,10000);
#if M5_DIAGNOSTICS
        struct M5BlitterResult done=init.completion;
        kprintf("[BI] initial=%04x disabled=%04x error=%u polls=%u busy_seen=%u IRQbefore=%04x IRQclear=%04x DMA=%04x IRQ=%04x\n",
                init.initial,init.disabled,done.error,done.polls,done.busy_seen,
                done.irq_before,done.irq_cleared,done.dma,done.irq);
        kprintf("[BI] DMACONR=%04x INTREQR=%04x VPOSR=%04x VHPOSR=%04x\n",
                ps_read_16_int(0xdff002),ps_read_16_int(0xdff01e),
                ps_read_16_int(0xdff004),ps_read_16_int(0xdff006));
#endif
        if (init.completion.error) m5BusStop("cold A-only blitter initialization failed; no retry");
        if (ps_read_16_int(0xdff002) & 0x07ff) m5BusStop("cold initialization DMA disabled");
        blitter_initialized=true;
    }
    struct M5BlitterIdle idle=m5BlitterEnsureIdle(&io,10000);
#if M5_DIAGNOSTICS
    kprintf("[BD] INITIAL IDLE initial=%04x final=%04x drained=%u polls=%u timeout=%u\n",
            idle.initial,idle.final,idle.drained,idle.polls,idle.timeout);
#endif
    if (idle.timeout) m5BusStop("inherited blitter did not become idle; no blitter register programming attempted");
}

void m5BusPrepareRuntime(void)
{
    // Called at EL1 after the reset pulse, before the existing CPU engine.
    m5BusEnsureBlitterIdle();
    if (!m5BusAudit(&m5_classic_bus)) m5BusStop("GPIO audit failed");
#ifdef M5_SD_BOOT
    if (m5_sd_requested) {
        m5SdBootPrepare();
        return;
    }
#endif
#if M5_DIAGNOSTICS
    m5BusPrepareDiagnosticROM();
#endif
}

#if !M5_DIAGNOSTICS
// Preserve the existing PiStorm diagnostic hooks without linking test code.
void ps_memtest(unsigned int size)
{
    (void)size;
    kprintf("[M5] Rebuild with M5_DIAGNOSTICS=ON for memory tests\n");
}

void ps_buptest(unsigned int size, unsigned int iterations)
{
    (void)size;
    (void)iterations;
    kprintf("[M5] Rebuild with M5_DIAGNOSTICS=ON for bus tests\n");
}
#endif
