# Banana Pi M5 classic CPLD checks at nominal 200 MHz

This image combines the earlier status-write, data-pattern and status-read
tests into one finite `p` command at the intended classic 200 MHz clock
configuration. Use the existing full matching-pin direct connection with
**PiStorm outside the Amiga**. No wiring or CPLD firmware change is needed.
The exact fitted firmware binary remains unknown; the user identifies it
as classic PiStorm "longer hold".

This is the next standalone protocol check on the path to the M5 runtime
backend. It does not issue Amiga address requests or run Kickstart.

## Hardware result received 2026-12-06

The two supplied serial fragments contain **four unique JIT passes and
three interpreter passes** of this combined nominal200MHz profile.
They overlap by exactly1528 lines, including all four JIT sequences;
those shared sequences are counted once. Older `[PW]`10MHz status-write
runs are also present and are excluded from this profile's result.

Every `[PB]` sequence contains STATUS0/2/0, reset feedback HIGH/LOW/HIGH,
idle TXN, all36 expected patterns in order, input release PASS, active
CPLD status0000, released dataFFFF, CHECKS PASS and READY. Boot banners
identify CLASSIC200MHz CHECKS v1; the33040-byte JIT and33424-byte
interpreter payload loads match the released profile. No FAIL or
INCONCLUSIVE occurs in these test sequences.

This completes the standalone functional CPLD milestone at the nominal
200MHz configuration for the tested setup. PASS follows software checks
of GPIO/clock cleanup; the attachments contain no new independent scope
measurement of the post-run state or exact clock waveform. No Amiga
transaction or runtime bus-backend result is inferred.

Original attachments, the merged normalized log and the bounded observation
record are stored in `build-m5/cpld-checks` as
`uart-fragment-1-2026-12-06.txt`, `uart-fragment-2-2026-12-06.txt`,
`uart-combined-2026-12-06.txt` and `hardware-observation-2026-12-06.json`.
Original released image, payload and source archive bytes are unchanged.

## Image and test batch

Flash `build-m5/cpld-checks/emu68-bananapi-m5-cpld-checks.img` with
Win32DiskImager. It is a 128 MiB raw SD image using the same tested kernel,
DTB and U-Boot. UART remains 115200 8N1 on the dedicated AO serial port.
At boot the clock is OFF, header GPIOs are inputs and the test waits:

```text
[PB] Classic checks v1; 200MHz nominal; AMIGA DISCONNECTED; JTAG INPUT
[PB] Clock OFF; p=status0/2/0 + 36 patterns + status read
[PB] READY (p/r/s/h)
```

| Command | Action |
|---|---|
| `p` | One finite combined check at nominal 200 MHz |
| `r` | Raw GPIO input snapshot |
| `s` | GPIO/clock cleanup; does not write STATUS or release RESET/HALT |
| `h` | Help |

Commands `1/2/3/4/w/t` are ignored. This is a functional test image;
it does not offer continuous clock selections.

1. Boot in default JIT mode and send `p`. Wait for PASS and READY.
2. If it passes, send `p` twice more, waiting for PASS and READY each time.
   This checks that direction/clock cleanup and feedback state rearm.
3. Restart to U-Boot, select interpreter and repeat three `p` runs:

   ```text
   setenv emu68_mode interpreter
   run bootcmd
   ```

4. Send the full UART output, including boot/preflight and every run.
   A cold-start JIT `p` after those runs is useful if convenient; identify
   it separately in the report rather than inferring a power cycle.

On FAIL or INCONCLUSIVE stop the batch and send diagnostics. Power-cycle
before retrying a failed probe: software cleanup attempts to release GPIOs
but cannot guarantee the CPLD's latched status after an MMIO failure.

**Each completed run leaves STATUS=0, requesting RESET/HALT asserted.**
It also turns the clock OFF and returns header GPIOs to inputs/bias OFF.
`s` only performs GPIO/clock cleanup; it does not release the latched reset
request. This profile is exclusively for the standalone board.

## Checks and expected output

After selecting STATUS register3, the probe configures master F divide2
and pad1 divide1 from nominal 400 MHz FCLK_DIV5. The same readback guards
used by the passed slower tests apply. Expected active fields are
`MCLK_F & 0xc700ffff == 0x87000001`,
`PAD_CTRL0 & 0xe7ff0000 == 0x85000000`, and X5 function2.
The source PLL is not retuned; CLK81 enable remains untouched.

The finite sequence is:

1. Enable weak data pull-ups with all data inputs and RD/WR LOW. PRE must
   read `FFFF` before any STATUS write.
2. Write STATUS `0000`, `0002`, `0000`, using separate checked setup,
   WR-high, hold and release intervals. Verify the driven data pads,
   input release and idle TXN at each phase. Physical29/PI_RESET feedback
   must follow HIGH/LOW/HIGH. It remains an M5 input.
3. With RD/WR LOW and STATUS still selected, drive 36 patterns: zero,
   all ones, alternating words, walking ones and walking zeroes. Sample
   the physical GPIO input pads for each. These are M5 pad checks, not
   readback of words latched by the CPLD; WR stays LOW throughout.
4. Release all 16 data pins to input and require `FFFF`. Pulse RD for the
   real CPLD status word, then drop RD before any UART output. The low
   13 bits must be zero; the upper three IPL bits can vary outside Amiga.
   After release all 16 lines must return to `FFFF` under weak pull-ups.
5. Clear control outputs, stop/release the clock, return GPIOs to input
   and disable biases before reporting PASS and READY.

Output retains `[PW]`, `[PT]` and `[PS]` phase labels for comparison with
earlier captures. Successful completion ends with:

```text
[PS] RELEASE RD=0 SD16=0000FFFF
[PB] CHECKS PASS (JIT)
[PB] READY (p/r/s/h)
```

Interpreter mode identifies itself in BEGIN/PASS. A release feedback HIGH
instead of LOW produces `[PW] INCONCLUSIVE: no reset feedback transition`
after cleanup, with no CHECKS PASS. Seeing READY alone is not a pass.

## What this establishes

The preceding clock-v2 capture shows the intended nominal 200 MHz register
configuration, a switch back to 25 MHz and a successful stop. The user
observed activity using a 25 MHz scope with AC/DC coupling; exact waveform
parameters were explicitly unknown. That is not an exact 200 MHz frequency
or signal-quality measurement. The
[clock observation record](bananapi_m5_direct_clock.md) preserves these limits.

A hardware PASS here will show that the fitted CPLD responds to STATUS
writes and reads under that clock configuration and that GPIO data can
change direction correctly. The software strobes deliberately retain the
earlier long, uncalibrated 4096-iteration delays. It will not measure the
minimum strobe widths, qualify maximum throughput, prove exact clock
frequency/levels, or establish real Amiga bus timing. No transaction
address, Amiga RAM, ROM, DTACK or interrupt-cycle behavior is tested.

The next implementation is the M5 classic runtime bus backend: shared
board mapping/direction handling, existing register selection, bounded
completion waits and cleanup. First powered Amiga testing remains a
separate under-reset stage before ROM/vector reads, RAM/byte-lane/IPL
tests and a Kickstart boot attempt. Firmware preservation remains the plan.

## Host validation and reproduction

117 host tests passed on 2026-12-06. The independent pad/protocol model
checks both modes, exact STATUS0/2/0 strobes, all 36 data patterns, read
and write direction exclusions, no UART during RD/WR, three repeated
runs, reset-feedback ambiguity, absent CPLD/WR, each bad driven data bit,
clock/strobe/direction failures and cleanup. The earlier released status,
data and write payloads remain byte-identical. These are host results;
the subsequent hardware results are recorded separately above.

Packaging verifies both payload disassemblies, the FAT filesystem,
independent extraction, boot-script CRC/syntax, source archive hashes and
gzip round-trip. Source, recipe, prior clock evidence, provenance and
SHA256SUMS accompany the image. Existing dependencies/toolchain are reused;
there are no JIT, EL2, core-role, memory-map or CPLD firmware changes.
Build ID remains `6260e2c6d5e4bfecca9492630b5fc5cb70f85c95`.
This work is AI-assisted.

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --cpld-checks --output new-cpld-checks.img
```
