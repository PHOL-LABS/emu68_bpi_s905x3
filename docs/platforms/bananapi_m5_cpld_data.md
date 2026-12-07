# Banana Pi M5: 36 data patterns and direction turnaround

The preceding status-read image passed repeated JIT and interpreter
probes on the user's M5/custom classic PiStorm2K with EPM240. This image
adds M5 data output, verifies the physical GPIO input samples for 36
patterns, releases those outputs, and repeats the working CPLD status
read. The user's capture received on 2026-12-06 contains **three JIT
passes and four interpreter passes**, each with all36 patterns correct.
It preserves
the fitted CPLD firmware and keeps WR low throughout each probe.

## Image and wiring

Flash `build-m5/cpld-data/emu68-bananapi-m5-cpld-data-turnaround.img`
using Win32DiskImager. It is a raw 128 MiB image. Kernel, DTB, signed
U-Boot and core roles are unchanged; only the ordinary 68k payload and
image profile change. Build ID remains
`6260e2c6d5e4bfecca9492630b5fc5cb70f85c95`.

**Use exactly the bridge that passed the status test. No new links.**
PiStorm stays outside the Amiga, TCK37 stays open, and power is
user-managed. Existing links include:

| Physical contacts, M5 to PiStorm | Existing connection |
| --- | --- |
| 7 to 7, PICLK | 100 Ohm temporary series link |
| 26 to 26, WR | 1 kOhm series link |
| 31 to 31, RD | 1 kOhm series link |
| 13/18/22/29 to matching contacts | Existing 1 kOhm input links |
| 37 to 37, TCK | OPEN |
| Data, selectors, status and grounds | Current approved bridge |

No Raspberry Pi or other driver is connected to the same header.
Physical29 is the CPLD's PI_RESET output and remains an M5 input.
TDI/TMS/TDO remain inputs with bias off. This image does not issue a
reset command, perform JTAG, or permit full-header/Amiga connection.

## Run

Boot on UART115200 8N1 with no flow control. The U-Boot banner should
identify `CLASSIC DATA TURNAROUND v1`, followed by the input preflight.
At payload entry expect:

```text
[PT] Classic data turnaround v1; AMIGA DISCONNECTED; TCK OPEN
[PT] Clock OFF; data INPUT; p runs 36 patterns then status read
...
[PS] READY (p/r/s/h)
```

Clock and data outputs are off at boot. Send **`p`** once. Expected
successful output includes:

```text
[PT] DATA TURNAROUND BEGIN (JIT)
[PS] PRE RD=0 SD16=0000FFFF
[PT] DATA=00000000 PASS
[PT] DATA=0000FFFF PASS
[PT] DATA=0000AAAA PASS
[PT] DATA=00005555 PASS
... sixteen walking-one patterns, then sixteen walking-zero patterns ...
[PT] DATA INPUT release PASS; reading CPLD status next
[PS] ACTIVE SD16=0000xxxx
[PS] RELEASE RD=0 SD16=0000FFFF
[PT] DATA TURNAROUND PASS (JIT)
[PS] READY (p/r/s/h)
```

The ellipsis and `xxxx` above are placeholders. The CPLD status word's
low13 bits must be zero; its upper3 IPL bits remain unspecified outside
the Amiga. After PASS, clock-off and all-input/bias-off readbacks have
succeeded. `r` gives raw input banks, `s` repeats cleanup and `h` shows
help. The old 1/2/3 clock commands and TMS command are ignored.

Send the full output. If JIT passes, run `p` again, then reboot and use
the same interpreter selection as before:

```text
setenv emu68_mode interpreter
run bootcmd
```

Send `p` again. On FAIL, send the available log before changing the
bridge. No additional pins need connection for either mode.

## Sequence and what PASS means

The probe reuses nominal 10 MHz MCLK1 and the tested status selector=3.
It first confirms RD low and weak data pull-ups produce FFFF. It then
preloads all data output latches to zero while the data pins are inputs,
and enables only the 16 data GPIO outputs in addition to the four
previously tested controls. WR and RD stay low for every pattern.

For each of 36 patterns it updates masked data latches, waits a finite
4096-iteration settling loop, reads the GPIO **input** registers and
compares the assembled SD16 word against the requested pattern. It does
not compare output-latch values alone. Patterns are all-zero, all-one,
AAAA, 5555, each single bit high, and each single bit low.

It then verifies the direction registers for all three data banks are
input, waits and checks FFFF with pull-ups. Only afterward does it raise
RD, sample the CPLD status, lower RD before UART output, and check data
release. Cleanup releases data first, clears control latches, detaches
the clock, gates pad1/master F off and verifies all 28 header GPIOs input
and bias off. Detected failures attempt input release before other
cleanup; a failing MMIO readback cannot guarantee hardware obeyed it.

Successful GPIO pad samples check drive levels at the M5 and can reveal
stuck or coupled connected lines. **They do not prove that the CPLD
latched the pattern or that every remote CPLD data bit is routed correctly.**
WR is never pulsed, so no status/address/data write or Amiga bus request
is generated. The final read does check that the CPLD can drive the
shared lines after the M5 has released them. Status writes, TXN, reset
propagation, bus timing and Amiga operation remain later tests.

## Hardware result received on 2026-12-06

The supplied cumulative capture includes seven complete data-turnaround
probes: three JIT and four interpreter. Each reports all36 patterns in
the intended order, PRE FFFF, DATA INPUT release PASS, ACTIVE status0000,
RELEASE FFFF, final mode-specific PASS and READY. These digital pad samples
and cleanup readbacks validate the tested sequence. No independent edge,
WR pulse, maximum clock or Amiga bus measurements accompany this capture.

The raw capture is archived as `build-m5/cpld-data/uart-data-pass-2026-12-06.txt`,
with per-mode counts and limits in `hardware-observation-2026-12-06.json`.
The released image and source archive remain unchanged; their embedded
pending-status wording and original provenance describe pre-test packaging.
WR was held low in this image. The next profile is the
[STATUS write/feedback test](bananapi_m5_cpld_write.md), still outside the
Amiga, using only existing status values0/2/0 and the same bridge.

## Register sources, diagnostics and host checks

The GPIO output addresses follow the upstream Linux v6.12
[G12A bank table](https://github.com/torvalds/linux/blob/v6.12/drivers/pinctrl/meson/pinctrl-meson-g12a.c)
and [register windows](https://github.com/torvalds/linux/blob/v6.12/arch/arm64/boot/dts/amlogic/meson-g12-common.dtsi):

| Bank | Direction | Output | Input | Data mask |
| --- | --- | --- | --- | --- |
| X | FF634458 | FF63445C | FF634460 | Derived from SD mapping; excludes controls, clock and status |
| AO | FF800024 | **FF800034** | FF800028 | 00000590 |
| H | FF634464 | FF634468 | FF63446C | 00000020 |

AO output uses register index4 relative to its GPIO window at FF800024;
it is not at FF800020. UART and non-data GPIO fields are preserved by
masked read/modify/write. Drive-strength registers and PLL frequency
fields are unchanged. Clock root/master/pad guards and CLK81 read-only
handling remain as documented for the working clock profile.

FAIL diagnostics retain the status image's format. Decimal stages90-92
(hex5A-5C) cover data latches, 93-95 (5D-5F) output directions, 96-98
(60-62) input release, and99 (63) the released FFFF word. Pattern checks
use stages100-123 **hexadecimal**, one per pattern (decimal256-291).
For logical SD16 comparisons `reg=00000000`; expected/observed/mask are
the assembled logical words. Other stages retain their earlier meanings.

87 host tests passed on 2026-12-06. New model checks cover all36 patterns
in both modes, physical-pad mismatches on every data bit, preload and
direction failures in all three banks, repeated probes, final status
failure and clock/RD cleanup. Every modeled store checks WR-low and
forbids simultaneous M5/CPLD data output. RD is permitted only with all
data GPIOs input, STATUS selected and the verified clock enabled.
The earlier status payloads remain byte-identical to their hardware-tested
release. These are host checks, not a result on the new hardware payload.

Packaging independently disassembles both 68040 payloads, checks FAT16,
extracts and compares all files, checks boot-script CRCs/shell syntax,
and verifies the source archive and gzip. Sources and provenance are
included. This work is AI-assisted.

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --cpld-data --output new-data-turnaround.img
```
