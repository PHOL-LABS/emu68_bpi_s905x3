#!/usr/bin/env python3
"""Package an M5 SD image from an Emu68 Image, handoff DTB and signed U-Boot.

Uses Python's standard library; creates a new regular image file only.
The bootloader must be upstream U-Boot's signed u-boot.bin.sd.bin for M5.
"""

import argparse
import hashlib
from pathlib import Path
import struct
import zlib

from m5_smoke import make_smoke

SECTOR = 512
PARTITION_START = 16 * 1024 * 1024
IMAGE_SIZE = 128 * 1024 * 1024

BOOT_COMMANDS = """echo Emu68 Banana Pi M5 first boot - PiStorm header unused
setenv kernel_addr_r 0x10080000
setenv fdt_addr_r 0x08000000
setenv ramdisk_addr_r 0x09000000
setenv fdt_high 0xffffffffffffffff
setenv initrd_high 0xffffffffffffffff
if test "${emu68_mode}" = "interpreter"; then
    setenv smoke_file INTERP.HNK
else
    setenv smoke_file JIT.HNK
fi
if fatload mmc 0:1 ${kernel_addr_r} EMU68.IMG; then
    if fatload mmc 0:1 ${fdt_addr_r} M5.DTB; then
        fdt addr ${fdt_addr_r}
        fdt resize 0x10000
        if fatload mmc 0:1 ${ramdisk_addr_r} ${smoke_file}; then
            setenv initrd_size ${filesize}
            booti ${kernel_addr_r} ${ramdisk_addr_r}:${initrd_size} ${fdt_addr_r}
        fi
    fi
fi
echo ERROR - Emu68 did not take control; inspect the UART log
"""

NATIVE_BOOT_COMMANDS = """echo Emu68 Banana Pi M5 NATIVE CLASSIC v1 - INSTALLED A2000
setenv kernel_addr_r 0x10080000
setenv fdt_addr_r 0x08000000
setenv fdt_high 0xffffffffffffffff
if fatload mmc 0:1 ${kernel_addr_r} EMU68.IMG; then
    if fatload mmc 0:1 ${fdt_addr_r} M5.DTB; then
        fdt addr ${fdt_addr_r}
        fdt resize 0x10000
        if test "${emu68_mode}" = "interpreter"; then
            fdt set /emu68/defaults enable-interpreter
        fi
        if test -n "${emu68_rom_crc}"; then
            fdt set /emu68/m5 rom-crc32 "<${emu68_rom_crc}>"
        fi
        booti ${kernel_addr_r} - ${fdt_addr_r}
    fi
fi
echo ERROR - native Emu68 did not take control; inspect UART
"""


def make_boot_script(commands):
    text = commands.encode("ascii")
    data = struct.pack(">II", len(text), 0) + text
    # Legacy U-Boot script image: Linux, AArch64, script, uncompressed.
    header = bytearray(struct.pack(">7I4B32s", 0x27051956, 0, 0, len(data), 0, 0,
                                   zlib.crc32(data), 5, 22, 6, 0, b"Emu68 M5 first boot"))
    struct.pack_into(">I", header, 4, zlib.crc32(header))
    return header + data


def short_name(name):
    parts = name.upper().split(".")
    if len(parts) != 2 or not 1 <= len(parts[0]) <= 8 or not 1 <= len(parts[1]) <= 3:
        raise ValueError("Expected an 8.3 filename: " + name)
    return (parts[0].ljust(8) + parts[1].ljust(3)).encode("ascii")


def make_image(kernel, dtb, bootloader, cpu_checks=False, gpio_probe=False, gpio_loopback=False,
               pistorm_probe=False, straight_header=False, clock_probe=False, mclk_probe=False, cpld_clock=False,
               cpld_status=False, cpld_data=False, cpld_write=False, direct_clock=False, cpld_checks=False, amiga_reset=False, rom_read=False, native_bus=False, native_readme=None):
    if sum(bool(option) for option in (cpu_checks, gpio_probe, gpio_loopback, pistorm_probe, straight_header, clock_probe, mclk_probe, cpld_clock, cpld_status, cpld_data, cpld_write, direct_clock, cpld_checks, amiga_reset, rom_read, native_bus)) > 1:
        raise ValueError("Select one test payload, not both or multiple tests")
    if len(kernel) < 64 or kernel[56:60] != b"ARM\x64":
        raise ValueError("Kernel is not an AArch64 Image")
    if struct.unpack_from("<Q", kernel, 8)[0] != 0x80000:
        raise ValueError("Unexpected kernel text offset")
    if struct.unpack_from("<Q", kernel, 24)[0] != 0xb:
        raise ValueError("Expected the big-endian Emu68 Image header")
    if len(kernel) > 32 * 1024 * 1024:
        raise ValueError("Kernel exceeds the reserved first-boot memory")
    if len(dtb) < 40 or dtb[:4] != b"\xd0\x0d\xfe\xed":
        raise ValueError("Invalid DTB")
    if not 512 <= len(bootloader) < PARTITION_START:
        raise ValueError("Signed bootloader must fit before the FAT partition")

    payload = make_smoke
    commands = BOOT_COMMANDS
    if cpu_checks:
        from m5_cpu_checks import make_cpu_checks
        payload = make_cpu_checks
        commands = commands.replace("first boot -", "CPU checks -", 1)
    if gpio_probe:
        from m5_gpio_probe import make_gpio_probe
        payload = make_gpio_probe
        commands = commands.replace("first boot - PiStorm header unused", "AO8 input probe - disconnect PiStorm", 1)
    if gpio_loopback:
        from m5_gpio_loopback import make_gpio_loopback
        payload = make_gpio_loopback
        commands = commands.replace("first boot - PiStorm header unused", "X0-AO8 loopback v2 - disconnect PiStorm", 1)
    if pistorm_probe:
        from m5_pistorm_probe import make_pistorm_probe
        payload = make_pistorm_probe
        commands = commands.replace("first boot - PiStorm header unused", "PiStorm TMS input probe - no bus clock", 1)
    if straight_header:
        from m5_straight_header import make_straight_header, make_straight_preflight
        payload = make_straight_header
        commands = commands.replace("first boot - PiStorm header unused", "STRAIGHT HEADER v1 - INPUTS ONLY", 1)
        commands = commands.replace("setenv kernel_addr_r", make_straight_preflight() + "setenv kernel_addr_r", 1)
    if clock_probe:
        from functools import partial
        from m5_straight_header import make_straight_header, make_straight_preflight
        payload = partial(make_straight_header, clock_probe=True)
        commands = commands.replace("first boot - PiStorm header unused", "PIN7 CLOCK SCOPE v2 - KEEP PICLK DISCONNECTED", 1)
        commands = commands.replace("setenv kernel_addr_r", make_straight_preflight() + "setenv kernel_addr_r", 1)
    if mclk_probe or cpld_clock or direct_clock:
        from functools import partial
        from m5_straight_header import make_straight_header, make_straight_preflight
        payload = partial(make_straight_header, mclk_probe=True, cpld_clock=cpld_clock or direct_clock,direct_clock=direct_clock)
        banner = "DIRECT HEADER CLOCK v2 - AMIGA DISCONNECTED" if direct_clock else "CPLD CLOCK DELIVERY v1 - AMIGA DISCONNECTED" if cpld_clock else "MCLK1 SCOPE v3 - KEEP PICLK DISCONNECTED"
        commands = commands.replace("first boot - PiStorm header unused", banner, 1)
        preflight = make_straight_preflight(cpld_clock or direct_clock)
        if direct_clock:
            preflight = preflight.replace("CPLD clock preflight v1 - KEEP WR RD TCK OPEN", "Direct-header clock preflight v2 - ALL GPIO INPUT, NO STROBES")
        commands = commands.replace("setenv kernel_addr_r", preflight + "setenv kernel_addr_r", 1)

    if cpld_status or cpld_data or cpld_write or cpld_checks or amiga_reset or rom_read:
        from functools import partial
        from m5_cpld_status import make_cpld_status
        from m5_straight_header import make_straight_preflight
        payload = partial(make_cpld_status,data_turnaround=cpld_data,status_write=cpld_write,operating_checks=cpld_checks,amiga_reset=amiga_reset,rom_read=rom_read)
        banner = "DIAGROM BUS TEST v1" if rom_read else "AMIGA RESET HOLD v1" if amiga_reset else "CLASSIC 200MHz CHECKS v1" if cpld_checks else "CLASSIC STATUS WRITE v1" if cpld_write else "CLASSIC DATA TURNAROUND v1" if cpld_data else "CLASSIC STATUS READ v1"
        commands = commands.replace("first boot - PiStorm header unused", banner + (" - FIRMWARE RESET CONTROL" if rom_read else " - EXTERNAL RESET HELD" if amiga_reset else " - AMIGA DISCONNECTED"), 1)
        preflight = make_straight_preflight(True).replace("CPLD clock preflight v1", "Classic data preflight v1" if cpld_data else "Classic status preflight v1")
        preflight = preflight.replace("KEEP WR RD TCK OPEN", "AUTO RESET IN PAYLOAD - JTAG INPUT" if rom_read else "EXTERNAL AMIGA RESET HELD - JTAG INPUT" if amiga_reset else "DIRECT HEADER - JTAG INPUT" if cpld_checks else "KEEP TCK OPEN - WR RD SERIES LINKS")
        commands = commands.replace("setenv kernel_addr_r", preflight + "setenv kernel_addr_r", 1)

    if native_bus:
        from m5_straight_header import make_straight_preflight
        preflight = make_straight_preflight(True).replace("CPLD clock preflight v1 - KEEP WR RD TCK OPEN",
                                                        "Native classic preflight - ALL HEADER INPUT, JTAG INPUT")
        commands = NATIVE_BOOT_COMMANDS.replace("setenv kernel_addr_r",preflight+"setenv kernel_addr_r",1)

    files = {
        "EMU68.IMG": kernel,
        "M5.DTB": dtb,
        "BOOT.CMD": commands.encode("ascii"),
        "BOOT.SCR": make_boot_script(commands),
        **({} if native_bus else {"JIT.HNK":payload(True),"INTERP.HNK":payload(False)}),
        "README.TXT": (
            "Emu68 Banana Pi M5 bare-metal first boot. AI-assisted experimental port.\r\n"
            "Initial JIT/interpreter smoke PASS reported on M5; see platform guide for limits.\r\n"
            "Read the platform guide for hardware validation results and limits.\r\n"
            "Debug UART: 3.3 V, 115200 8N1, no flow control.\r\n"
            + ("DIAGROM BUS TEST: existing direct header, installed A2000 CPU slot, original68000 removed.\r\n"
               "Payload asserts RESET/HALT automatically before READY; no jumper. Earlier boot interval is not controlled.\r\n"
               "p=two ROM/reset-vector samples; releases RESET/HALT for bounded cycles, then asserts0 before READY.\r\n"
               "Compare samples with physical ROM binary before m. SAMPLE COMPLETE is not content PASS.\r\n"
               "m=save/test/restore chip RAM word00040000, word patterns and both byte lanes; only after p.\r\n"
               "a=assert r=raw inputs s=cleanup h=help. m uses two real CIA OVL writes; no ROM execution or JTAG.\r\n"
               "On FAIL reset reassertion is attempted; power OFF before retry. Two scratch bytes may be changed.\r\n"
               "Read bananapi_m5_diagrom_read.md; native runtime backend and Amiga boot remain pending.\r\n" if rom_read else
               "AMIGA RESET HOLD: first installed A2000 CPU-slot test; original68000 removed as user confirmed.\r\n"
               "Hold physical Amiga /RESET LOW before power-on and through M5 startup; measure actual /RESET and /HALT.\r\n"
               "Boots clock OFF/all inputs; p writes STATUS0 ONLY then reads status at nominal200MHz.\r\n"
               "No STATUS2/reset release, address requests, patterns or JTAG. r=raw inputs s=cleanup h=help.\r\n"
               "Each p ends clock OFF/all inputs,STATUS0 latched; s does not release reset.\r\n"
               "Pin29 feedback HIGH is not proof of physical /RESET voltage. Follow bananapi_m5_amiga_reset.md.\r\n"
               "Other test images that write0/2/0 stay OUTSIDE Amiga. No Kickstart boot or runtime bus backend.\r\n" if amiga_reset else
               "CLASSIC 200MHz CHECKS: same full direct header; PiStorm OUTSIDE Amiga.\r\n"
               "Boots clock OFF/all inputs; p runs STATUS0/2/0,36 physical data patterns,status read/release.\r\n"
               "Finite checks at nominal200MHz; ends clock OFF/data INPUT and STATUS0 RESET/HALT asserted.\r\n"
               "p=checks r=inputs s=cleanup h=help;1/2/3/4/w/t ignored. No automatic probe.\r\n"
               "Only STATUS selection3 is used; no Amiga address requests or JTAG/programming.\r\n"
               "PASS needs reset feedback HIGH/LOW/HIGH, idle TXN,36 correct patterns,status/release and cleanup.\r\n"
               "These are deliberately slow software strobes with a faster CPLD clock; bus timing unverified.\r\n" if cpld_checks else
               "DIRECT HEADER CLOCK: PiStorm OUTSIDE Amiga; existing direct pin mapping.\r\n"
               "Boots clock OFF; 1=10MHz 2=20MHz 3=25MHz 4=200MHz nominal, continuous until s or another selection.\r\n"
               "s=stop/p7 INPUT r=register audit h=help; w/p/t ignored.\r\n"
               "All data/select/WR/RD/status/JTAG GPIOs INPUT/bias OFF; no output-latch writes.\r\n"
               "Probe PiStorm p7 to GND6 with high-impedance10x scope; start at10MHz, r then s for each rate.\r\n"
               "4 is the classic operating-clock candidate;25MHz scope cannot verify200MHz. Register audit is not waveform validation.\r\n"
               "No bus transactions or CPLD programming;200MHz pad delivery and Amiga timing unverified.\r\n" if direct_clock else
               "CLASSIC STATUS WRITE: same bridge; PiStorm OUTSIDE Amiga; TCK37 OPEN.\r\n"
               "p7 -- 100 Ohm -- PICLK7, p26 -- 1 kOhm -- WR26, p31 -- 1 kOhm -- RD31; input links13/18/22/29 stay.\r\n"
               "Clock OFF, all inputs at boot; w writes STATUS 0/2/0 at nominal 10MHz. p is ignored.\r\n"
               "This controls board RESET/HALT; ends STATUS=0 (asserted). No Amiga address requests.\r\n"
               "PASS needs reset feedback HIGH/LOW/HIGH, idle TXN, status read/release and cleanup.\r\n"
               "Release feedback HIGH gives INCONCLUSIVE, not PASS; off-board reset input may float.\r\n"
               "r=inputs s=GPIO/clock cleanup h=help. No JTAG or firmware programming.\r\n" if cpld_write else
               "CLASSIC DATA TURNAROUND: same bridge as status-read test; PiStorm OUTSIDE Amiga; TCK37 OPEN.\r\n"
               "Existing p7 -- 100 Ohm -- PICLK7, p26 -- 1 kOhm -- WR26, p31 -- 1 kOhm -- RD31.\r\n"
               "Keep input links13/18/22/29 and other current connections. No new links.\r\n"
               "Clock OFF, all inputs at boot; p=36 data patterns then status read at nominal 10MHz.\r\n"
               "WR stays LOW. RD only after all data pins INPUT. No CPLD write or Amiga request.\r\n"
               "Pattern PASS uses GPIO INPUT-pad samples, not CPLD-latched pattern readback.\r\n"
               "After PASS clock OFF and all header GPIOs INPUT/bias OFF. r=inputs s=cleanup h=help.\r\n" if cpld_data else
               "CLASSIC STATUS READ: PiStorm OUTSIDE Amiga; TCK37 remains OPEN.\r\n"
               "Existing p7 -- 100 Ohm -- PICLK7 link; add p26 -- 1 kOhm -- WR26 and p31 -- 1 kOhm -- RD31.\r\n"
               "Keep existing resistor input links13/18/22/29 and data/select connections.\r\n"
               "Clock OFF at boot; p=one finite 10MHz status read; r=inputs; s=cleanup; h=help.\r\n"
               "During p only selectors3/5 and WR26/RD31 become GPIO outputs; WR stays LOW.\r\n"
               "All data GPIOs stay INPUT. PRE/RELEASE expect FFFF with weak pull-ups.\r\n"
               "ACTIVE low13 bits must be zero; upper3 IPL bits vary outside Amiga.\r\n"
               "No bus writes, Amiga bus requests, reset command or CPLD programming.\r\n" if cpld_status else
               "CPLD CLOCK DELIVERY: PiStorm OUTSIDE Amiga; pin7 is the only new signal connection.\r\n"
               "M5 p7 -- 100 Ohm temporary series link -- PiStorm RPi p7/PICLK.\r\n"
               "Keep WR26/RD31/TCK37 open; existing resistor links13/18/22/29 stay.\r\n"
               "Clock OFF at boot; 1/2/3=nominal 1/2/10MHz; s=stop/p7 input; r=audit; h=help.\r\n"
               "Start with 1MHz; measure on PiStorm side of link relative to common GND.\r\n"
               "Data/select/status remain inputs; no TMS test, bus drive, JTAG or programming.\r\n" if cpld_clock else
               "MCLK1 SCOPE: keep physical7 disconnected from PiStorm; Amiga disconnected.\r\n"
               "Keep WR26/RD31/TCK37 open; current resistor input links may remain.\r\n"
               "Clock OFF at boot; 1/2/3 select nominal 1/2/10MHz from FCLK_DIV5.\r\n"
               "s=stop/release, r=raw clock audit. Probe M5 p7 to GND with high-impedance scope.\r\n"
               "No PLL retuning or CPLD programming; only documented clock gates and master-F fields.\r\n" if mclk_probe else
               "PIN7 CLOCK SCOPE: keep physical7 disconnected from PiStorm; Amiga disconnected.\r\n"
               "Keep WR26/RD31/TCK37 open; current resistor input links may remain.\r\n"
               "Boots clock OFF; 1=nominal 1MHz, 2=nominal 2MHz, s=stop and release p7.\r\n"
               "Probe M5 p7 to GND with a scope. Registers verified does not mean waveform PASS.\r\n"
               "No bus drive, reset command or CPLD programming. Power is user-managed.\r\n" if clock_probe else
               "STRAIGHT HEADER profile: requires U-Boot CMD_SETEXPR; first boot with PiStorm disconnected.\r\n"
               "Keep contacts 1,7,13,17,18,22,26,29,31,37 open as shown in the bridge drawing.\r\n"
               "28 GPIOs become inputs before kernel loading; no output latch or clock writes.\r\n"
               "Serial commands: r=snapshot t=TMS on physical 18/X1 h=help.\r\n"
               "Keep the Amiga disconnected. Power is user-managed.\r\n" if straight_header else
               "Input-only signal test: M5 pin 12 -- 1 kOhm -- PiStorm RPi pin 18; common ground.\r\n"
               "Use only this signal link; leave the Amiga disconnected and manage power separately.\r\n"
               "No CPLD clock, bus output or reset is enabled. AO8 bias is disabled at completion.\r\n" if pistorm_probe else
               "Isolated M5 only: pin 16 X0 drives through 1 kOhm to pin 12 AO8 input.\r\n"
               "Remove the previous pin-12-to-ground resistor; disconnect PiStorm and Amiga.\r\n"
               "Power off before wiring. X0 is released on completion or detected failure.\r\n" if gpio_loopback else
               "AO8 input and weak pull-up are configured; disconnect PiStorm.\r\n" if gpio_probe else
               "PiStorm GPIO and CPLD clock are not enabled.\r\n")
            + "At U-Boot: setenv emu68_mode interpreter; run bootcmd\r\n"
            + ("Default: JIT DiagROM/RAM bus tests; hardware results pending. Read bananapi_m5_diagrom_read.md.\r\n" if rom_read else
               "Default: JIT Amiga reset/status; installed hardware result pending. Read bananapi_m5_amiga_reset.md.\r\n" if amiga_reset else
               "Default: JIT CPLD checks; new hardware results pending. Read bananapi_m5_cpld_checks.md.\r\n" if cpld_checks else
               "Default: JIT direct-header clock v2;10/20MHz user-reported working,25MHz uncertain,200MHz pending. Read bananapi_m5_direct_clock.md.\r\n" if direct_clock else
               "Default: JIT status write; hardware result pending. Read bananapi_m5_cpld_write.md.\r\n" if cpld_write else
               "Default: JIT data turnaround; hardware result pending. Read bananapi_m5_cpld_data.md.\r\n" if cpld_data else
               "Default: JIT status read; hardware result pending. Read bananapi_m5_cpld_status.md.\r\n" if cpld_status else
               "Default: JIT CPLD clock delivery; receiver clock measurement pending, no protocol PASS.\r\n" if cpld_clock else
               "Default: JIT MCLK1 scope probe; waveform and source rate require measurement.\r\n" if mclk_probe else
               "Default: JIT clock-scope probe; scope measurements pending.\r\n" if clock_probe else
               "Default: JIT straight-header input monitor; setup READY is not a bus PASS.\r\n" if straight_header else
               "Default: JIT TMS-route probe; reports pull-down and pull-up readings.\r\n" if pistorm_probe else
               "Default: JIT loopback. PASS requires the physical resistor link.\r\n" if gpio_loopback else
               "Default: JIT input probe; reports READY and HIGH/LOW levels.\r\n" if gpio_probe else
               "Default: JIT test. PASS must be observed on physical UART.\r\n")
            + ("Staged CPU checks selected; all stages require hardware validation.\r\n" if cpu_checks else "")
        ).encode("ascii"),
    }
    if native_bus:
        files["README.TXT"] = (
            "Emu68 M5 NATIVE CLASSIC v1. AI-assisted; first native hardware result pending.\r\n"
            "Existing installed A2000/direct40pin setup, original68000 removed; no reset jumper.\r\n"
            "Firmware asserts RESET/HALT; UART1152008N1 console. t=full hardware tests; g=boot fitted ROM after PASS.\r\n"
            "Tests: ROM512K twice/CRC, reset vectors, RAM64K+address lines,8-128bit/odd accesses,abort path,real blitter,IPL1-6,CIA timers,video,reset.\r\n"
            "RAM originals restored on success; failed tests may change RAM. On STOP power OFF before retry.\r\n"
            "Default reference: supplied DiagROM1.2.1 CRC32=850209CD. No ROM file or guest payload included.\r\n"
            "Use real Amiga RGB/composite for colors and ROM screen. M5 HDMI/RTG and M5 SD Amiga driver are pending.\r\n"
            "a=assert r=status h=help. No automatic ROM execution. Boot interval before protocol setup not reset-controlled.\r\n"
            "Interpreter: setenv emu68_mode interpreter then run bootcmd. Native tests are mode-independent; g selects that CPU mode.\r\n"
            "Read bananapi_m5_native_bus.md. Existing CPLD firmware retained; no JTAG/programming or EL2 changes.\r\n"
        ).encode("ascii")
    if native_bus and native_readme is not None:
        files["README.TXT"] = native_readme
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    files["SHA256.TXT"] = "".join(f"{digest}  {name}\r\n" for name, digest in hashes.items()).encode("ascii")

    image = bytearray(IMAGE_SIZE)
    # Amlogic's documented placement preserves the MBR partition table.
    image[:440] = bootloader[:440]
    image[512:len(bootloader)] = bootloader[512:]
    sectors = (IMAGE_SIZE - PARTITION_START) // SECTOR
    partition_lba = PARTITION_START // SECTOR
    struct.pack_into("<B3sB3sII", image, 446, 0x80, b"\xfe\xff\xff", 0x0e,
                     b"\xfe\xff\xff", partition_lba, sectors)
    image[510:512] = b"\x55\xaa"

    root_entries = 512
    root_sectors = root_entries * 32 // SECTOR
    cluster_sectors = 4
    fat_sectors = 1
    while True:
        clusters = (sectors - 1 - 2 * fat_sectors - root_sectors) // cluster_sectors
        required = ((clusters + 2) * 2 + SECTOR - 1) // SECTOR
        if required == fat_sectors:
            break
        fat_sectors = required
    if not 4085 <= clusters < 65525:
        raise ValueError("Invalid FAT16 cluster count")

    boot = PARTITION_START
    image[boot:boot + 11] = b"\xeb\x3c\x90EMU68M5 "
    struct.pack_into("<HBHBHHBHHHII", image, boot + 11, SECTOR, cluster_sectors,
                     1, 2, root_entries, 0, 0xf8, fat_sectors, 63, 255, partition_lba, sectors)
    struct.pack_into("<BBBI11s8s", image, boot + 36, 0x80, 0, 0x29, 0x454d3638,
                     b"EMU68_M5   ", b"FAT16   ")
    image[boot + 510:boot + 512] = b"\x55\xaa"

    fat = bytearray(fat_sectors * SECTOR)
    struct.pack_into("<HH", fat, 0, 0xfff8, 0xffff)
    root = boot + (1 + 2 * fat_sectors) * SECTOR
    image[root:root + 11] = b"EMU68_M5   "
    image[root + 11] = 0x08  # Volume label, matching the boot sector.
    struct.pack_into("<H", image, root + 24, 0x21)
    data_start = root + root_sectors * SECTOR
    cluster_bytes = cluster_sectors * SECTOR
    next_cluster = 2
    for index, (name, data) in enumerate(files.items(), start=1):
        count = (len(data) + cluster_bytes - 1) // cluster_bytes
        if next_cluster + count > clusters + 2:
            raise ValueError("Files exceed image capacity")
        first = next_cluster if count else 0
        for cluster in range(next_cluster, next_cluster + count):
            following = 0xffff if cluster + 1 == next_cluster + count else cluster + 1
            struct.pack_into("<H", fat, cluster * 2, following)
        offset = data_start + (next_cluster - 2) * cluster_bytes
        image[offset:offset + len(data)] = data
        entry = root + index * 32
        image[entry:entry + 11] = short_name(name)
        image[entry + 11] = 0x20
        # Fixed DOS date 1980-01-01, for reproducible output.
        struct.pack_into("<HHHI", image, entry + 22, 0, 0x21, first, len(data))
        next_cluster += count
    first_fat = boot + SECTOR
    image[first_fat:first_fat + len(fat)] = fat
    image[first_fat + len(fat):first_fat + 2 * len(fat)] = fat
    return image, files


def write_image(output, image, hdf=None):
    """Write a new image; optionally append an unchanged RDB image at128MiB.

    This is image construction only. AmigaOS accesses the raw partition
    through the pure68k hardware driver, not an ARM file-backed device.
    """
    image = bytearray(image)
    initial = None
    if hdf is not None:
        from m5_sd_prepare import read_rdb
        read_rdb(hdf)  # Reject corrupt geometry/chains before creating output.
        initial = hdf.stat()
        if len(image) != IMAGE_SIZE:
            raise ValueError('HDF container requires the128MiB M5 prefix')
        struct.pack_into('<B3sB3sII', image, 462, 0, bytes(3), 0x76,
                         bytes(3), IMAGE_SIZE // SECTOR, initial.st_size // SECTOR)
    digest = hashlib.sha256(image)
    with output.open('xb') as target:
        target.write(image)
        if hdf is not None:
            copied = 0
            with hdf.open('rb') as source:
                while chunk := source.read(16 << 20):
                    target.write(chunk)
                    digest.update(chunk)
                    copied += len(chunk)
            final = hdf.stat()
            if copied != initial.st_size or final.st_size != initial.st_size or final.st_mtime_ns != initial.st_mtime_ns:
                raise ValueError('Source HDF changed while copying; output is incomplete')
    return digest.hexdigest()


def write_fat_update(output, files):
    """New ZIP of boot files for an already partitioned M5 SD card."""
    import zipfile
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    with output.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--dtb", required=True, type=Path)
    parser.add_argument("--bootloader", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--hdf", type=Path, help="Append a private RDB/HDF raw partition; requires a matching M5_SD_BOOT kernel")
    parser.add_argument("--diagnostics", action="store_true", help="Describe an explicitly compiled M5_DIAGNOSTICS=ON kernel")
    parser.add_argument("--fat-update", action="store_true", help="Write a ZIP of boot files for an existing SD card; preserve its HDF partition")
    tests = parser.add_mutually_exclusive_group()
    tests.add_argument("--cpu-checks", action="store_true", help="Use the staged 68040 validation payloads")
    tests.add_argument("--gpio-probe", action="store_true", help="AO8 input/weak-pull-up probe; disconnect PiStorm")
    tests.add_argument("--gpio-loopback", action="store_true", help="X0 output to AO8 through 1 kOhm; isolated M5 only")
    tests.add_argument("--pistorm-probe", action="store_true", help="AO8 input-only GPIO24/TMS route probe; no bus clock")
    tests.add_argument("--straight-header", action="store_true", help="2x20 straight-header input monitor; U-Boot setexpr required")
    tests.add_argument("--clock-probe", action="store_true", help="Pin7 PWM_C scope test, clock OFF at boot; keep PICLK disconnected")
    tests.add_argument("--mclk-probe", action="store_true", help="Pin7 SM1 MCLK1 scope test, clock OFF at boot; keep PICLK disconnected")
    tests.add_argument("--cpld-clock", action="store_true", help="Clock-only delivery to PiStorm p7; Amiga disconnected, WR/RD/TCK open")
    tests.add_argument("--cpld-status", action="store_true", help="Read-only classic status/drive-release test; Amiga disconnected, TCK open")
    tests.add_argument("--cpld-data", action="store_true", help="36 data output patterns then CPLD status read; WR low, Amiga disconnected")
    tests.add_argument("--cpld-write", action="store_true", help="STATUS writes 0/2/0 with reset feedback; PiStorm outside Amiga")
    tests.add_argument("--direct-clock", action="store_true", help="Continuous10/20/25/200MHz on existing direct-header mapping; Amiga disconnected")
    tests.add_argument("--cpld-checks", action="store_true", help="Standalone status/data/reset-feedback checks at nominal200MHz; Amiga disconnected")
    tests.add_argument("--amiga-reset", action="store_true", help="First installed Amiga reset/status test; external RESET held, STATUS0 only, no address requests")
    tests.add_argument("--rom-read", action="store_true", help="Installed DiagROM and optional RAM tests; automatic assertion, bounded reset release")
    tests.add_argument("--native-bus", action="store_true", help="Native classic automatic ROM boot; no initrd")
    args = parser.parse_args()
    if (args.hdf or args.diagnostics) and not args.native_bus:
        parser.error('--hdf/--diagnostics require --native-bus')
    if args.fat_update and (args.hdf or not args.native_bus):
        parser.error('--fat-update requires --native-bus and an existing HDF partition, without --hdf')
    readme = None
    if args.native_bus:
        readme = (
            'Emu68 Banana Pi M5 / classic PiStorm evaluation image.\r\n'
            'Use native Amiga video; M5 HDMI/RTG is not implemented.\r\n'
            'UART1152008N1. JTAG remains input; existing CPLD firmware retained.\r\n'
            + ('DIAGNOSTICS: t=full tests; after PASS k=embedded SD boot or g/G=fitted ROM.\r\n'
               if args.diagnostics else
               'AUTOMATIC BOOT: embedded Kickstart/SD when compiled in, otherwise fitted ROM.\r\n')
            + ('PRIVATE: includes your HDF; do not redistribute OS/ROM content.\r\n' if args.hdf else '')
            + 'Read docs/platforms/bananapi_m5_release.md for evaluation and recovery.\r\n'
        ).encode('ascii')
    image, files = make_image(args.kernel.read_bytes(), args.dtb.read_bytes(), args.bootloader.read_bytes(),
                          args.cpu_checks, args.gpio_probe, args.gpio_loopback, args.pistorm_probe, args.straight_header, args.clock_probe, args.mclk_probe, args.cpld_clock, args.cpld_status, args.cpld_data, args.cpld_write, args.direct_clock, args.cpld_checks, args.amiga_reset, args.rom_read, args.native_bus, readme)
    digest = write_fat_update(args.output, files) if args.fat_update else write_image(args.output, image, args.hdf)
    print(digest, args.output)


if __name__ == "__main__":
    main()
