// SPDX-License-Identifier: MPL-2.0

#include <stdint.h>

#include "A64.h"
#include "config.h"
#include "devicetree.h"
#include "mmu.h"
#include "platform/bananapi_m5.h"
#include "support.h"
#ifdef PISTORM_CLASSIC
#include "globals.h"
#include "ps_protocol.h"
#include "platform/m5_pistorm.h"
#include "platform/m5_sd_boot.h"
#endif

extern volatile uint8_t boot_lock;
static unsigned int requested_cpu;

// The standalone entry ABI exposes framebuffer geometry. This target is
// headless, so advertise no framebuffer to either existing CPU engine.
void* framebuffer;
uint32_t pitch;
uint32_t fb_width;
uint32_t fb_height;

static void haltBoot(const char* reason)
{
    kprintf("[M5] Boot stopped: %s\n", reason);
    while (1) {
        __asm__ volatile("wfe");
    }
}

static void checkFirmwareReservations(void)
{
    const struct fdt_header* header = dt_fdt_base();
    const uint32_t length = BE32(header->totalsize);
    uint32_t offset = BE32(header->off_mem_rsvmap);
    if (!offset || (offset & 7)) {
        haltBoot("invalid DT reservation map");
    }
    while ((uint64_t)offset + sizeof(struct fdt_reserve_entry) <= length) {
        const struct fdt_reserve_entry* entry = (const void*)((uintptr_t)header + offset);
        const uint64_t address = BE64(entry->address);
        const uint64_t size = BE64(entry->size);
        if (!address && !size) {
            return;
        }
        if (address + size < address ||
            (address < BPI_M5_RAM_END && address + size > BPI_M5_RAM_START)) {
            haltBoot("firmware reservation overlaps the first-boot RAM window");
        }
        offset += sizeof(*entry);
    }
    haltBoot("unterminated DT reservation map");
}

void bpiM5PrepareMemory(void)
{
#ifdef PISTORM_CLASSIC
    // Classic builds use the fitted ROM or the board's embedded ROM. Legacy
    // Pi ROM-copy backing and VideoCore mappings use low physical RAM,
    // which is reserved firmware memory on M5, so refuse those modes.
    if (dt_find_property(dt_find_node("/chosen"),"linux,initrd-start") ||
        dt_find_property(dt_find_node("/emu68"),"vc4-mem") ||
        dt_find_property(dt_find_node("/emu68/defaults"),"fast-page-zero")) {
        haltBoot("M5 classic target does not accept initrd/VC4/fast-page-zero; use M5_SD_BOOT for an embedded ROM");
    }
#endif
    of_node_t* memory = dt_find_node("/memory");
    of_property_t* reg = dt_find_property(memory, "reg");
    const int address_cells = dt_get_property_value_u32(memory, "#address-cells", 1, TRUE);
    const int size_cells = dt_get_property_value_u32(memory, "#size-cells", 1, TRUE);
    const unsigned int stride = address_cells + size_cells;

    // The supplied DT uses one-cell addresses/sizes. Refuse incompatible DTs.
    if (!reg || address_cells != 1 || size_cells != 1 || reg->op_length < 8 || reg->op_length % 8) {
        haltBoot("use the supplied emu68-bananapi-m5.dtb");
    }
    uint32_t* ranges = reg->op_value;
    bool found = false;
    for (unsigned int i = 0; i < reg->op_length / sizeof(uint32_t); i += stride) {
        const uint64_t base = BE32(ranges[i]);
        const uint64_t end = base + BE32(ranges[i + 1]);
        if (base <= BPI_M5_RAM_START && end >= BPI_M5_RAM_END) {
            found = true;
        }
    }
    if (!found) {
        haltBoot("bootloader RAM description does not cover 256 MiB to 2 GiB");
    }
    checkFirmwareReservations();

    // Keep BL31/BL32, boot files and high peripheral/firmware regions out of
    // the allocator. U-Boot may have replaced the DT's original memory range.
    bzero(ranges, reg->op_length);
    ranges[0] = BE32(BPI_M5_RAM_START);
    ranges[1] = BE32(BPI_M5_RAM_END - BPI_M5_RAM_START);
    reg->op_length = 8;
}

void platform_init(void)
{
    // AO UART, GIC-400 and main peripheral registers, at real bus addresses.
    mmu_map(0xff000000, bpiM5PeripheralAddress(0xff000000), 0x01000000,
            MMU_ACCESS | MMU_NS | MMU_ALLOW_EL0 | MMU_ATTR_DEVICE, 0);
    bpiM5UseMappedUART();
    setup_serial();
#ifdef PISTORM_CLASSIC
    // Native bus access may also be called from the existing EL0 CPU loop.
    uint64_t counter_control;
    __asm__ volatile("mrs %0, CNTKCTL_EL1" : "=r"(counter_control));
    counter_control |= 1; // EL0PCTEN, preserve all other timer controls
    __asm__ volatile("msr CNTKCTL_EL1, %0; isb" :: "r"(counter_control) : "memory");
#endif
    kprintf("[M5] EL1 bare-metal startup; RAM restricted to 256 MiB-2 GiB\n");
}

void platform_post_init(void)
{
#ifdef PISTORM_CLASSIC
    // No Pi firmware, VideoCore framebuffer or injected Broadcom drivers.
    // Guest Amiga accesses use the existing PiStorm fault/CPU paths.
    globals.zorro_disable=true;
    globals.fast_page_zero=false;
    globals.block_c0=false;
#if M5_DIAGNOSTICS
    m5BusValidationConsole();
#elif defined(M5_SD_BOOT)
    m5_sd_requested=true;
    kprintf("[M5] Automatic boot: embedded Kickstart and pure68k SD driver\n");
#else
    kprintf("[M5] Automatic boot: fitted Amiga ROM\n");
#endif
    ps_pulse_reset();
    m5BusPrepareRuntime();
#else
    kprintf("[M5] First-boot target: real AO UART, existing 68k engine; PiStorm bus not enabled\n");
#endif
}

void bpiM5StartSecondary(unsigned int cpu_id, uintptr_t entry)
{
    __atomic_store_n(&requested_cpu, cpu_id, __ATOMIC_RELEASE);
    // The EL1 entry needs an identity mapping until it branches to the kernel
    // address. EL0 cannot access this reserved kernel range.
    mmu_map(entry & ~0x1fffffUL, entry & ~0x1fffffUL, KERNEL_SYS_PAGES << 21,
            MMU_ACCESS | MMU_ISHARE | MMU_ATTR_CACHED, 0);
    clear_entire_dcache();

    // PSCI CPU_ON through the EL3 firmware. No HVC or EL2 service is added.
    register uint64_t x0 __asm__("x0") = 0xc4000003;
    register uint64_t x1 __asm__("x1") = cpu_id;
    register uint64_t x2 __asm__("x2") = entry;
    register uint64_t x3 __asm__("x3") = 0;
    __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3)
                     : : "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11",
                         "x13", "x14", "x15", "x16", "x17", "memory");
    if ((int64_t)x0 != 0) {
        kprintf("[M5] PSCI CPU_ON CPU%d returned %lld\n", cpu_id, (int64_t)x0);
        haltBoot("secondary CPU could not start");
    }

    uint64_t start;
    uint64_t now;
    uint64_t frequency;
    __asm__ volatile("mrs %0, CNTPCT_EL0" : "=r"(start));
    __asm__ volatile("mrs %0, CNTFRQ_EL0" : "=r"(frequency));
    while (__atomic_load_n(&boot_lock, __ATOMIC_ACQUIRE)) {
        __asm__ volatile("mrs %0, CNTPCT_EL0" : "=r"(now));
        if (now - start > 5 * frequency) {
            haltBoot("secondary CPU startup timed out");
        }
        __asm__ volatile("yield");
    }
}

void bpiM5CheckSecondary(uint64_t entry_mpidr, uint64_t entry_el, uint64_t el1_mpidr)
{
    const unsigned int expected_cpu = __atomic_load_n(&requested_cpu, __ATOMIC_ACQUIRE);
    const uint64_t affinity_mask = 0xff00ffffffULL;
    const uint64_t expected_affinity = (uint64_t)expected_cpu << BPI_M5_CPU_AFFINITY_SHIFT;
    kprintf("[M5] CPU%u entry EL%u MPIDR=%016llx; EL1 MPIDR=%016llx\n",
            expected_cpu, (unsigned int)(entry_el >> 2), entry_mpidr, el1_mpidr);

    // Both readings must identify the requested core, with Aff0/Aff2/Aff3
    // zero. Keep this check before releasing the startup handshake.
    if ((entry_mpidr & affinity_mask) != expected_affinity ||
        (el1_mpidr & affinity_mask) != expected_affinity) {
        haltBoot("secondary CPU affinity mismatch; capture the entry and EL1 MPIDR values");
    }
}

// PSCI may enter at EL1. The existing shared path already handles EL2.
// Set endianness before reading data, use the published tables and stack,
// then branch to the existing secondary_boot with the usual core roles.
__asm__(
".balign 32\n"
".global bpi_m5_secondary_el1\n"
"bpi_m5_secondary_el1:\n"
"    mrs x10, SCTLR_EL1\n"
"    orr x10, x10, #(1 << 25) | (1 << 24)\n"
"    msr SCTLR_EL1, x10\n"
"    isb\n"
"    adrp x9, temp_stack\n"
"    add x9, x9, :lo12:temp_stack\n"
"    ldr x9, [x9]\n"
"    mov sp, x9\n"
"    mov x10, #0x00300000\n"
"    msr CPACR_EL1, x10\n"
"    ldr x10, =" xstr(MMU_ATTR_ENTRIES) "\n"
"    msr MAIR_EL1, x10\n"
"    ldr x10, =0x1b5193519\n"
"    msr TCR_EL1, x10\n"
"    adrp x10, mmu_user_L1\n"
"    msr TTBR0_EL1, x10\n"
"    adrp x10, mmu_kernel_L1\n"
"    msr TTBR1_EL1, x10\n"
"    dsb sy\n"
"    isb\n"
"    mrs x10, SCTLR_EL1\n"
"    orr x10, x10, #1\n"
"    msr SCTLR_EL1, x10\n"
"    isb\n"
"    mov x0, x19\n"
"    mov x1, x20\n"
"    ldr x30, =secondary_boot\n"
"    br x30\n"
"    .ltorg\n"
);
