# First installed Amiga 2000 test: reset hold and CPLD status

This image is for the first controlled powered test with M5 and PiStorm2K
installed in the Amiga. It writes **STATUS=0 only**, requesting RESET/HALT
assertion, and reads CPLD status. It never writes STATUS=2 to release
reset and never selects an address or Amiga data-transaction register.
It does not attempt Kickstart or use a native M5 runtime bus backend.

The user confirmed on2026-12-06 that the original68000 is removed, physical
/RESET can be held LOW throughout startup, and both /RESET and /HALT can
be measured. These are the prerequisites for this procedure. The original
CPU does not need removing for every possible PiStorm2K installation;
this procedure uses the particular configuration the user confirmed.

## Use this image for the installed test

Flash `build-m5/amiga-reset/emu68-bananapi-m5-amiga-reset.img` using
Win32DiskImager. It is a128 MiB raw SD image, using the existing tested
kernel, DTB and U-Boot. AO serial remains1152008N1. The M5-to-PiStorm
40-pin direct connection remains the arrangement that passed the
standalone tests; no new adapter or CPLD firmware is supplied.

Install PiStorm in the intended **A2000 CPU/coproc slot**, with correct
orientation. The supplied custom board also documents a modified Zorro
installation; that is a different configuration and is outside this
procedure. Do not treat the PCB connector name "Zorro II / A(B)
Co-Processor" as clearance for an ordinary100-contact Zorro slot. The
supplied board README distinguishes those configurations and their pin20
assignment. Retain the already chosen jumper/power arrangement; power
remains user-managed. Make installation/connection changes with power off.

**Do not run the earlier STATUS WRITE or combined CPLD-check image in
the Amiga:** those deliberately write0/2/0 and release reset temporarily.
The new boot script must say:

```text
Emu68 Banana Pi M5 AMIGA RESET HOLD v1 - EXTERNAL RESET HELD
```

The payload must identify itself as:

```text
[AR] Amiga reset-hold v1; STATUS0 ONLY; JTAG INPUT
[AR] Clock OFF; hold external /RESET through startup
[AR] READY (p/r/s/h)
```

The shared kernel's old "PiStorm bus not enabled" message describes its
native backend. This payload is ordinary68k code accessing real GPIO;
the kernel does not select or identify the diagnostic image itself.

## Measurement points

![Top view of the empty DIP64 68000 socket: HALT17, RESET18 and GND16/53](68000_reset_halt_pins.png)

[Scalable pin-location drawing](68000_reset_halt_pins.svg).

Measure the actual **Amiga-side** /RESET and /HALT relative to Amiga GND.
The M5 header's physical29/PI_RESET is a CPLD output to an M5 input;
it is not the physical Amiga /RESET net. In the reference classic RTL,
PI_RESET becomes HIGH when the CPLD requests reset assertion, even though
the actual Amiga /RESET and /HALT must be LOW. This follows
[the reference RTL](https://github.com/captain-amygdala/pistorm/blob/88937a623bb71e849c596c86bece4649d815f8e8/rtl/pistorm.v);
the fitted binary is still user-identified as classic "longer hold".

An accessible measurement location is the vacant **64-pin DIP68000
socket**, after confirming its package, pin1 and orientation:

| Actual DIP64 socket contact | Signal |
|---|---|
|18 | /RESET |
|17 | /HALT |
|16 or53 | GND |

These are68000 socket numbers, **not M5/RPi header numbers**. They follow
figure11-1 of the
[Motorola/NXP M68000 user's manual](https://www.nxp.com/docs/en/reference-manual/MC68000UM.pdf#page=171).
If the socket/adapter differs, use verified Amiga net labels instead.
In the supplied v2.1 PCB files, Amiga-side nets are `RST` and `HLT`:
U4 pads3/4 respectively, with CPU/coproc connector contacts53/55. These
are design-file references; confirm continuity on the actual assembly
with power off before choosing a test point. Avoid probing fine IC pads
when the empty CPU socket is accessible. Do not wire these5 V-side
signals into the M5 GPIO header for this measurement.

## JIT test, with reset held

1. With the setup off, install the flashed SD and PiStorm/M5 as above.
   Establish the external physical /RESET hold using the arrangement the
   user confirmed. **Hold /RESET LOW before power-on and throughout M5
   startup.** An asserted keyboard combination alone is not proof of a
   continuous physical reset hold; measure the line. The image does not
   assert reset automatically during vendor firmware or U-Boot startup.
2. Power the assembled setup using the user's established arrangement.
   Keep external /RESET held and verify the actual /RESET reads LOW.
   Record /RESET and /HALT voltages before sending any command. /HALT
   before the CPLD assertion is an observation, not a required LOW result.
3. Check both new image banners, then send `r` and **one `p`**. The test
   uses nominal200 MHz for one finite STATUS0 write and status read;
   there are no Amiga address requests or reset-release commands.
4. Require the complete sequence ending in ASSERT/STATUS PASS and READY.
   **Keep external /RESET held** while measuring both actual /RESET and
   /HALT after that result. Both must now be LOW, close to0 V. Record
   actual readings rather than treating pin29 HIGH as the measurement.
5. Only after PASS and both physical lines LOW, briefly remove the
   external reset hold while observing the lines. The CPLD's latched
   STATUS0 should hold **both LOW** after software cleanup/clock stop.
   If either rises, immediately restore external reset, stop the test
   and power down; send the log and readings. This handover is the
   hardware retention check, not an instruction to release CPLD reset.
6. If both remain LOW, send `p` twice more, waiting for PASS and READY
   after each. Record the two physical voltages again. Send `s`; both
   should stay LOW because cleanup does not write STATUS. Restore the
   external /RESET hold before rebooting or powering down.

Stop on FAIL, REFUSED, unexpected TXN HIGH, missing feedback or a physical
reset/halt failure. Keep the external hold and power down before changing
connections or retrying. Failure cleanup is attempted, not guaranteed if
MMIO access fails; the latched CPLD status may be unknown after a fault.

## Interpreter and report

If JIT and the physical hold/retention checks pass, **restore and verify
the external /RESET hold before restarting M5**, keep it through U-Boot
and select:

```text
setenv emu68_mode interpreter
run bootcmd
```

Repeat the same installed test and measurements. Send the full UART log,
the installation/slot description and a small reading table:

| Phase | Amiga /RESET voltage | Amiga /HALT voltage |
|---|---|---|
|Before `p`, external /RESET held |Measured |Measured |
|After first `p`, external /RESET held |Measured |Measured |
|After conditional external-hold removal |Measured |Measured |
|After repeated `p` and `s` |Measured |Measured |

A startup capture showing the externally held /RESET staying LOW is
useful. Record JIT and interpreter observations separately. There is no
expectation of an Amiga boot picture; the Amiga deliberately stays reset.

## Commands and implementation

| Command | Action |
|---|---|
|`p` |STATUS0 once, PI_RESET assertion feedback, idle TXN, CPLD status read/release, cleanup |
|`r` |Raw X/AO/H/A GPIO inputs |
|`s` |Clock-off and GPIO-input/bias-off cleanup; no STATUS write |
|`h` |Help |

`1/2/3/4/w/a/d/t` have no action. There is no continuous-clock selection,
36-pattern phase, reset-release command, JTAG operation or Amiga cycle.

Every `p` preloads selectors for STATUS3 with RD/WR LOW, starts the existing
nominal200 MHz route with readback guards, checks pre-readFFFF, writes a
single zero word, verifies p29 HIGH and TXN LOW, releases all data pins,
and reads status only after input direction checks. Active status low13
bits must be zero; upper IPL bits may vary and are reported. Released
data must return toFFFF. No UART output occurs while RD/WR is HIGH.
Cleanup stops the clock and returns GPIOs to input/bias OFF before:

```text
[AR] ASSERT/STATUS PASS (JIT); measure /RESET and /HALT
[AR] READY (p/r/s/h)
```

PASS establishes the Pi-side transaction checks. Physical assertion and
retention require the external measurements above. The reference RTL
drives reset/halt from the latched STATUS bit; stopping PICLK should not
release them, but the fitted hardware must establish that result.

126 host tests passed on2026-12-06, including both modes, idle boot,
STATUS0-only WR strobes, STATUS-only selection, repeated commands,
variable IPL bits, ignored release/clock commands, stuck feedback,
missing CPLD, active TXN and clock/data/strobe cleanup failures. Earlier
released payloads remain byte-identical. Packaging verifies disassembly,
FAT/extraction, script CRC/syntax, source hashes and gzip round-trip.
One installed JIT PASS was subsequently received on2026-12-06: PRE FFFF,
STATUS0, p29 HIGH, TXN LOW, ACTIVE0000, RELEASE FFFF and AR PASS/READY.
The user reports that actual /RESET and /HALT stay LOW after removing
the external reset wire. No numerical voltages or retention duration
were supplied, and no installed interpreter pass was captured. The
excerpt and observation are archived beside the image; the original
image, source archive and original packaging provenance are unchanged.
No new toolchain, JIT, EL2,
core-role or CPLD firmware change is made. This work is AI-assisted.

The standalone prerequisite was four JIT and three interpreter combined
nominal200 MHz passes; see the
[archived functional results](bananapi_m5_cpld_checks.md). The next work
after installed reset/status verification is the
[DiagROM bus diagnostic](bananapi_m5_diagrom_read.md), which automatically
asserts CPLD reset, releases it only for requested ROM/RAM tests, and
uses bounded completion waits. Its optional RAM phase includes real CIA
overlay setup. A native M5 runtime bus backend remains separate work.
No full Amiga support or successful boot is claimed.

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --amiga-reset --output new-amiga-reset.img
```
