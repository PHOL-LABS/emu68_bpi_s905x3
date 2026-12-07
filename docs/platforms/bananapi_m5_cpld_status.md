# Banana Pi M5: classic CPLD status and data release

This is the next standalone test after the user's working connected-clock
profile. PiStorm remains **outside the Amiga**. The fitted classic
"longer hold" CPLD firmware is preserved. Its exact binary is unknown.
The new image reads the CPLD's existing internal status register and
checks that it drives and releases the data pins. The user's cumulative
UART capture received on 2026-12-06 contains four JIT passes and three
interpreter passes. This result does not establish Amiga compatibility.

## Image and bridge changes

Flash `build-m5/cpld-status/emu68-bananapi-m5-cpld-status-read.img` with
Win32DiskImager. This is a raw 128 MiB image. Kernel, DTB and signed
U-Boot are unchanged from the working clock-delivery release. Only the
ordinary 68k payload and boot/profile documentation change.

With power off, add these two connections to the current bridge:

```text
 Banana Pi M5              removable series links           PiStorm RPi header

 physical26 / X16 / WR ---------[ 1 kOhm ]------------------ physical26 / WR
 physical31 / X15 / RD ---------[ 1 kOhm ]------------------ physical31 / RD

 physical7  / X5  --------------[ 100 Ohm ]----------------- physical7 / PICLK
                              existing clock link

 physical37 / AO9 / TCK ----------- OPEN ------------------ physical37 / TCK
```

These are **physical header contact numbers on both boards**, not BCM
or bank-relative GPIO numbers. Keep the existing 1 kOhm input links on
13/18/22/29 and all other current data/selector/status/ground links.
Power remains user-managed. No PiStorm PCB or firmware change is needed.
This temporary bridge is not yet approval for a direct, full header
connection or for inserting the board in the Amiga.

Physical29/BCM5 is **PI_RESET from the CPLD to the host**; the M5 must
leave it as an input. TDI/TMS/TDO remain inputs with bias off, and TCK37
stays physically open. The payload does not perform JTAG operations.

## Commands and expected output

UART remains 115200 8N1 with no flow control. Boot should reach:

```text
[PS] Classic status read v1; AMIGA DISCONNECTED; TCK OPEN
[PS] Clock OFF; data INPUT; p runs one 10MHz status read
...
[PS] READY (p/r/s/h)
```

The U-Boot script first verifies all 28 header GPIOs as inputs, bias off,
with GPIO pinmux, before loading the kernel. Earlier firmware pad states
before `boot.scr` are not validated by this check. On entry the payload
also verifies those settings and disables the clock. It does not
automatically run the probe. Commands are:

| Command | Action |
| --- | --- |
| `p` | One finite 10 MHz status drive/release test; cleanup before PASS |
| `r` | Passive raw input bank snapshot |
| `s` | RD/WR low, clock off, all header GPIOs input and bias off |
| `h` | Help |

Send `p` and capture the full output. A successful result has:

```text
[PS] STATUS BEGIN (JIT)
[PS] PRE RD=0 SD16=0000FFFF
[PS] ACTIVE SD16=0000xxxx
[PS] RELEASE RD=0 SD16=0000FFFF
[PS] STATUS DRIVE/RELEASE PASS (JIT)
[PS] READY (p/r/s/h)
```

`xxxx` above is a placeholder for the actual word, not literal output.
Its low 13 bits must be zero. The top three bits carry IPL; their value
is unspecified with PiStorm outside the Amiga. Values such as `0000`,
`2000` or `E000` satisfy this check. A PRE/RELEASE value other than FFFF,
or an ACTIVE word with low bits set, produces FAIL and attempts cleanup.
Send that log without adding further connections.

After JIT passes, repeat `p` a few times, then reboot and select
interpreter mode at U-Boot:

```text
setenv emu68_mode interpreter
run bootcmd
```

Send `p` again and capture the interpreter result. Do not use `saveenv`.
Only this new profile accepts `p`; old clock images still use 1/2/3.

## What the test changes

At probe start it preloads WR/RD low and selector=3 while those four
GPIOs are inputs. It then enables only these four GPIO outputs:
physical3/5 (selectors), 26 (WR) and 31 (RD). WR stays low throughout
the probe. All 16 data pins, PI_RESET29 and the other status/JTAG pins
remain M5 inputs. The tested MCLK1 path starts at nominal 10 MHz, with
the same PLL/root/master/pad guards as the working clock-only image.
It does not retune the PLL or write the CLK81 registers.

The three phases challenge the interface rather than accepting an
undriven all-zero data snapshot:

1. Enable weak pull-ups on the 16 data inputs. With RD low, expect FFFF.
2. Select REG_STATUS=3 and assert active-high RD. After a finite settling
   loop, sample all 16 data bits. Lower RD **before any UART output**.
   Expect the CPLD to override the pull-ups with zero in status bits12:0.
3. With RD low again, expect FFFF, showing release back to the pull-ups.

Every settling loop runs a fixed 4096 iterations; it is not a calibrated
time measurement. No TXN/Amiga handshake is awaited. Success clears RD/WR,
detaches and gates off MCLK1, and verifies all 28 header GPIOs input and
bias off before printing PASS. Detected failures attempt the same
cleanup; a failing MMIO readback cannot guarantee that hardware obeyed it.
The clock is not left running between probes.

The reference behavior comes from the existing
[`ps_read_status_reg()`](../../src/pistorm/ps_classic_protocol.c) and
[classic PiStorm RTL](https://github.com/captain-amygdala/pistorm/blob/main/rtl/pistorm.v):
REG_STATUS=3, RD high enables CPLD data output, and a sampled status
contains IPL in bits15:13 and zeros below. WR rising edges trigger
writes and bus requests; this test generates none. This is a source-based
expectation for a classic-compatible image, not identification of the
unknown fitted "longer hold" binary. A discrepancy needs investigation.

## Diagnostics and limits

FAIL diagnostics use hexadecimal stage numbers. `reg=00000000` means
the assembled logical SD16 word rather than a physical MMIO register.

| Decimal stage (hex) | Check |
| --- | --- |
| 62/63/64 (3E/3F/40) | Control latches, STATUS selection and directions |
| 65-67, 75-77 (41-43, 4B-4D) | Data pull direction and enable readbacks |
| 70 (46) | PRE word equals FFFF |
| 71 (47) | ACTIVE low13 bits equal zero |
| 72 (48) | RELEASE word equals FFFF |
| 80/81 (50/51) | RD high/low output-latch readback |
| 82/83 (52/53) | Control clear and final input/bias cleanup |

Earlier clock stages retain their existing numbers: PLL check43/2B,
master/pad setup47-53 and60, detach/gates55/56/61. Stage53 decimal is
pinmux, while stage83 decimal is the final input/bias check.

A PASS checks status output against weak pulls and release under this
slow test. It does not exercise SD bits15:13 with known patterns,
address/data writes, TXN, reset commands, Amiga bus timing or maximum
clock rate. It does not release the runtime PiStorm backend. Subsequent
tests can add controlled status writes/data direction turnaround, then
measured bus behavior before an Amiga boot attempt.

## Hardware result received on 2026-12-06

The user's capture ends with the new CLASSIC STATUS READ v1 profile,
the expected U-Boot input preflight and one complete JIT probe:

```text
[PS] STATUS BEGIN (JIT)
[PS] PRE RD=0 SD16=0000FFFF
[PS] ACTIVE SD16=00000000
[PS] RELEASE RD=0 SD16=0000FFFF
[PS] STATUS DRIVE/RELEASE PASS (JIT)
[PS] READY (p/r/s/h)
```

The input samples show the expected FFFF -> 0000 -> FFFF drive/release
sequence. Reaching PASS also means the payload's final GPIO direction,
bias and clock-gate readbacks succeeded. These are digital samples and
register readbacks, not scope measurements of edges or physical clock
stop. This first capture contained one JIT probe; the subsequent capture
documented below also covers repeated probes and interpreter mode.
Data output from the M5, WR pulses, TXN, reset commands and Amiga bus
transactions remain untested.

The raw capture is archived as
`build-m5/cpld-status/uart-status-jit-pass-2026-12-06.txt`, with a bounded
record in `hardware-observation-2026-12-06.json` in that directory. Earlier
sections of the same capture show the previous clock profile and boot-ROM
SD retries; the final boot reaches the new profile and PASS. No cause for
those retries is established by this result. The released image and
source archive remain unchanged; their embedded pending-status wording
and original `provenance.json` describe the pre-test packaging state.

The subsequent cumulative capture contains **four JIT probes and three
interpreter probes**, all with PRE FFFF, ACTIVE 0000 and RELEASE FFFF,
each followed by PASS and READY. These counts describe the contents of
that capture; its earlier JIT result overlaps the first capture and is
not counted again as a separate hardware run. The new raw archive is
`uart-status-repeat-2026-12-06.txt`, with details in
`hardware-observation-repeat-2026-12-06.json` in the same release directory.
No additional waveform measurements were supplied. The next image is
the [36-pattern data-direction test](bananapi_m5_cpld_data.md); it uses
the same bridge, keeps WR low, and adds M5 data output before repeating
the status read after returning all data pins to input.

## Host validation and reproduction

77 host tests passed on 2026-12-06, including both new payload modes,
varying IPL bits, repeated probes, missing CPLD, stuck-low data,
failure to release, unexpected status bits, clock refusal and injected
MMIO failures. The model checks every write: only the four controls
may become GPIO outputs, WR never drives high, RD requires STATUS and
the clock, and no UART output occurs while RD is high. This is host
validation, not a hardware result. Both payloads are independently
disassembled during packaging; FAT extraction, filesystem, script CRC,
source archive and gzip checks accompany the image. Work is AI-assisted.

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --cpld-status --output new-status-read.img
```
