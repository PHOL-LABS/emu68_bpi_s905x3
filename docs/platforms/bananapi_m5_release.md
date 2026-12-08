# Banana Pi BPI-M5 evaluation release

This port runs Emu68 at EL1 on an S905X3 BPI-M5 with the existing classic
PiStorm protocol. The installed setup tested by the user is a custom
PiStorm2K/EPM240 in an Amiga2000, original68000 removed, with direct40-pin
connection and unchanged CPLD firmware. The user reports Workbench,
SysInfo and some demos working with the SD-v2 build. No scores, demo list
or endurance result was provided. See the [v2 record](releases/m5-sd-boot-v2/validation.md).

The automatic boot selection and diagnostic build switch described here
are newer than that hardware result. Their build and host checks do not
replace a fresh hardware run.

## Boot configurations

| CMake option | Default | Behavior |
| --- | --- | --- |
| `M5_DIAGNOSTICS` | `OFF` | Automatic boot; no interactive hardware tests or test scratch buffers linked. `ON` includes the UART console. |
| `M5_SD_BOOT` | `OFF` | Use the fitted Amiga ROM. `ON` boots the embedded Kickstart with the pure68k SD driver and64MiB real Fast RAM. |
| `M5_SD_DATA_DIR` | unset | Required with SD boot; directory produced by `build_sd_boot.py`. |
| `M5_BUS_CHECKS` | `OFF` | Optional native per-transaction diagnostics and bounded timeout. |
| `M5_BUS_STATS` | `OFF` | Optional native GPIO/cycle instrumentation. |
| `M5_BUS_STROBE_WRITES` | `1` | Native WR-high stores; `3` is the alternative evaluation profile. |

Like the original PiStorm startup, the normal build enters the existing
CPU runtime without waiting for a test menu. The M5 SD configuration
selects its embedded ROM; otherwise reset vectors come from the fitted
ROM. There is no ARM disk service. The HDF becomes a raw SD partition
accessed by ordinary68040 code through the real SD controller.

GPIO setup/audit, RESET/HALT sequencing, failure-stop handling and the
measured cold-start blitter initialization remain enabled. They are
hardware initialization, not the destructive RAM/blitter test suite.
The blitter initialization reads one word with destination DMA disabled.
It occurs before guest execution and before test scratch RAM is saved.

The M5 does not use the Raspberry Pi `config.txt` firmware loader. Its
current classic target does not accept a generic initrd ROM. Use the
embedded SD ROM option or the fitted ROM. The standalone M5 smoke target
(`VARIANT=none`) retains its separate payload boot procedure.

## Build from a source checkout

Use the existing project toolchain: GCC15 AArch64 and PowerPC cross
compilers, corresponding GNU binutils, CMake, Ninja (or Make), gzip, dtc,
and Python 3.11 or newer. SD ROM preparation also uses the existing
`m68k-linux-gnu-{as,ld,objcopy,objdump}` tools; no68k C compiler is needed.
Prepare the big-endian header as in the root README. Linux or WSL paths
are used below. These commands do not depend on the development machine's
source archives under `build-m5/`.

```sh
git submodule update --init external/libdeflate external/capstone
cmake -S . -B build-m5/eval-rom -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=toolchains/aarch64-linux-gnu.cmake \
  -DTARGET=bananapi-m5 -DVARIANT=pistorm-classic
cmake --build build-m5/eval-rom
```

This ROM-only build boots the fitted Kickstart/DiagROM automatically.
It does not include the SD device or inject the SD build's Fast RAM.

For SD/Workbench boot, supply your own sector-aligned RDB/HDF below4GiB
and a supported512KiB Kickstart. The preparation tool normalizes
word-swapped EPROM ROMs and validates their Amiga checksum:

```sh
python3 build-scripts/build_sd_boot.py --prepare-only \
  --hdf /path/to/4gb.hdf --kick /path/to/kickstart.bin
cmake -S . -B build-m5/eval-sd -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=toolchains/aarch64-linux-gnu.cmake \
  -DTARGET=bananapi-m5 -DVARIANT=pistorm-classic \
  -DM5_SD_BOOT=ON -DM5_SD_DATA_DIR="$PWD/build-m5/sd-release"
cmake --build build-m5/eval-sd
```

The current SD driver is an evaluation implementation: SDHC/SDXC,
one-bit24MHz default-speed transfers through controller SRAM, and a
build-time mount/filesystem table extracted from the HDF. All mounted
partitions must share a supported RDB filesystem hunk. The exercised
image uses PDS3/PFS3 with DH0/DH1. Rebuild after changing partition layout;
this is not a general runtime partition-discovery/HDToolBox driver.
See [SD architecture and input checks](bananapi_m5_sd_boot.md).

## Prepare or update an SD card

Obtain a signed **BPI-M5** `u-boot.bin.sd.bin`, including its firmware
licenses and source provenance. The existing pinned U-Boot/FIP recipe is
in the [first-boot guide](bananapi_m5.md#bootloader-and-sd-image);
[upstream M5 instructions](https://docs.u-boot.org/en/latest/board/amlogic/bananapi-m5.html)
explain the signing requirement. Use a loader supporting the provided
script's `setexpr`/FDT commands. A Raspberry Pi bootloader is unsuitable.

For the ROM-only kernel, create a128MiB raw image:

```sh
python3 build-scripts/make_m5_image.py --native-bus \
  --kernel build-m5/eval-rom/Emu68.img \
  --dtb build-m5/eval-rom/emu68-bananapi-m5.dtb \
  --bootloader /path/to/u-boot.bin.sd.bin --output /path/to/m5-rom.img
```

For the SD kernel, add the **same HDF used to prepare the driver**:

```sh
python3 build-scripts/make_m5_image.py --native-bus \
  --kernel build-m5/eval-sd/Emu68.img \
  --dtb build-m5/eval-sd/emu68-bananapi-m5.dtb \
  --bootloader /path/to/u-boot.bin.sd.bin \
  --hdf /path/to/4gb.hdf --output /path/to/m5-workbench.img
```

The signed loader stays before16MiB; FAT starts at16MiB; the exact HDF
is appended at128MiB as MBR partition2/type0x76. The ordinary hdf2emu68
FAT-at1MiB layout would overlap this M5 bootloader. Input files are read
only and existing output files are refused. The command prints SHA256.

Flash the resulting `.img` with Win32DiskImager to a card large enough
for it (8GB or larger for the exercised HDF), verify the selected card,
then safely eject. Existing eMMC boot firmware may take priority; retain
the previously validated M5 SD-boot arrangement.

For an already prepared SD-v2 card, preserve the HDF and replace its FAT
boot files instead of reflashing. Use the new matching `Emu68.img` and
`emu68-bananapi-m5.dtb` as `EMU68.IMG` and `M5.DTB`. To create a complete
FAT-file update ZIP, repeat the packaging command with `--fat-update`,
omit `--hdf`, and use a `.zip` output. Extract to the card's FAT root.
This ZIP includes the embedded private ROM when using the SD kernel.

ROM/HDF inputs, generated filesystems, private SD kernels and images
contain user-owned software and must not be included in a public release
without redistribution rights. A ROM-only kernel/image contains no
Kickstart or HDF. Preserve bootloader firmware licenses when distributing
the bootloader. No binaries are added to source control by these recipes.

## Evaluate and recover

Use the validated classic PiStorm wiring/power setup for your board.
This hardware result does not certify every custom PCB or a different
PiStorm family. PiStorm32/PiStorm32-lite are outside this backend.

Normal builds need no UART input: apply power, observe the automatic
boot message (if serial is connected), and use the native Amiga RGB/
composite display. M5 HDMI/RTG, USB and network drivers are not present.
The physical Amiga supplies its actual Chip RAM and chipset. UART is
AO1152008N1,3.3V logic, with no flow control.

For diagnostics, configure a separate build directory with
`-DM5_DIAGNOSTICS=ON`; add `M5_SD_BOOT` and `M5_SD_DATA_DIR` for SD testing.
Package it with `--diagnostics`. This compile-time choice retains:

- `t`: ROM/RAM/address/width/MMU-access, blitter DMA, IPL/CIA and video tests.
- `b`: repeated blitter tests; `p`: physical-bus benchmarks.
- `k`: boot embedded Kickstart/SD after full PASS (SD builds).
- `g/G`: boot fitted/cached fitted ROM after full PASS.
- `a/r/h`: assert reset, status and help.

The console holds RESET/HALT before commands; initialization before
protocol setup still depends on the boot firmware/hardware. Failed tests
can leave scratch RAM changed. Capture the failure and power off before
retrying. Keep the known-working v2 card/kernel available for recovery.

To use the existing interpreter, interrupt U-Boot and enter:

```text
setenv emu68_mode interpreter
run bootcmd
```

The default is JIT. `emu68_rom_crc` can supply a reference ROM CRC for
diagnostic `t`; the release DT no longer assumes the developer's DiagROM.
Record build ID, boot mode, ROM/HDF versions, cold/warm starts, SysInfo
scores and exact demo names/settings. A successful menu or SysInfo launch
does not establish all instruction/device compatibility or performance.

## CPU clock and overclocking

**This release has no verified CPU overclock control.** CPU frequency is
inherited from boot firmware; Emu68 does not set CPU voltage/frequency or
provide Linux-style DVFS/thermal management. The24MHz timer message is
the architectural timer rate. The nominal200MHz pin7 clock is the CPLD
clock, not the CPU clock. Increasing either is not a CPU overclock recipe.

The [BPI-M5 specification](https://docs.banana-pi.org/en/BPI-M5/BananaPi_BPI-M5)
advertises approximately2GHz; this is not a measurement of our boot's
CPU rate. The [Linux SM1 operating-point table](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/amlogic/meson-sm1.dtsi)
pairs frequencies with voltages and tops out at1.908GHz in that generic
table. It is not a validated overclock table for this image.

The evaluated U-Boot configuration has `CONFIG_CMD_CLK` disabled. Its
[G12A/SM1 clock driver](https://github.com/u-boot/u-boot/blob/v2025.01/drivers/clk/meson/g12a.c)
rejects rate changes to SYS_PLL and FIXED_PLL. Enabling a generic clock
command alone therefore does not supply a working CPU clock setter.
Raspberry Pi `arm_freq`/`over_voltage` settings and Linux `cpufreq` files
are not interpreted by this M5 bare-metal boot path.

If experimenting with CPU clocks, the required route is M5-specific boot
firmware with documented CPU clock **and regulator** controls before the
Emu68 handoff. Preserve the existing firmware reservations and PSCI/core
handoff. There is no verified command/value sequence to supply for the
current loader; do not treat a generic PLL register write as one.

With such firmware available, keep a working stock SD image, provide
cooling and temperature monitoring, change one documented operating point
at a time, and measure the actual CPU rate. Keep FIXED_PLL/FCLK_DIV5 and
the CPLD clock unchanged. At each step run the diagnostic `t`/`b` suites,
then repeated cold/warm Workbench boots, SysInfo, demos and checked SD
read/write workloads. Revert on errors. Report temperature, supply,
firmware, measured frequency and scores. No stable overclock or clock
margin has been established by the current hardware results.
