// SPDX-License-Identifier: MPL-2.0
// Boot-time ROM/RAM mapping only. All SD commands and AmigaOS IO are68k.
#include <stdbool.h>
#include <stdint.h>
#include "A64.h"
#include "boards.h"
#include "globals.h"
#include "HunkLoader.h"
#include "mmu.h"
#include "support.h"
#include "tlsf.h"
#include "platform/m5_pistorm.h"
#include "platform/m5_sd_boot.h"
#include "m5_sd_files.h"

__asm__(".pushsection .rodata\n.balign 4096\n"
        ".global m5_sd_rom\nm5_sd_rom:\n.incbin \"" M5_SD_ROM_FILE "\"\n"
        ".global m5_sd_rom_end\nm5_sd_rom_end:\n.balign 4096\n"
        ".global m5_kick\nm5_kick:\n.incbin \"" M5_KICK_FILE "\"\n"
        ".global m5_kick_end\nm5_kick_end:\n.popsection\n");
extern const uint8_t m5_sd_rom[],m5_sd_rom_end[],m5_kick[],m5_kick_end[];
#include "../boards/68040.library.h"

bool m5_sd_requested;

static void mapRom(struct ExpansionBoard* board)
{
    uint32_t size=(uint32_t)(m5_sd_rom_end-m5_sd_rom);
    const uint32_t flags=MMU_ACCESS | MMU_ISHARE | MMU_ALLOW_EL0 | MMU_READ_ONLY | MMU_ATTR_CACHED;
    mmu_map(mmu_virt2phys((uintptr_t)m5_sd_rom),board->map_base,size,flags,0);
    uint32_t module_size=(GetHunkFileSize(__68040_library)+4095) & ~4095U;
    if (size!=0x10000 || module_size>0x10000) m5BusStop("SD ROM module layout mismatch");
    void* module=tlsf_malloc_aligned(tlsf,module_size,4096);
    if (!module) m5BusStop("SD ROM library allocation failed");
    if (!LoadHunkFile(__68040_library,module,(void*)(uintptr_t)(board->map_base+0x10000)))
        m5BusStop("SD ROM68040.library load failed");
    mmu_map(mmu_virt2phys((uintptr_t)module),board->map_base+0x10000,module_size,flags,0);
    clear_entire_dcache();
    kprintf("[SD] Existing ZIII boot-ROM mechanism mapped at %08x; pure68k SD + existing68040.library\n",
            board->map_base);
}

static struct ExpansionBoard sd_board={m5_sd_rom,0x10000,0,1,0,mapRom};
static void* __attribute__((used,section(".boards.z3"))) sd_board_entry=&sd_board;

void m5SdBootPrepare(void)
{
    if ((uintptr_t)m5_kick_end-(uintptr_t)m5_kick!=0x80000 ||
        m5_kick[2]!=0x4e || m5_kick[3]!=0xf9) m5BusStop("SD boot requires normalized512K Kickstart");
    // The existing system-memory list excludes JIT, MMU and relocated kernel.
    // Reserve real RAM for the68k boot ROM's standard Exec AddMemList call.
    if (!sys_memory || sys_memory[0].mb_Base!=0x10000000 || sys_memory[0].mb_Size<=0x04000000)
        m5BusStop("SD boot64MiB Fast RAM reservation unavailable");
    sys_memory[0].mb_Base+=0x04000000;
    sys_memory[0].mb_Size-=0x04000000;
    mmu_map(0x10000000,0x10000000,0x04000000,
            MMU_ACCESS | MMU_ISHARE | MMU_ALLOW_EL0 | MMU_ATTR_CACHED,0);
    const uintptr_t physical=mmu_virt2phys((uintptr_t)m5_kick);
    const uint32_t flags=MMU_ACCESS | MMU_ISHARE | MMU_ALLOW_EL0 | MMU_READ_ONLY | MMU_ATTR_CACHED;
    mmu_map(physical,0xf80000,0x80000,flags,0);
    mmu_map(physical,0xe00000,0x80000,flags,0);
    // Reuse the established ROM-overlay fault handler's kernel view. This
    // remaps a virtual alias; it never writes physical firmware RAM at E00000.
    mmu_map(physical,0xffffff9000e00000UL,0x80000,
            MMU_ACCESS | MMU_ISHARE | MMU_READ_ONLY | MMU_ATTR_CACHED,0);
    extern uint32_t rom_mapped;
    rom_mapped=1;
    globals.zorro_disable=false;
    sd_board.enabled=1;
    clear_entire_dcache();
    kprintf("[SD] File Kickstart mapped read-only; real Fast RAM10000000-13ffffff; SD IO is68k only\n");
}
