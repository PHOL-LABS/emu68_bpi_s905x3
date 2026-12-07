// Host regression for the production completion guard, not a hardware result.
#include <assert.h>
#include <stdio.h>
#include "platform/m5_blitter_wait.h"

struct Model {
    unsigned int mode, dma_reads, irq_reads, delays, starts, clears;
    bool started;
};

static uint16_t read16(void* opaque, uint32_t address)
{
    struct Model* m=opaque;
    if (address==0xdff01e) {
        m->irq_reads++;
        if (!m->started) return (!m->clears || m->mode==1) ? 0x40 : 0;
        if (m->mode==2) return 0;
        return 0x40;
    }
    assert(address==0xdff002 && m->started);
    m->dma_reads++;
    if (m->mode==3) return 0;
    // Mode4: an initial false idle/completion pair followed by busy. The
    // confirmation must reject that pair and wait for actual completion.
    if (m->mode==4 && m->dma_reads==3) return 0x4240;
    if (m->mode==5 && m->dma_reads<=3) return 0x4240;
    return 0x0240;
}

static void write16(void* opaque, uint32_t address, uint16_t value)
{
    struct Model* m=opaque;
    if (address==0xdff09c) {
        assert(value==0x40 && !m->started);
        m->clears++;
    } else {
        assert(address==0xdff058 && value==0x1020 && m->clears==1 && !m->started);
        m->starts++;
        m->started=true;
    }
}

static void delayUs(void* opaque, unsigned int us)
{
    assert(us==10);
    ((struct Model*)opaque)->delays++;
}

int main(void)
{
    for (unsigned int mode=0;mode<6;mode++) {
        struct Model model={.mode=mode};
        struct M5BlitterIO io={&model,read16,write16,delayUs};
        struct M5BlitterResult result=m5BlitterStartAndWait(&io,0x1020,8);
        assert(model.clears==1 && result.irq_before==0x40);
        if (mode==1) {
            assert(result.error==M5_BLIT_IRQ_NOT_CLEARED && model.starts==0 && model.dma_reads==0);
        } else {
            assert(model.starts==1 && result.irq_cleared==0);
            if (mode==2) assert(result.error==M5_BLIT_TIMEOUT && result.polls==8 && model.delays==8);
            else if (mode==3) assert(result.error==M5_BLIT_DMA_DISABLED && result.polls==1);
            else {
                assert(result.error==M5_BLIT_OK && model.dma_reads>=3);
                if (mode==0) assert(!result.busy_seen && result.polls==1);
                if (mode==4 || mode==5) assert(result.busy_seen && result.polls>=2);
            }
        }
    }
    puts("Blitter guard: stale IRQ blocks launch, fast completion, timeout, lost DMA, false-idle confirmation, busy-to-idle PASS");
}
