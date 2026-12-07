# M5 v5: explicit cold blitter initialization

**Hardware update:** the supplied v5 capture (build
`cf26b27b7f9a3c9052a1546350c1b688e3d6340d`) completes A-only initialization
from BUSY=1, all 16 repeated blits, the full suite at 500 ns packet timing,
and cached ROM mapping with CRC `850209cd`. The user reports guest operation
is still very slow. This is one recorded successful initialization, not a
repeat-cold reliability result. See the [v6 measurements and next image](bananapi_m5_v6.md).

V4's passive drain did not resolve the cold state. The user captured the
same `initial=4000 final=4240 polls=10000 timeout=1` on `b`, `p` and `t`,
including `p` after selecting `f`. These are bounded STOPs. `f` itself
returns READY. No v4 performance measurement or cached-ROM boot was reached.

V5 replaces that first drain with a one-time pre-guest initialization.
The original packaging-time host-only status is preserved in the v5
release; the hardware update above was received afterward. V4 and earlier
images and source archives are retained.

## Next run

Flash `build-m5/native-bus-v5/emu68-bananapi-m5-native-bus-v5.img` with
Win32DiskImager. Keep the current installed A2000/direct-header setup,
original 68000 removed, dedicated UART and real Amiga video. No wiring
change or manual reset jumper is requested.

1. Cold power-on; require `Console v5; A-only cold-init/ROM-shadow`.
2. Send `b` at default timing. Send all `[BI]` and `[BD]` output. Require
   `COLD INIT COMPLETE`, eight checked fill/copy rounds, RAM restoration
   and `REPEAT PASS`. On STOP, retain the log and power off; do not retry
   commands in the stopped console.
3. If it passes, send `p`, then `f`, then `p` for the bus timing comparison.
   `c` restores default 2 us packet timing; `f` selects the 500 ns candidate.
4. Send `t` under the selected profile and require the complete suite PASS.
   Send uppercase `G` to copy/verify the fitted ROM into cached M5 RAM and
   boot it. Send `[BM]`, `[RS]`, the remaining UART output and elapsed time
   to the DiagROM menu. Lowercase `g` remains the physical-ROM baseline.

On a separate cold power-on, `t` directly checks the full cold path.
`p` is now independent: it verifies DMA is disabled and measures CPU reads
without initializing/starting the blitter or waiting for BBUSY. If `b`
stops, a separate boot with `p`, `f`, `p` can still supply bus timings.
`b`, `p`, `f`, `c` and `a` invalidate the full-test gate. No focused test
or initialization completion substitutes for the full PASS before `g/G`.

## What changed

Before enabling DMA, the one-time initializer verifies that DMA is off,
clears and checks the old completion IRQ, disables all blitter channels,
and sets area mode, masks, all four bounded Chip RAM pointers and modulos.
It then selects only source A, writes size 1 word by 1 row with DMA still
off, and enables master/blitter DMA. Destination D stays disabled. The
requested initialization job reads source `0004f000`; it does not request
Chip RAM writes. Completion requires a fresh IRQ and two idle reads with
the required DMA enables present. DMA is disabled again on success or
completion failure. Failure to clear DMA or IRQ stops before programming
the blitter. Stuck busy, missing completion or lost DMA stops without retry.

The Hardware Reference Manual describes independent channel enables and
the absence of memory cycles for disabled channels in
[Blitter DMA Channels](https://www.amigascene.nl/AmigaDevDocs/Hardware_Manual/Hardware_Manual_guide/node011B.html).
The inference being tested is that the cold BUSY state lacks a usable job
configuration: enabling DMA alone did not advance it. The manual does not
document this cold recovery sequence, and the logs do not prove that
inference. It must be established by the next hardware run.

This explicitly replaces unknown state before guest software runs. It is
not a live-OS blitter recovery routine: the normal requirement to wait
before changing registers of an active software-owned operation still
applies. Unlike v4, it does not intentionally resume an unknown operation
with unknown enabled destination/pointers. Pending hardware state during
the transition cannot be proven from host models; RAM preservation for
the real tests starts after initialization.

Later idle checks retain the bounded wait. The actual 4 KiB fill/copy and
guard comparisons, RAM patterns/restoration, ROM CRCs, interrupt and video
tests remain required. No failed real test is ignored or retried. The
GPIO transport, packet profiles, clock, CPU engines, exception handling,
MMU implementation, core assignments and CPLD firmware are unchanged
from v4. Its [ROM and speed options](bananapi_m5_v4.md) remain available.

## Build and verification

Use the existing tool/source cache and recipes:

```sh
python3 build-scripts/build_native_bus.py --release native-bus-v5
python3 -m unittest discover -s tests -p 'test_*.py' > build-m5/native-bus-v5/python-tests.txt 2>&1
python3 build-scripts/verify_native_bus.py --release native-bus-v5
python3 build-scripts/package_native_bus.py --release native-bus-v5
```

New host regressions check initial idle/busy, DMA-off programming with D
disabled, one bounded start, valid source pointers, fresh completion,
false-idle confirmation, stuck busy, missing IRQ, lost DMA, stale IRQ,
failed DMA disable and invalid source addresses. Existing transport,
completion, sanitizer, ABI, vector-layout and Raspberry Pi checks remain.
Packaging retains the v4 timeout evidence with exact source and hashes.
