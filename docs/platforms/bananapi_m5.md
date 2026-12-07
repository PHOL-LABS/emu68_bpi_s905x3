# Banana Pi M5: bare-metal first boot

For the newer installed-machine backend, expanded hardware tests and gated
fitted-ROM execution, see [native classic PiStorm validation](bananapi_m5_native_bus.md).
The corrected v2 image has a full fresh-boot hardware-suite PASS, with one
earlier intermittent blitter failure retained for investigation; optional
v3 adds diagnostics. Fitted-ROM execution remains the next experiment.
The sections below retain
the earlier isolated first-boot procedure and its recorded observations.

This is an experimental headless target for the Banana Pi BPI-M5, with
PiStorm2K/classic PiStorm (EPM240) as the intended Amiga bus hardware.
The default smoke image leaves header GPIO untouched. Separate, explicitly
selected GPIO images below configure only their documented test pins.
The first-boot target keeps the PiStorm bus disabled. It exercises the
existing 68k implementation against the M5's real debug UART. It is not
yet an Amiga accelerator image. On 2026-11-29 the user supplied M5 UART
captures showing PASS for both initial smoke payloads. Isolated AO8 input
measurements are recorded below; PiStorm electrical compatibility and bus
timing measurements have not been performed.

## Architecture and boundaries

- Select `TARGET=bananapi-m5`, `VARIANT=none`. Raspberry Pi, Pinebook Pro
  and QEMU source selection stays unchanged. A separate experimental
  `VARIANT=pistorm-classic` now selects the native M5 backend; use its
  dedicated guide and image, not the isolated procedure below.
- The existing interpreter, JIT, instruction set and FPU implementation
  are compiled without changes. Compilation does not establish instruction
  correctness or hardware support. The smoke tests cover a small integer
  subset, not the FPU, all 68040 instructions, or PowerPC execution.
- The SoC boot ROM and vendor DDR/BL30/BL31 firmware start upstream U-Boot;
  U-Boot loads Emu68 as an AArch64 `Image`. No Linux kernel is loaded.
- Emu68 runs at EL1 and reuses its existing EL2-to-EL1 handoff if entered
  at EL2. Secondary CPUs start via the firmware's PSCI `CPU_ON` SMC service,
  with their existing Emu68 roles. There is no new EL2 service or HVC call.
- The AO UART is at physical `0xff803000`; GIC-400 distributor and CPU
  interfaces are at `0xffc01000` and `0xffc02000`. U-Boot initializes UART
  clocks, pinmux and baud rate. Emu68 uses little-endian peripheral access.
- The supplied handoff DT is deliberately minimal. Only RAM from
  `0x10000000` through `0x7fffffff` is offered to the allocator; MMU tables,
  JIT storage and the kernel are reserved from its top by the existing
  allocation code. This leaves low firmware reservations and high RAM/
  peripherals unused. The port clamps U-Boot's memory fixup back to this
  range and stops if a DT reservation overlaps it. Expanding RAM requires
  a reservation-aware design and testing.
- SD access after boot, HDMI, RTG, networking, USB, VideoCore services and
  AmigaOS boot drivers for the M5 are not implemented. Future hardware
  drivers must be ordinary 68k code. No ARM-side virtual disk is added.

## Build Emu68

Use the repository's existing GCC 15 AArch64 and PowerPC cross-toolchains,
CMake, gzip, dtc and build tools. No toolchain files are changed by this
port. The PowerPC compiler is required by the existing ROM build even
when the first-boot payload is 68k-only. Follow the root README's Ubuntu
big-endian header preparation before compiling.

```sh
git submodule update --init external/libdeflate external/capstone
cmake -S . -B build-m5/emu68 -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=toolchains/aarch64-linux-gnu.cmake \
  -DTARGET=bananapi-m5 -DVARIANT=none
cmake --build build-m5/emu68
```

Outputs include `Emu68.elf`, uncompressed `Emu68.img`, `Emu68.img.gz`,
and `emu68-bananapi-m5.dtb`. Use this DTB for the first boot, rather than
a vendor Linux DTB with different cell widths and memory reservations.

## Bootloader and SD image

The packaging script accepts an already signed **M5**
`u-boot.bin.sd.bin`, not an unsigned `u-boot.bin` or another board's FIP.
Follow [upstream U-Boot's M5 build and signing instructions](https://docs.u-boot.org/en/latest/board/amlogic/bananapi-m5.html).
The first-boot development build uses U-Boot `v2025.01`, commit
`6d41f0a39d6423c8e57e92ebbe9f8c0333a63f72`, and
[amlogic-boot-fip](https://github.com/LibreELEC/amlogic-boot-fip) commit
`c592f26d9927719ec68096538dc19b1cf4d031c2`.

Example using those downloaded sources and the existing AArch64 compiler:

```sh
make -C build-m5/deps/u-boot O="$PWD/build-m5/uboot" \
  CROSS_COMPILE=aarch64-linux-gnu- bananapi-m5_defconfig
build-m5/deps/u-boot/scripts/config --file build-m5/uboot/.config \
  -d VIDEO -d FIT_SIGNATURE -d TOOLS_MKEFICAPSULE
make -C build-m5/deps/u-boot O="$PWD/build-m5/uboot" \
  CROSS_COMPILE=aarch64-linux-gnu- olddefconfig
make -C build-m5/deps/u-boot O="$PWD/build-m5/uboot" \
  CROSS_COMPILE=aarch64-linux-gnu- -j6
mkdir -p build-m5/fip build-m5/fip-tmp
cd build-m5/deps/amlogic-boot-fip
sh ./build-fip.sh bananapi-m5 ../../uboot/u-boot.bin ../../fip ../../fip-tmp
cd ../../..
```

These are external bootloader sources, not new Emu68 build dependencies.
U-Boot has its own host prerequisites and the FIP contains vendor binaries.
Keep their licenses and source provenance with any distributed image.
Disabling VIDEO keeps the first-boot bootloader headless. No persistent
U-Boot environment or eMMC contents need to be changed.

Package a new image file with Python 3 and its standard library:

```sh
python3 build-scripts/make_m5_image.py \
  --kernel build-m5/emu68/Emu68.img \
  --dtb build-m5/emu68/emu68-bananapi-m5.dtb \
  --bootloader build-m5/fip/u-boot.bin.sd.bin \
  --output build-m5/emu68-bananapi-m5-firstboot.img
```

The script creates a 128 MiB image, with a FAT16 partition at 16 MiB,
the signed firmware before that partition, a U-Boot script, and two small
68k HUNK payloads. It refuses to overwrite an existing output file.
It does not write a physical device. Flash the completed image to a
spare microSD with your normal image writer. Do not flash it to eMMC.

The M5's eMMC may have boot priority. An existing eMMC bootloader may
therefore run instead of the SD bootloader. Capture its UART output and
identify that bootloader before attempting to diagnose Emu68 startup;
do not erase eMMC as a first-boot troubleshooting step.

## UART and first execution

Use the dedicated **three-pin debug UART**, not the 40-pin header's UART.
The vendor documents debug pin 1 as GND, pin 2 as board RX and pin 3 as
board TX; its web page inconsistently names the connectors CON1/CON2.
Verify the silk screen and orientation on your board. Connect board TX
to the adapter RX, board RX to adapter TX, and common ground. Use a
3.3 V TTL adapter at **115200 baud, 8N1**, with flow control off. Power
the board normally; no power wire is needed from the UART adapter.

Expected milestones (the initial image reached the smoke PASS on hardware;
secondary-core identity remains unresolved):

1. Vendor firmware and upstream U-Boot banners.
2. `Emu68 Banana Pi M5 first boot - PiStorm header unused` from `BOOT.SCR`.
3. `[M5] Entered shared Emu68 boot path` and the normal Emu68 boot log.
4. GIC discovery and startup of CPUs 1, 2 and 3 through PSCI.
5. Loading the HUNK payload, then `M5 68k smoke PASS (JIT)` on real UART.

The payload checks an integer loop, conditional branches, multiplication,
division, MOVEM save/restore, a subroutine call and stack return. It uses
standard `MOVEC CACR` to select execution mode. UART writes go directly
to real hardware registers; there is no magic debug address or native API.
After PASS or FAIL it loops indefinitely, so a persistent PASS line is
the intended end state, not an AmigaOS boot.

For the interpreter test, interrupt U-Boot autoboot and enter:

```text
setenv emu68_mode interpreter
run bootcmd
```

No `saveenv` is necessary. The expected payload line becomes
`M5 68k smoke PASS (interpreter)`. Keep the complete UART capture,
including bootloader and memory-map lines, for diagnosis.

## Hardware observations and secondary CPU diagnostics

The user's 2026-11-29 serial captures for build ID
`059047a235607cdd4f75ec989bafd9b418c96b87` end with:

```text
M5 68k smoke PASS (JIT)
M5 68k smoke PASS (interpreter)
```

These were separate boots of the initial image, with the interpreter
selected at U-Boot. The captures also show GIC discovery, kernel
relocation, and a completion handshake after each PSCI CPU_ON request.
However, each secondary reports `Started CPU0`. This does not establish
correct secondary-core identity or role selection. No FPU, PowerPC,
interrupt-delivery, broader instruction-conformance or Amiga bus test
result follows from the two smoke passes. Board revision was not supplied.

The subsequent CPU diagnostic build records `MPIDR_EL1` and `CurrentEL`
at the secondary entry, preserves them through the existing boot path,
and prints the entry affinity alongside the EL1 affinity:

```text
[M5] CPU1 entry EL<n> MPIDR=<raw value>; EL1 MPIDR=<raw value>
```

It stops if either affinity differs from the requested CPU. This is
intentional: it must not silently assign roles using a substituted CPU
number while exception dispatch still reads the original MPIDR. No new
EL2 register setup or exception-vector changes are introduced. If the
secondary halts, the boot CPU may subsequently print its five-second
startup timeout. Capture both messages. Leave PiStorm disconnected.

The user subsequently tested diagnostic build ID
`ca8be4622a3e66aa44dd0e7ca75b9bfff2422beb` on 2026-11-29 and supplied:

```text
[BOOT] Waking up CPU1 through PSCI
[M5] CPU1 entry EL2 MPIDR=0000000081000100; EL1 MPIDR=0000000081000100
[M5] Boot stopped: secondary CPU affinity mismatch; capture the entry and EL1 MPIDR values
```

The stop is the intended diagnostic behavior. CPU1 has affinity value
`0x100`: byte 1 is 1 and byte 0 is 0. The entry and EL1 readings match,
so this capture does not show an identity change across the EL transition.
The shared `cpu_id &= 3` instead decodes this CPU as 0. A correction must
cover both startup and the CPU checks in `src/aarch64/vectors.c`; changing
only the startup message would leave exception dispatch inconsistent.
At that stage CPU2 and CPU3 raw affinities had not yet been captured.

The maintainer subsequently authorized M5-specific CPU decoding in the
existing exception checks, recorded in AGENTS.md. The `cpu-affinity`
build decodes Aff1 in the startup role selection and both C exception
handlers. The boot CPU guard and existing assembly IRQ/FIQ CPU checks
test the same Aff1 byte. Each assembly check still occupies one
instruction, preserving vector layout. The PSCI firmware selectors and
core assignments are unchanged; no new EL2 setup is added. The startup
validation now compares the full raw affinity against `cpu_id << 8` and
still stops on any unexpected Aff0/Aff2/Aff3 or a wrong Aff1.

The user's subsequent 2026-11-29 UART captures for corrected build ID
`6260e2c6d5e4bfecca9492630b5fc5cb70f85c95` shows:

| CPU requested | Entry EL | Entry MPIDR | EL1 MPIDR | Startup message |
|---|---|---|---|---|
| 1 | EL2 | `0x81000100` | `0x81000100` | `Started CPU1` |
| 2 | EL2 | `0x81000200` | `0x81000200` | `Started CPU2` |
| 3 | EL2 | `0x81000300` | `0x81000300` | `Started CPU3` |

The first boot proceeds to `M5 68k smoke PASS (JIT)`. A separate boot,
with `setenv emu68_mode interpreter` followed by `run bootcmd`, repeats
the three matching secondary identities and ends with
`M5 68k smoke PASS (interpreter)`. This confirms the three secondary
startup handshakes, their Aff1 decoding, and both small smoke payloads
on this M5 with the corrected build. The standalone first-boot milestone
is complete for these tests; it does not establish full CPU conformance.
IRQ/FIQ delivery, sustained multicore/cache coherency, FPU, PowerPC and
PiStorm/Amiga bus operation remain unverified by these captures.

A host regression includes the original captured CPU1 value and topology
cases that were synthetic when written. The later CPU2/3 capture matches
those inputs. The regression exercises the actual C decoding helper;
it does not establish hardware interrupt routing:

```sh
cc -std=c11 -Wall -Wextra -Werror -Iinclude tests/test_m5_cpu_identity.c -o /tmp/m5-cpu-identity
/tmp/m5-cpu-identity
```

## Staged 68040 checks

The staged standalone image uses the same corrected kernel and DTB that
passed both smoke tests. Only the guest payloads and boot-script banner
change. The kernel build ID therefore remains
`6260e2c6d5e4bfecca9492630b5fc5cb70f85c95`; identify this image by the
`Emu68 Banana Pi M5 CPU checks - PiStorm header unused` boot-script banner
and `M5 CPU checks BEGIN (JIT)` (or `interpreter`) from the guest.
No PiStorm GPIO is configured or driven by these payloads.

The `build-scripts/m5_cpu_checks.py` generator uses explicit standard
68040 instruction words, PC-relative branches/data references and a
single relocatable HUNK. It needs no additional assembler dependency.
The new instruction encodings are independently checked with the
already available GNU m68k assembler/disassembler during host release
validation. Instruction semantics follow the
[Motorola family programmer's reference](https://www.nxp.com/docs/en/reference-manual/M68000PM.pdf).

The payload reports BEGIN and PASS for each stage:

| Stage | Bounded checks |
|---|---|
| `flags` | Add carry/zero/extend, signed overflow, subtract borrow, and byte/word writes preserving upper register bits |
| `integer` | Signed word multiply/divide including negative remainder, DBRA, MOVEM and BSR/RTS |
| `memory` | Odd-address long/word accesses, big-endian byte layout and overlapping byte writes |
| `exceptions` | Private guest vector table via standard VBR, TRAP #0, format-0 vector offset, handler count and RTE |
| `FPU` | Integer-to-FP conversion, exact add/multiply/subtract/divide and integer result conversion |
| `code-cache` | Execute a small routine, change its opcode, CPUSHA DC / CINVA IC, and execute the changed code |

The vector table points unanticipated guest exceptions to a UART FAIL
handler. The successful path restores VBR. All PASS/FAIL paths end in
an infinite loop. Extra interpreter exception diagnostics during the
deliberate TRAP are possible; judge the guest's explicit stage markers.
The code-cache test checks code publication on the executing core; it
does not establish multicore cache coherency. The FPU test does not
cover special values, rounding modes, extended precision or exceptions.
No ARM exception handlers, JIT logic or core assignments are changed.

Build a separate image without overwriting the verified baseline:

```sh
python3 build-scripts/make_m5_image.py \
  --kernel build-m5/cpu-affinity/Emu68.img \
  --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb \
  --bootloader build-m5/fip/u-boot.bin.sd.bin \
  --cpu-checks --output build-m5/emu68-bananapi-m5-cpu-checks.img
```

Flash the `cpu-checks.img` with Win32 Disk Imager, leaving PiStorm
disconnected. First boot defaults to JIT. Then select interpreter with
the same U-Boot commands used for the smoke test. Expected final lines
are `M5 CPU checks PASS (JIT)` and `M5 CPU checks PASS (interpreter)` on
separate boots. Capture the whole log if a stage fails or its BEGIN is
the last guest message.

On 2026-11-30 the user supplied a UART capture for this kernel build ID
that reports PASS for all six stages and ends with
`M5 CPU checks PASS (JIT)`. A separate interpreter capture on the same
date also reports all six stage passes and ends with
`M5 CPU checks PASS (interpreter)`. The interpreter's
`raiseException(80, ...)` dump occurs during the deliberately executed
TRAP #0; the subsequent exceptions PASS confirms that execution returned
through RTE and continued. The three secondary startup identities in
both captures match the earlier corrected-build results. These are
hardware results for the bounded JIT and interpreter checks above.
IRQ/FIQ delivery, multicore coherency and PiStorm bus operation remain
untested by these results.

## PiStorm2K/EPM240 adapter plan

For the current connection stage, use the [signal adapter procedure](bananapi_m5_signal_connection.md)
and [CSV assembly map](bananapi_m5_pistorm2k_signals.csv). Power is managed
by the user. The first connected test samples only the GPIO24/TMS route;
other bus signals and the CPLD clock are not enabled.

The user subsequently supplied the custom v2.1 PCB and original Rev B
reference PDF. See the [v2.1 design-file review](bananapi_m5_pistorm2k_v21.md)
for checked connector routes, selectable TMS routing and power isolation.
The mapping below remains a proposal until assembled-board measurements.

### Variant identification and passive GPIO validation

The maintainer supplied this Raspberry Pi boot-configuration reference:

```text
gpio=0-27=ip
gpio=0-27=pu
[gpio24=0]
kernel=kernel/Emu68-pistorm32lite
[gpio24=1]
kernel=kernel/Emu68-pistorm
```

The supplied comments identify GPIO24 low as the PiStorm32-Lite PCB
pull-down and high as the classic PiStorm pull-up. This establishes the
intended two-family selection, not a separate PiStorm-versus-PiStorm2K
signature. PiStorm2K remains the explicitly selected classic EPM240
target; confirm its actual level on the user's board before claiming
automatic identification. These are BCM GPIO numbers, not WiringPi
indices. Do not translate the blanket `gpio=0-27` initialization into
M5 writes: the Amlogic banks and their other board functions differ.

The same supplied config uses GPIO4 for PS32-Lite keyboard-reset/stealth
selection. That meaning belongs to PS32-Lite; BCM GPIO4 is the continuous
CPLD clock in the classic protocol. Do not apply the PS32-Lite reset test
to the classic clock signal.

The existing `pistorm_get_model()` in `src/pistorm/ps_protocol.c` samples
BCM GPIO17 and GPIO24 with pull-ups. Its documented signatures are:

| Existing detector category | BCM GPIO17 | BCM GPIO24 |
|---|---|---|
| PiStorm16 | High | High |
| PiStorm32 | High | Low |

This source does not establish a separate PiStorm2K signature. It also
calls `set_input()` and `ps_efinix_reset()`, so copying the function would
not be a passive GPIO test. The classic EPM240 target must not use that
FPGA reset/programming path for identification.

In the proposed adapter, BCM GPIO17 is PiStorm header contact 11 (D9),
routed to M5 GPIOX9/contact 21. BCM GPIO24 is PiStorm contact 18 (also
JTAG TMS), routed to M5 GPIOAO8/contact 12. These are routed signals, not
equivalent physical contact numbers on the two boards. Keep both
available for input sampling before enabling the bus or JTAG.

The provided `rpi3_pinout.png` explicitly uses WiringPi/Pi4J numbering;
its "GPIO 5" at physical contact 18 is not BCM GPIO5. The candidate ID
signal is **BCM24 / PiStorm physical contact 18**, proposed to route to
**M5 GPIOAO_8 / physical contact 12**. The M5 contact is confirmed in the
[manufacturer's GPIO table](https://docs.banana-pi.org/en/BPI-M5/BananaPi_BPI-M5).
This is an adapter-routing reference, not authorization to connect the
boards before electrical review. M5 physical contact 18 is GPIOX_1,
which is a different signal in the proposed bus mapping.

After schematic and electrical review, a separate bring-up step should
sample candidate identification contacts as inputs, report raw levels
over UART, and compare against the actual board and a disconnected
baseline. Apply pull resistors only after confirming their suitability
for that circuit. Do not drive a suspected strap, toggle reset, enable
CPLD clocks, or infer a variant from a floating/disconnected input.
That measurement would validate the selected input routes and an ID
signature; it would not validate GPIO outputs, data turnaround or bus
timing. The smoke and CPU-checks images leave GPIO alone. The separate
input-probe image below explicitly configures only AO8; no image
automatically selects a PiStorm variant from its reading.

### Isolated M5 AO8 input probe

The `gpio-probe` image retains the hardware-tested kernel and runs a pure
68k HUNK that configures M5 **physical header contact 12, GPIOAO_8**, as
an input with a weak pull-up. Test it with the M5 completely disconnected
from PiStorm and the Amiga. It is not yet a PiStorm connection test.
It reports two matching samples and prints only when their level changes.
There is no timing claim for the software sampling interval.

The AO register map is derived from the upstream
[G12A bank and pinmux tables](https://github.com/torvalds/linux/blob/v6.12/drivers/pinctrl/meson/pinctrl-meson-g12a.c),
[GPIO direction handling](https://github.com/torvalds/linux/blob/v6.12/drivers/pinctrl/meson/pinctrl-meson.c),
and the M5's existing U-Boot G12 common device tree. All accesses use
standard 68k instructions with little-endian peripheral masks:

| Physical register | AO8 operation |
|---|---|
| `0xff800024` | Set direction bit 8 to 1 (input), before changing pinmux |
| `0xff800018` | Clear mux bits 3:0 to select GPIO mode |
| `0xff80002c` | Set pull-direction bit 8 for pull-up |
| `0xff800030` | Set pull-enable bit 8 |
| `0xff800028` | Read input bit 8 |

Each setup write preserves other pins' fields and verifies readback.
The payload never writes the AO output latch at `0xff800034`, drive
strength, interrupt configuration, other pins' mux fields or CPLD clocks.
No CPLD reset, bus transaction, firmware programming or new ARM service
is involved. A setup mismatch prints `M5 GPIO setup FAIL at <step>` and
halts. Software readback is not proof of physical pad voltage.

Prepare a separate image with `--gpio-probe` instead of `--cpu-checks`.
The test-payload options are mutually exclusive. First hardware test procedure:

1. With power off, remove all PiStorm/Amiga and 40-pin header connections.
   Boot the probe image and capture the UART. Expected: `M5 GPIO AO8
   input+pullup READY`, then `M5 GPIO AO8 HIGH` from the weak pull-up.
2. Verify the header orientation against the manufacturer's pinout.
   With a meter, check contact 12 relative to GND/contact 6. Expected
   isolated input voltage is near 3.3 V; stop if it differs materially.
3. Power off. Connect a **1 kOhm resistor** between M5 contact 12 and
   GND/contact 6, then boot again. Expected: READY followed by LOW.
   This uses a resistor, not a direct short or an external voltage source.
4. Power off, remove the resistor, and boot again. Expected: HIGH.

The resistor test is for the isolated M5 only, after confirming contact
numbers. It does not authorize connecting PiStorm. Send captures for
the unconnected and resistor-to-ground cases, plus the measured voltage.
Both JIT and interpreter payloads are supplied; the usual U-Boot mode
selection works. On 2026-11-30 the user reported 3.03 V at contact 12,
supplied a JIT UART capture showing READY then LOW with the resistor,
and reported HIGH again after removing it and restarting. Together with
the earlier READY/HIGH capture, this validates the isolated AO8 input
route and pull-up/ground test. The low-state voltage was not supplied;
no output drive or bus timing was measured by this test.
A HIGH reading on an unconnected pulled-up input does not establish
board presence or the classic PiStorm variant. Later adapter and PCB
power/voltage review must precede testing the PiStorm GPIO24 strap.

### Isolated X0-to-AO8 output and release check

The separate `--gpio-loopback` image checks one output on the proposed
data bank, without enabling the PiStorm bus. It uses a pure 68k payload
and the same hardware-tested ARM kernel and DTB. All image test options
are mutually exclusive; the default image still contains the original
smoke test. The original loopback image stopped at `X0-input` in the
user's hardware capture on 2026-11-30. Its X-bank base was incorrectly
resolved against CBUS instead of the APB parent bus. The host model
repeated that wrong address and therefore did not catch it. Do not use
the original image for further testing. Revision 2 corrects the base to
`0xff634400`, also independently defined as `G12A_PERIPHS_BASE` in the
existing U-Boot `arch/arm/include/asm/arch-meson/g12a.h`. On 2026-11-30
the user supplied a revision-2 JIT UART capture showing PASS for inputs,
drive-low, drive-high, drive-low-again and release, followed by
`M5 GPIO loopback PASS (JIT); X0 left INPUT`. This validates the bounded
isolated X0/AO8 loopback sequence in JIT mode. A subsequent user UART
capture on the same date also reports all five stages PASS and ends with
`M5 GPIO loopback PASS (interpreter); X0 left INPUT`. Both modes have
therefore passed this bounded physical GPIO test. Electrical timing and
operation with PiStorm attached remain pending.

With the M5 powered off and PiStorm/Amiga disconnected, remove the
previous resistor to ground. Connect a **1 kOhm series resistor between
M5 physical contacts 16 (GPIOX_0) and 12 (GPIOAO_8)**. Nothing in this
loopback connects to ground or a supply pin. Check header orientation
before powering on. Both contacts are on the even-numbered row:

```text
      physical pin 12 (AO8 input) o---[ 1 kOhm ]---o physical pin 16 (X0)
      physical pin 14 lies between them on the header; leave it alone.
```

Write `emu68-bananapi-m5-gpio-loopback-v2.img` with Win32 Disk Imager and
capture the UART. Expected stages are `inputs`, `drive-low`, `drive-high`,
`drive-low-again` and `release`, each followed by PASS. The final line is
`M5 GPIO loopback PASS (JIT); X0 left INPUT`. Test the interpreter on a
separate boot with the usual `emu68_mode` setting. A missing link, stuck
pad or setup readback mismatch must produce FAIL; send the whole log.
The new payload identifies itself with
`M5 GPIO loopback revision 2; PERIPHS=ff634400`. A failure also prints the
physical register address, expected value, observed value and comparison
mask. Values labelled BE use the 68k CPU's byte order; swap bytes when
interpreting little-endian peripheral bit positions. Diagnostic values
are saved before attempting to release X0.

To construct this image from the existing build artifacts:

```sh
python3 build-scripts/make_m5_image.py \
  --kernel build-m5/cpu-affinity/Emu68.img \
  --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb \
  --bootloader build-m5/fip/u-boot.bin.sd.bin \
  --gpio-loopback \
  --output build-m5/gpio-loopback-v2/emu68-bananapi-m5-gpio-loopback-v2.img
```

The X-bank registers come from the same G12A pinctrl tables and the
U-Boot device tree's APB bus at `0xff600000`, then its peripheral block
at child offset `0x34400`, giving physical base `0xff634400`:

| Physical register | X0 operation |
|---|---|
| `0xff634458` | Direction bit 0: set for input, clear for output |
| `0xff63445c` | Output latch bit 0; preload LOW before enabling output |
| `0xff634460` | Read pad input bit 0, including when driving |
| `0xff634528` | Disable only X0's weak bias, preserving other pins |
| `0xff6346cc` | Clear mux bits 3:0 to select X0 GPIO mode |

AO8 retains the input/pull-up setup above. The payload compares two
separated readings of both pads at each stage. It returns X0 to input
while leaving its output latch LOW; both pads must then read HIGH via
AO8's pull-up. Every detected failure attempts to release X0 before
printing its diagnostic. There is no claim of cleanup after a power
fault or CPU hang. No other output, drive strength, clock, interrupt or
reset configuration is changed. This check does not measure CPLD bus
timing, output voltage under load or simultaneous-driver contention.

### Bus routing and clock

The classic protocol is in `src/pistorm/ps_classic_protocol.c` and
`src/pistorm/ps_protocol.h`. It uses 16 multiplexed data lines, register
selects A0/A1, RD/WR, transaction-in-progress, IPL-zero, reset and a
continuous CPLD clock. It currently uses Broadcom GPIO direction,
set/clear and GPCLK registers. M5 requires its own backend; aliasing
Broadcom register addresses to Amlogic registers cannot implement it.

The following is a **proposed adapter routing**, not validated assembly
instructions. Keep D0-D15 on GPIOX0-GPIOX15 so data reads and direction
changes use one bank. Cross-check your PiStorm2K schematic and M5 board
revision before producing an adapter or connecting the boards.

| Classic signal | Classic BCM GPIO | PiStorm 40-pin contact | Proposed M5 GPIO | M5 40-pin contact |
|---|---:|---:|---|---:|
| D0 | 8 | 24 | X0 | 16 |
| D1 | 9 | 21 | X1 | 18 |
| D2 | 10 | 19 | X2 | 22 |
| D3 | 11 | 23 | X3 | 11 |
| D4 | 12 | 32 | X4 | 13 |
| D5 | 13 | 33 | X5 | 7 |
| D6 | 14 | 8 | X6 | 33 |
| D7 | 15 | 10 | X7 | 15 |
| D8 | 16 | 36 | X8 | 19 |
| D9 | 17 | 11 | X9 | 21 |
| D10 | 18 | 12 | X10 | 24 |
| D11 | 19 | 35 | X11 | 23 |
| D12 | 20 | 38 | X12 | 8 |
| D13 | 21 | 40 | X13 | 10 |
| D14 | 22 | 15 | X14 | 29 |
| D15 | 23 | 16 | X15 | 31 |
| A0 | 2 | 3 | X17 | 3 |
| A1 | 3 | 5 | X18 | 5 |
| WR | 7 | 26 | X19 | 32 |
| RD | 6 | 31 | AO4 | 40 |
| RESET | 5 | 29 | AO7 | 35 |
| TXN_IN_PROGRESS | 0 | 27 | A14 | 27 |
| IPL_ZERO | 1 | 28 | A15 | 28 |
| CLK | 4 | 7 | X16 / candidate PWM_E | 26 |
| JTAG TCK (optional) | 26 | 37 | AO9 | 37 |
| JTAG TMS (optional) | 24 | 18 | AO8 | 12 |
| JTAG TDI (optional) | 27 | 13 | H5 | 36 |
| JTAG TDO (optional) | 25 | 22 | AO10 | 38 |

The M5 pin assignments come from the vendor's
[M5 GPIO table](https://wiki.banana-pi.org/Banana_Pi_BPI-M5).
GPIO names are bank-relative, not Raspberry Pi BCM numbers or Linux GPIO
line numbers. Grounds must be common. Plan power separately to avoid
backfeeding between the Amiga/PiStorm and the M5 USB-C supply.

The clock is an unresolved hardware requirement. The current classic
source describes a 200 MHz GPCLK output; that is not evidence that M5
PWM_E can supply the required clock or that every PiStorm2K firmware
revision accepts a substitute. Reserve a clock input option on the
adapter for a suitable external oscillator, and leave the M5 clock
output isolated until the source, frequency, voltage, duty cycle and
signal integrity are verified. Software bit-banging is not an adequate
replacement for the continuous CPLD clock.

Secondary startup identity is now observed on the M5. The next hardware
milestone is clock and GPIO measurements on the adapter. Before an Amiga 2000 boot,
verify idle/reset levels, no simultaneous driving during data turnaround,
RD/WR widths, transaction completion and IPL/reset propagation against a
working Raspberry Pi/classic PiStorm setup. The backend must then reuse
the existing CPLD transaction protocol and preserve core assignments.
Preprogram the EPM240 with the known working PiStorm2K firmware; the
first-boot M5 image does not program JTAG or change that firmware.

## Contribution record

Current standalone bring-up: the user reported the
[connected clock test](bananapi_m5_cpld_clock.md) working on 2026-12-06.
The [read-only CPLD status and data-release test](bananapi_m5_cpld_status.md)
with PiStorm outside the Amiga passed four JIT probes and three interpreter
probes in the user's cumulative capture received on 2026-12-06
(FFFF -> 0000 -> FFFF). The
[36-pattern data-direction test](bananapi_m5_cpld_data.md) then passed
three JIT and four interpreter probes in the user's subsequent capture.
The [STATUS write/feedback test](bananapi_m5_cpld_write.md) subsequently
passed one JIT and two interpreter sequences with HIGH/LOW/HIGH reset
feedback and idle TXN in the user's capture received on2026-12-06.
Direct signal-link stepsA/B subsequently passed in the user's labelled
captures: two stepA JIT runs, one stepB JIT and one stepB interpreter.
Restart success was separately reported without an additional UART run.
The subsequent direct-header capture contains one JIT and one interpreter
STATUS WRITE PASS; a preceding TCK37-series1 kOhm trial contains one JIT
PASS. The user reports TMS HIGH, quiet TCK through cold/warm startup and
clock output including the isolated bias checks, and a good10 MHz waveform
on the full direct connection with the pin7 resistor removed. Restart
success is user-reported without an additional captured sequence. This
completes the standalone direct-header milestone for this tested setup.
The user subsequently reported10/20 MHz selections working and25 MHz
uncertain, without new numeric readings or a UART capture. The
[direct-header clock v2 profile](bananapi_m5_direct_clock.md) preserves
10/20/25 MHz and adds command4 for nominal200 MHz, matching the classic
runtime target.200 MHz pad delivery and functional operation remain
unverified. The M5 runtime PiStorm backend and Amiga bus timing/operation
also remain unverified.

The clock-v2 JIT capture then shows the intended200 MHz divide2 audit,
return to25 MHz and STOPPED/READY. The user observes activity on a25 MHz
scope but supplies no exact frequency/level/duty measurements. The next
[combined CPLD checks](bananapi_m5_cpld_checks.md) run the existing
status0/2/0,36 data-pattern and status read/release tests at nominal200 MHz.
This is standalone protocol groundwork for the runtime backend, not an
Amiga bus test or an electrical200 MHz qualification.

The subsequent two overlapping serial fragments contain four unique JIT
and three interpreter combined-check PASS sequences. Their1528 shared
lines are removed before counting. Each run covers all36 patterns,
STATUS0/2/0 with HIGH/LOW/HIGH feedback and idle TXN, and CPLD status0000
with released dataFFFF. This completes the standalone functional CPLD
milestone for the tested nominal200MHz configuration. The runtime backend
and real Amiga bus timing remain the next implementation/measurement work.

The user then authorized the first installed Amiga test and confirmed
physical /RESET can be held LOW through M5 startup, actual /RESET-/HALT
can be measured and the original68000 is removed. The new
[Amiga reset-hold image](bananapi_m5_amiga_reset.md) writes STATUS0 only
and reads CPLD status, with no reset release or Amiga address request.
It permits controlled reset/status measurements before runtime-backend
integration; installed results and bus timing remain pending.

All four M5 cores start, but current VARIANT=none diagnostic images run
the68k engine on CPU0. CPU1/2 wait because native PiStorm asynchronous
serial/housekeeping paths are not enabled; CPU3's PPC path is conditional
on `enable-ppc`, which the M5 test DT does not set. These are not four-core
68k execution or PPC workload validation. Existing roles are preserved.

Host validation completed for this first-boot implementation:

| Check | Result |
|---|---|
| M5 Emu68 build with GCC 15.2, existing 68k/PPC sources | Compiled and linked |
| Original shared startup path without `BANANAPI_M5` | Compiled |
| Upstream U-Boot M5 build and vendor FIP packaging | Completed |
| Python image-packaging tests | 11 passed for the loopback image; 9 for the GPIO-probe image; 7 for staged CPU checks; 6 for the earlier baseline |
| Loopback instruction walker and GPIO circuit model | 6 host tests pass for revision 2, including rejecting the old CBUS base and checking preserved failure diagnostics; not hardware or CPU-engine validation |
| GNU 68040 disassembly of both HUNK payloads | Reviewed; branch targets and instruction words match the intended tests |
| `fsck.fat -vn` on the image's FAT16 partition | Exit 0 |
| Extraction with mtools | Kernel, DTB and both payloads match their source files |
| U-Boot `mkimage -l` | Recognizes the generated boot script |
| ELF header | AArch64, 64-bit, big-endian |
| Initial M5 UART boot and small JIT/interpreter smoke tests | PASS in user-supplied UART captures, 2026-11-29; build ID above |
| Secondary core identity | Corrected build reports CPU1/2/3 with matching entry/EL1 MPIDR values 0x81000100/0x81000200/0x81000300 |
| CPU diagnostic build | User capture reaches the intended affinity-mismatch stop, 2026-11-29; build ID above |
| Aff1 correction build | Three secondary startup handshakes and JIT/interpreter smoke PASS in separate user UART captures, 2026-11-29; IRQ/FIQ delivery remains unverified |
| Staged CPU-checks payload, JIT and interpreter | All six stages PASS in separate user UART captures, 2026-11-30 |
| AO8 GPIO probe, JIT | User reports 3.03 V at contact 12; READY/LOW captured with 1 kOhm to GND, HIGH reported after removing it and restarting, 2026-11-30 |
| X0-to-AO8 output/release loopback | Revision 2: all five stages and final PASS in separate user JIT/interpreter UART captures, 2026-11-30. Original image failed at X0-input due to incorrect parent-bus address |
| PiStorm2K / Amiga 2000 diagnostic bus tests | One JIT and one interpreter ROM/RAM pass captured2026-12-06: two23-word ROM samples per mode match supplied DiagROM reference, reset-vector aliases match, scratch RAM word/UDS/LDS/restoration pass. Physical timing, IPL delivery and runtime boot pending |

This port and its build/image tooling were AI-assisted. No real hardware
results may be inferred from a successful compilation or image check.
Any eventual PR must name the M5 board revision, EPM240/PiStorm2K variant,
Amiga 2000 configuration, actual firmware, and measured validation.

## Installed ROM/RAM diagnostic continuation (2026-12-06)

One installed JIT reset/status pass was received; the user reports physical
RESET/HALT stay LOW after removing the reset wire. No numerical voltages
or duration were supplied. The next image is the
[DiagROM bus diagnostic](bananapi_m5_diagrom_read.md): automatic CPLD reset
assertion before READY, bounded ROM/reset-vector reads and optional
controlled scratch-RAM/byte-lane checks with real CIA overlay setup.
It releases reset only within requested tests and reasserts before READY;
no manual reset jumper is required. Earlier boot reset state is not
guaranteed by the unchanged firmware. One installed JIT and one interpreter
ROM/RAM pass have now been received: both23-word ROM samples in each mode
match the supplied word-swapped DiagROM reference, reset-vector aliases
match, and all RAM word/byte-lane checks plus restoration report PASS
(JIT original8632, interpreter originalC633). Original attachments and host
comparisons are archived beside the image. Earlier profiles and23 repeated
JIT lines in the second attachment are excluded from the new counts.
Physical timing, native M5 runtime bus integration, interrupt delivery and
Amiga boot remain pending.
