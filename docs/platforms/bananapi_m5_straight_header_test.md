# M5 straight-header input test v1

This image is the next bring-up step for the detachable straight-through
2x20 bridge and the supplied custom classic PiStorm2K/EPM240 board.
It configures and reads real M5 GPIO from an ordinary 68k payload.
It does not drive the data bus, clock, WR, RD, protocol reset or JTAG.
No CPLD firmware is changed. Power arrangements remain user-managed.

## First run: M5 alone

1. Remove the old X0/AO8 loopback resistor and disconnect PiStorm.
2. In Win32DiskImager, select
   `build-m5/straight-header/emu68-bananapi-m5-straight-header-input.img`.
   Select the SD card's drive and click **Write**. Writing replaces its
   existing contents. The raw image is 128 MiB; the `.img.gz` must be
   decompressed first if using the compressed copy.
3. Capture UART at **115200, 8N1, no flow control**, using the same
   dedicated 3.3 V serial connection as previous tests. Boot the M5.
4. Send the complete capture, including all `[SH] BEFORE` register dumps
   printed by U-Boot. At the final prompt type `r`, then `t`, then `h`.

Expected progress markers:

```text
Emu68 Banana Pi M5 STRAIGHT HEADER v1 - INPUTS ONLY
[SH] Inherited direction, bias and mux registers before changes
... fifteen named BEFORE register dumps ...
[SH] U-Boot INPUTS READY - no output-latch or clock writes
... existing Emu68 boot ...
[SH] Straight-header input monitor v1 (JIT)
[SH] 28 header GPIOs INPUT; bias OFF; no bus clock or strobes
[SH] RAW X=........ AO=........ H=........ A=........ CHANGED_BANKS=........
[SH] SD16=........
... 28 named physical-pin levels ...
[SH] TMS_X1 pull-down=LOW
[SH] TMS_X1 pull-up=HIGH
[SH] TMS COMPLETE; X1 INPUT, bias OFF
[SH] UART: r=snapshot t=TMS weak-bias test h=help
[SH] READY (r/t/h)
```

The disconnected X1/contact 18 is expected to follow the internal weak
pull-down and pull-up. That is a prediction to check on hardware.
Other disconnected pads may float. RAW words use normal peripheral
byte order; `SD16` combines the 16 PiStorm data contacts into one word.
`CHANGED_BANKS` reports differences between two masked samples:
X=bit 0, AO=bit 1, H=bit 2, A=bit 3. Samples across banks are not atomic;
this is an input monitor, not a timing analyser or bus transaction.

If the script prints `PREFLIGHT FAIL`, the script exits before loading
the kernel. If the payload prints `GPIO FAIL`, save its stage, register,
expected, observed and mask values. It attempts input/bias-off cleanup
and stops. Neither READY marker establishes electrical compatibility.

## Next connection: prepared bridge, Amiga disconnected

Review the first capture before connecting the bridge. Use the
[connector drawing](bananapi_m5_straight_header.svg) and
[complete mapping](bananapi_m5_straight_header.md).
With power off, leave these contacts interrupted in the bridge:

**1, 7, 13, 17, 18, 22, 26, 29, 31, 37.**

These are both 3.3 V contacts, PICLK, JTAG, WR, protocol RESET and RD.
Grounds pass through. Contacts 2/4 follow the user's selected 5 V power
arrangement. The remaining data, selector and status signals connect
straight through, physical pin N to physical pin N. Preserve pin 1
orientation. Keep the Amiga disconnected during this stage.

Repeat boot and `r`; send the capture. Do not reconnect the open clock
or strobe contacts. A subsequent isolated identification test may bridge
**contact 18 through 1 kOhm**, then use `t`; leave TCK/contact 37 open.
This samples the GPIO24/TMS route, not a unique PiStorm2K identifier.
The software reports levels rather than guessing a board variant.

## Input-only extension after the reported TMS test

For the current straight-header input-monitor image, with PiStorm still
outside the Amiga, the next proposed passive connections are physical
13 to 13 (M5 X4 / TDI), 22 to 22 (X2 / TDO), and 29 to 29 (X14 /
classic CPLD reset-status output). Use a 1 kOhm series resistor in each
new route for the first check. Change the bridge with power off. These
are proposed tests, not reported hardware results.

The role of physical 29 is established by the classic implementation:
`PIN_RESET` is BCM GPIO5 and `ps_classic_protocol.c` samples it from the
GPIO level register in reset handling. The supplied PCB connects it to
SA0/U7-34. Reading that status does not require the M5 to assert reset.
The monitor's `RESET_OPEN` name is a static baseline label.

Keep the tested contact-18 TMS route through its 1 kOhm resistor. Leave
contacts **7, 26, 31 and 37 open**: PICLK, WR, RD and TCK. TDI/TDO
monitoring does not require TCK. A subsequent PCB-net recheck confirmed
that the supplied v2.1 file's `+3.3V` net has only RPi pads 1 and 17,
with no connection to VCC, VCC_INT or regulator outputs. If the physical
board follows that file without added rail links, contacts 1 and 17 may
pass straight through; they do not power the PiStorm logic. The drawing
and initial test instructions retain the original isolated baseline.
Use only the present
input image for this stage; a future clock or bus image needs its own
connection instructions. Power arrangements stay unchanged.

After boot, type `r`, then `t` and send the output. Inspect physical
13/TDI, 18/TMS, 22/TDO and 29/reset-status. TDI is expected HIGH only if
the default jumper and the PCB's R1 pull-up are fitted. TDO and reset
status do not have a prescribed pass/fail level in this unclocked stage.
No active reset, bus transaction or JTAG programming is introduced.

## Implementation and reproduction

The U-Boot preflight first dumps inherited registers, then sets all four
header-bank direction masks to input, disables header biases, and clears
only header mux fields. Every write has a masked readback check. The
payload repeats that setup. Only X1's weak bias changes during `t`, and
the bias is disabled afterwards. Output latches and clock registers are
never written. AO0/AO1 debug UART, AO11 LED, E-bank rail controls, SD
and eMMC pins are outside the changed masks.

The preflight begins at `boot.scr`; ROM, vendor firmware and U-Boot pad
states before that point remain unverified. Inherited dumps help inspect
those states but do not measure transients or prove high impedance from
reset. This is why the first run is without PiStorm.

The kernel and DTB are unchanged from the hardware-tested CPU-affinity
release. Its printed build ID remains
`6260e2c6d5e4bfecca9492630b5fc5cb70f85c95`; identify this profile by the
STRAIGHT HEADER banner and monitor revision. U-Boot was rebuilt from the
same pinned source and toolchain with its built-in `CONFIG_CMD_SETEXPR=y`
enabled; `CONFIG_CMD_SETEXPR_FMT` stays disabled. The original bootloader
lacks this command. No dependency, compiler or CPLD change is needed.

With the previously documented native U-Boot build and FIP tool available,
copy the original release `.config`, run `scripts/config --file .config
-e CMD_SETEXPR -d CMD_SETEXPR_FMT`, then `make olddefconfig`, rebuild and
package using the existing `build-fip.sh bananapi-m5` procedure. The
release includes the exact new config, config diff and build logs.
Generate the image with the existing Python packager:

```text
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --straight-header --output new-straight-header.img
```

Source snapshots, hashes and host-check logs accompany the image.
Host checks cover the FAT container, extraction, script CRCs, emitted
68k instruction decoding and an independent pad model. They are separate
from the user-reported hardware observations below. Existing M5 loopback
and CPU passes apply only to their earlier tests.
Clock generation and bus turnaround still need implementation and
hardware timing measurements before claiming Amiga support.

## User-reported hardware observation, 2026-12-05

The user supplied a UART capture of `Straight-header input monitor v1
(JIT)` reaching `READY (r/t/h)`, described as "With header installed".
The user subsequently confirmed PiStorm was outside the Amiga and bridge
contacts 1, 7, 13, 17, 18, 22, 26, 29, 31 and 37 were open. Thus this is
a connected, interrupted-bridge input-monitor observation. It is not a
measurement of electrical or timing compatibility.

Observed first snapshot:

```text
[SH] RAW X=00060000 AO=8004002B H=0000010B A=00000000 CHANGED_BANKS=00000000
[SH] SD16=00000000
[SH] TMS_X1 pull-down=LOW
[SH] TMS_X1 pull-up=HIGH
[SH] TMS COMPLETE; X1 INPUT, bias OFF
[SH] READY (r/t/h)
```

Both selector inputs (physical 3 and 5) read HIGH. All 16 data inputs,
TXN, IPL_ZERO and the contacts labelled OPEN read LOW in that snapshot.
The masked samples matched across all four banks; this only compares
two samples and does not establish continuous inactivity. Raw words
also include non-header bits, which are excluded from SD16 and the
change mask.

The automatic X1 weak-pull test followed both bias settings. This does
not establish the PiStorm TMS jumper state, connected pull-up strength,
board variant or continuity of the other routes. Clock and bus protocol
operation remain untested. That initial capture contains no U-Boot BEFORE dumps,
no interpreter monitor run and no responses to typed `r`, `t` or `h`.
Reaching the prompt verifies UART output, not command reception.

### Follow-up capture: preflight, serial commands and TMS route

Later on the same day the user supplied a complete attachment containing
four boots and described it as the `r/t/h` responses followed by the `t`
response after the prescribed contact-18 resistor test. The complete raw
capture and machine-readable observations are saved beside the image as
`uart-2026-12-05.txt` and `hardware-validation-2026-12-05.json`.

All four boots reached the U-Boot preflight READY marker and the JIT
monitor prompt without a `[SH]` FAIL marker. The inherited direction
registers were X/H/A=`ffffffff`, AO=`7ffff7fb`; all header direction masks
were input already. Header mux fields were zero: X/H/A mux words zero,
AO mux words `00000011` and `00330000` with zero bits under the header
masks. Non-header AO mux fields were preserved. Bias enables were
nonzero on entry, and the preflight subsequently completed its masked
disable/readback checks. This establishes register states at the dump
point, not transients before the script ran.

Boots 2 and 3 include an extra snapshot, an extra TMS test and another
help response after the initial READY prompt, confirming receipt and
handling of all three serial commands in JIT mode. The unlinked TMS
tests report LOW/HIGH. In the final boot:

```text
[SH] RAW X=00060002 AO=8006002B H=0000010B A=00000000 CHANGED_BANKS=00000000
[SH] p18 TMS_OPEN=1
[SH] TMS_X1 pull-down=HIGH
[SH] TMS_X1 pull-up=HIGH
```

Both the automatic and command-triggered final TMS tests reported
HIGH/HIGH and completed with bias disabled. This is consistent with
reaching the PiStorm TMS pull-up via the planned 1 kOhm link. It does not
measure that resistor or establish a unique board-variant signature.
`TMS_OPEN` is a static label for the default bridge arrangement; the
monitor cannot detect whether a physical link was fitted.

SD16 remained zero. IPL_ZERO read zero in some boots and one in another;
with no PICLK or protocol activity established, no functional interrupt
conclusion follows. Interpreter monitor operation, clock generation,
data-bus drive/release, bus timing and Amiga operation remain untested.

This image and documentation are AI-assisted. The input-only JIT monitor,
serial commands and TMS route have the bounded user-reported observations
above; they do not establish active bus or Amiga compatibility.

### Follow-up with additional resistor links and corrected TDI connection

The user reported adding 1 kOhm links on physical 13, 22 and 29. An
initial follow-up still showed TDI LOW. The user then clarified that
contact 13/TDI had been omitted; contact 18 was not the missing link.
The final redone capture contains two new snapshots with
X=`00060012`, AO=`8006002B`, H=`0000010B`, A=`00000000`, SD16 zero and
CHANGED_BANKS zero. Physical 13/TDI and 18/TMS both read HIGH; 22/TDO
and 29/reset-status read LOW. Both new automatic/repeated TMS tests
report HIGH/HIGH, and `r/t/h` responses are present. No `[SH]` FAIL
marker occurs in the final segment.

The TDI change agrees with reaching its board pull-up after the missing
connection was fitted. TDO and reset-status LOW are observations only;
they do not independently establish continuity or clocked functionality.
The cumulative raw capture is archived as
`uart-input-links-2026-12-05.txt` beside the input-monitor image, with a
separate machine-readable hardware observation report. Earlier boots in
that cumulative file are historical data, not repeated new tests.

Next: [isolated pin-7 clock scope image](bananapi_m5_clock_probe.md).
PICLK remains physically disconnected from PiStorm for that test.
