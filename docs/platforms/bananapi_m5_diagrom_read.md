# DiagROM and scratch-RAM bus diagnostic on Amiga 2000

This continues the installed reset test, with the original68000 removed
and the existing direct40-pin M5/PiStorm2K connection. No adapter changes
or CPLD firmware changes are required. The fitted firmware remains the
user-identified classic "longer hold" binary, exact version unknown.
This is an AI-assisted bare-metal diagnostic using ordinary68040 code
and real M5 GPIO, real Amiga ROM, RAM and CIA hardware. The native M5
Emu68 runtime PiStorm backend and DiagROM execution are still pending.

## Firmware reset control

The user no longer needs to reach or hold a physical reset jumper.
The payload **automatically writes STATUS0**, checks assertion feedback,
idle TXN and CPLD status, and cleans up to clock-off/all-input before
the first READY. The user already reported that STATUS0 retains actual
Amiga RESET/HALT LOW after the previous test and reset-wire removal.

This begins when the diagnostic payload runs. Neither this payload nor
the unchanged U-Boot/FIP guarantees an asserted reset during the preceding
power-on/boot interval. There is no original68000 to execute during that
interval. Warm restarts and power cycles are not guarantees of identical
CPLD startup state; each payload startup performs the assertion again.
No new CPLD bitstream is programmed and no EL2/core/JIT changes are made.

On requested `p` and `m` tests, STATUS2 releases RESET/HALT for bounded
bus accesses. Both successful paths write STATUS0 again **before clock
stop and READY**. Failure after a release attempts a finite STATUS0
reassertion before GPIO/clock cleanup, reports the fault, and halts.
That recovery cannot guarantee reset if GPIO/clock/CPLD access failed,
and does not cancel a stalled CPLD bus cycle: **power the setup off
before retrying a failed test**. No reset jumper is requested for recovery.

## Image and procedure

Flash `build-m5/diagrom-read/emu68-bananapi-m5-diagrom-read.img` with
Win32DiskImager. It is a128 MiB raw SD image. Keep the existing installed
setup and power arrangement; original68000 remains removed. Disconnect
any previous manual reset-hold wire with power off. Serial is1152008N1.

1. Boot and require the new boot-script banner `DIAGROM BUS TEST v1 -
   FIRMWARE RESET CONTROL` and payload banner:

   ```text
   [RR] DiagROM bus v1; AUTO RESET HOLD; JTAG INPUT
   [RR] RESET/HALT ASSERTED; no jumper needed; p=ROM m=RAM a=assert
   [RR] READY (p/m/a/r/s/h)
   ```

   Startup does not issue Amiga address cycles. If it reports FAIL or
   REFUSED, stop and send the log; do not send further commands.
2. Send `p`. It first rechecks STATUS0/status, releases RESET/HALT,
   takes two ROM samples, asserts reset again and cleans up. Expected end:

   ```text
   [RR] RESET/HALT ASSERTED after bus test
   [RR] SAMPLE COMPLETE (JIT); compare ROM bytes; RESET HELD
   [RR] READY (p/m/a/r/s/h)
   ```

   SAMPLE COMPLETE means the finite digital handshake and cleanup
   completed. It is not proof of correct ROM content. AllFFFF/all0000,
   mismatched samples or incorrect addresses are failures of the ROM
   comparison, even if the handshake completed.
3. Compare the entire two samples against the provided programmer binary.
   Save UART text locally and run, from this repository:

   ```powershell
   python -B build-scripts/check_m5_rom_capture.py --rom "C:\Projects\Freelance\Prod\Amiga\Emu\27C160\diagrom_16bit.bin" --uart "path-to-saved-uart.txt"
   ```

   Require JSON `pass: true`, matching addresses, stable data and a
   matching byte-order format. Alternatively paste the `p` log for review.
4. Only after matching ROM samples, send `m` on the same boot. It releases
   RESET/HALT, exposes chip RAM, saves/tests/restores one word, reasserts
   RESET/HALT and returns to READY. Require four `RAM WORD ... PASS` lines,
   `RAM BYTE UDS PASS`, `RAM BYTE LDS PASS`, and
   `RAM PASS; original restored; RESET HELD`. The firmware gates `m` on
   completed `p`, but **cannot know that the host comparison succeeded**.
5. Send the full boot/`p`/`m` log. If scope probes are already accessible,
   capture actual /RESET and /HALT release during p/m and LOW retention
   after READY; the image does not require reaching those pins manually.
   Header29 feedback alone is not a physical reset waveform measurement.
6. Repeat in interpreter after successful JIT results, using U-Boot:

   ```text
   setenv emu68_mode interpreter
   run bootcmd
   ```

   Automatic assertion runs again; repeat `p`, comparison and `m`.

`a` repeats assertion/status only and invalidates the completed-ROM gate;
run `p` again before another `m`. `r` reports raw inputs, `s` cleans GPIO
and clock while keeping the latched reset assertion, and `h` prints help.
Neither `s` nor an unknown command releases reset. The old standalone
clock/STATUS0/2/0 test images remain unsuitable for this procedure.

## Checks and boundaries

`p` reads23 aligned words per sample: F80000-F8001E, F81000, F90000,
FFFFFE and low000000/2/4/6 reset-vector addresses with the reset ROM
overlay still active. The second sample repeats the same addresses.
The host checker verifies low-vector aliases against the first ROM words,
data stability, addresses and reference bytes in either file byte order
or word-swapped order. It reports initial SP/PC words without executing
them. This samples several address lines; it does not exhaustively test
every ROM location/address line or prove the fitted ROM's entire hash.

The supplied PC file is524288 bytes, SHA256:

```text
d5d5b6b19e22dd8594783676d100319dd2fc6451ac186ebd79cba08d3e231bd6
```

After swapping bytes within16-bit words its embedded identification says
`DiagROM ... 16-Jul-20 - V1.2.1`. The expected first four bus words in
that order are `1114 4EF9 00F8 00D2`. This identifies the **PC reference**;
the actual fitted device still needs the comparison. The full ROM binary
is not embedded in the SD image or source archive. `rom-reference.json`
beside the image records the hash and only the sampled expected words.

`m` first writes real CIAA DDRA atBFE201=01 and PRA atBFE001=00, matching
the existing `ps_memtest()` overlay setup in
`src/pistorm/ps_classic_protocol.c`. This turns off OVL so low reads reach
chip RAM. The CIA register/OVL assignments are documented in the
[Commodore hardware manual](https://www.amigadev.elowar.com/read/ADCD_2.1/Hardware_Manual_guide/node012E.html).
These are real hardware writes, not CIA emulation. No other CIA/custom
register is written. End-of-test reset resets the CIA state again.

Scratch is the two bytes at00040000-00040001, within the first512 KiB
chip-RAM region. The saved original is kept in a68k register. Word
patterns0000/FFFF/AA55/55AA are checked, followed by upper-byteA5 and
lower-byte5A writes, verifying that the opposite lane survives. The
original word is restored and read back before reset assertion.
**A failed RAM test may leave these two bytes changed.** This is a
small bus check on a reset machine, not a memory-capacity/stress test.

The physical protocol follows the existing classic backend and
[reference RTL](https://github.com/captain-amygdala/pistorm/blob/88937a623bb71e849c596c86bece4649d815f8e8/rtl/pistorm.v):
DATA write-latch only for writes, ADDR_LO, ADDR_HI with READ/byte flags,
input turnaround, bounded TXN completion, DATA read only for reads.
Every low-address packet must first produce TXN HIGH; completion must
reach LOW within65536 polls. Delays are intentionally conservative and
uncalibrated. UART output occurs only with RD/WR LOW. The existing
nominal200 MHz clock route is unchanged; this is not a new waveform or
minimum-timing measurement. Timeout stage00000204 means TXN stayed busy;
there is no automatic retry or fallback into unbounded waits.

CPLD ACTIVE status reports IPL bits15-13; raw GPIO snapshots include
IPL_ZERO. These are **static observations**, not an interrupt-delivery
test. Reset-propagation claims still require actual Amiga-side waveform
measurements; status writes/feedback cannot substitute for them. Full
interrupt delivery, runtime bus integration and DiagROM/Amiga boot are
later stages.

## Host validation and reproduction

135 host tests passed on2026-12-06. They decode emitted68k code against
an independent GPIO/CPLD transaction model, including automatic reset,
release/assert sequencing, two ROM samples, RAM preservation, word/byte
lanes, overlay-stuck/ignored-write faults, TXN-start/timeout failures and
cleanup. Previous released payloads stay byte-identical. This is host
verification, **not a hardware pass for this new image**.

Packaging checks both68040 disassemblies, unchanged kernel/DTB/U-Boot
hashes, FAT consistency, independent file extraction, script CRC/syntax,
source snapshot hashes and gzip round-trip. No new dependencies are used.

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-m5/package_diagrom_read.py
```

The packaging recipe uses the already installed WSL tools. Runtime
kernel build ID remains6260e2c6d5e4bfecca9492630b5fc5cb70f85c95; identify
this diagnostic by its new RR/boot-script banners rather than that ID.

## Installed hardware result received2026-12-06

The new-profile portion of the user's UART attachment contains one JIT
startup assertion, one completed two-sample ROM probe, and one complete
RAM test. Earlier clock/standalone/reset-test logs in the same attachment
are historical context and are excluded from these counts.

The host checker compared all23 addresses in both ROM samples against
the exact supplied binary. Both samples are stable and match after
swapping the programmer file's bytes within each word. The low reset
vectors match the ROM aliases; the captured initial-PC value is00F800D2.
This verifies the sampled physical reads and byte ordering, not every
location of the512 KiB ROM.

The RAM sequence reports original word8632, all four word patterns,
upper/lower-byte preservation checks, and successful restoration/readback.
The two RELEASED/ASSERTED sequences return to READY without a diagnostic
failure. These are digital transaction results; no new physical reset
waveform, minimum timing or interrupt-delivery measurement was supplied.

Evidence beside the unchanged image:

- `uart-received-2026-12-06.txt`: original attachment, including older context.
- `uart-diagrom-bus-2026-12-06.txt`: new RR-profile suffix only.
- `rom-comparison-2026-12-06.json`: actual reference comparison.
- `hardware-observation-diagrom-bus-2026-12-06.json`: counts, bounds and limits.

The requested interpreter check on the same image and wiring was then
received on2026-12-06. It has one startup assertion, two stable23-word
ROM samples matching the same reference and reset-vector aliases, all
four RAM word patterns, both byte-lane checks, restoration/readback of
original wordC633, and two RELEASED/ASSERTED sequences ending in READY.
There is no new physical waveform or interrupt-delivery measurement.

The second attachment begins with an exact23-line suffix/prefix overlap
from the previous JIT capture. Those repeated JIT results are excluded:
the cumulative unique result is **one JIT and one interpreter complete
ROM/RAM pass**, each with its own automatic startup assertion.

The original second attachment is `uart-interpreter-received-2026-12-06.txt`;
its interpreter-only suffix is `uart-diagrom-interpreter-2026-12-06.txt`.
Reference comparison and cumulative counts are in
`rom-comparison-interpreter-2026-12-06.json` and
`hardware-observation-diagrom-interpreter-2026-12-06.json` beside the image.

The next implementation milestone is native M5 classic runtime bus
integration, followed by broader memory/bus and interrupt validation
before DiagROM execution. Original binary/source archives and packaging
provenance are preserved; these hardware observations supplement them.
