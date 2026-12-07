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

struct ColdModel {
    unsigned int mode, reads, active_reads, enables, disables, acks, delays;
    bool enabled;
};

static uint16_t coldRead(void* opaque, uint32_t address)
{
    struct ColdModel* m=opaque;
    assert(address==0xdff002);
    m->reads++;
    if (!m->enabled) {
        if (m->mode==0 || (m->mode==3 && m->reads==1)) return 0;
        return 0x4000;
    }
    m->active_reads++;
    bool busy=m->mode==2 || m->active_reads<=3;
    if (m->mode==4) busy=m->active_reads==2;
    return 0x0240 | (busy ? 0x4000 : 0);
}

static void coldWrite(void* opaque, uint32_t address, uint16_t value)
{
    struct ColdModel* m=opaque;
    if (address==0xdff09a) { assert(value==0x7fff); return; }
    if (address==0xdff09c) {
        assert(value==0x40 && !m->enabled && m->mode!=2);
        m->acks++;
        return;
    }
    // Explicitly reject programming any BLTCON, pointer, modulo or SIZE
    // while resolving inherited busy state.
    assert(address==0xdff096);
    if (value==0x7fff) { m->enabled=false; m->disables++; }
    else { assert(value==0x8240 && !m->enabled); m->enabled=true; m->enables++; }
}

static void coldDelay(void* opaque, unsigned int us)
{
    assert(us==10);
    ((struct ColdModel*)opaque)->delays++;
}

struct InitModel {
    uint16_t registers[64], dma;
    unsigned int mode, starts, clears, active_reads, programs;
    bool enabled;
};

static uint16_t initRead(void* opaque, uint32_t address)
{
    struct InitModel* m=opaque;
    if (address==0xdff01e) {
        if (m->mode==3 || !m->clears) return 0x40;
        return m->enabled && m->mode!=6 && m->active_reads>=4 ? 0x40 : 0;
    }
    assert(address==0xdff002);
    if (!m->enabled) return m->dma | (m->mode ? 0x4000 : 0);
    m->active_reads++;
    if (m->mode==5) return 0;
    bool busy=m->mode==2 || m->active_reads<4;
    if (m->mode==7 && m->active_reads==5) busy=true;
    return 0x0240 | (busy ? 0x4000 : 0);
}

static void initWrite(void* opaque, uint32_t address, uint16_t value)
{
    struct InitModel* m=opaque;
    if (address==0xdff09a) { assert(value==0x7fff); return; }
    if (address==0xdff09c) {
        assert(value==0x40 && !m->starts && !m->enabled);
        m->clears++;
        return;
    }
    if (address==0xdff096) {
        if (value==0x7fff) {
            m->dma=m->mode==4 ? 0x0240 : 0;
            m->enabled=false;
        } else {
            assert(value==0x8240 && !m->enabled && m->starts==1);
            assert(m->registers[0x40/2]==0x0800 && m->registers[0x42/2]==0);
            assert(m->registers[0x44/2]==0xffff && m->registers[0x46/2]==0xffff);
            for (unsigned int offset=0x48;offset<=0x54;offset+=4) {
                assert(m->registers[offset/2]==4);
                assert(m->registers[(offset+2)/2]==0xf000);
            }
            for (unsigned int offset=0x60;offset<=0x66;offset+=2)
                assert(m->registers[offset/2]==0);
            m->dma=0x0240;
            m->enabled=true;
        }
        return;
    }
    // Reject CPU Chip RAM writes, unknown register writes and all BLT
    // programming with DMA active. Initialization must never enable D.
    assert(address>=0xdff040 && address<=0xdff074 && !(address & 1));
    assert(!m->enabled && !m->dma && m->clears==1 && m->mode!=3);
    unsigned int offset=address-0xdff000;
    if (offset==0x40) assert(!(value & 0x0100));
    if (offset==0x58) {
        assert(value==0x0041 && !m->starts && m->registers[0x40/2]==0x0800);
        m->starts++;
    }
    m->registers[offset/2]=value;
    m->programs++;
}

static void initDelay(void* opaque, unsigned int us)
{
    (void)opaque;
    assert(us==10);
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
    for (unsigned int mode=0;mode<5;mode++) {
        struct ColdModel model={.mode=mode};
        struct M5BlitterIO io={&model,coldRead,coldWrite,coldDelay};
        struct M5BlitterIdle result=m5BlitterEnsureIdle(&io,8);
        assert(!model.enabled);
        if (mode==0) assert(!result.drained && !result.timeout && model.enables==0 && model.disables==1);
        else {
            assert(result.drained && model.enables==1 && model.disables==2);
            if (mode==2) assert(result.timeout && result.polls==8 && model.acks==0);
            else assert(!result.timeout && !(result.final & 0x4000) && result.polls>=2);
        }
        if (mode!=2) assert(model.acks==1);
    }
    puts("Cold blitter: already idle, inherited busy drain, timeout, first-read false idle, idle recheck; no blitter programming PASS");
    for (unsigned int mode=0;mode<8;mode++) {
        struct InitModel model={.mode=mode};
        struct M5BlitterIO io={&model,initRead,initWrite,initDelay};
        struct M5BlitterInit result=m5BlitterInitialize(&io,0x4f000,8);
        assert(!model.enabled);
        if (mode==4) {
            assert(result.completion.error==M5_BLIT_DMA_NOT_CLEARED && model.programs==0);
        } else if (mode==3) {
            assert(result.completion.error==M5_BLIT_IRQ_NOT_CLEARED && model.programs==0);
        } else {
            assert(model.starts==1 && model.clears==1 && model.dma==0);
            if (mode==2 || mode==6)
                assert(result.completion.error==M5_BLIT_TIMEOUT && result.completion.polls==8);
            else if (mode==5) assert(result.completion.error==M5_BLIT_DMA_DISABLED);
            else assert(result.completion.error==M5_BLIT_OK && result.completion.irq==0x40);
        }
    }
    for (unsigned int i=0;i<2;i++) {
        struct InitModel model={0};
        struct M5BlitterIO io={&model,initRead,initWrite,initDelay};
        struct M5BlitterInit result=m5BlitterInitialize(&io,i ? 0x80000 : 0x4f001,8);
        assert(result.completion.error==M5_BLIT_BAD_ADDRESS && !model.programs && !model.enabled);
    }
    puts("Cold A-only init: DMA-off programming, D disabled, bounded pointers/one start, fresh completion, timeout/lost DMA/stale IRQ/clear failure/invalid source PASS");
}
