# M5 v4: cold-start initialization and ROM execution speed

**Hardware update:** v4 stops at its initial busy drain on `b`, `p`, `f`
then `p`, and `t`: `initial=4000 final=4240 polls=10000 timeout=1`.
The 500 ns selection itself returns READY; the subsequent initialization
fails at either timing profile. No v4 benchmark or guest boot is verified.
Use the [v5 replacement](bananapi_m5_v5.md) for the next run. The procedure
below describes the superseded v4 experiment, not a successful cold fix.

This build follows checkpoint `92d3df8` and the user's successful but slow
DiagROM menu boot on the A2000. It addresses a concrete startup precondition
and adds performance work without changing the existing CPU engines,
exception decoder, CPLD firmware or nominal clock. The default packet guard
remains 2 us; an optional 500 ns profile permits hardware speed testing.
**V4 has not yet been validated on hardware.** No maximum-speed or measured
speedup claim is made.

## Image and next hardware run

Image: `build-m5/native-bus-v4/emu68-bananapi-m5-native-bus-v4.img` (128 MiB
raw, suitable for Win32DiskImager). Keep the existing installed direct
header setup and original 68000 removed. Use the M5 debug UART and real
Amiga video output; no manual reset jumper is required.

1. Flash v4 and start with a genuine cold power-on. Require
   `Console v4; initial-idle/ROM-shadow`.
2. Send `b` first. Retain the `INITIAL IDLE` audit and every `[BD]` result.
   Require all eight fill/copy rounds, RAM restoration and `REPEAT PASS`.
3. Send `p` to record physical bus-read costs. Retain all `[BM]` lines.
4. Optionally send `f`, then `p` again to compare the 500 ns packet profile.
   `c` restores the default 2 us profile. Send `t` under the selected profile
   and require the complete hardware-suite PASS and screen test.
5. Send uppercase **`G`** for the faster ROM path. It copies the fitted
   512 KiB ROM into reserved M5 RAM, verifies it against the CRC from `t`,
   maps only `F80000–FFFFFF` read-only/cacheable, then verifies the mapped
   CRC and first/last translations before starting the existing CPU engine.
   Retain `[RS]` lines and report elapsed time from `Let it go...` to the
   DiagROM menu. Copy time is a separate one-time cost.

On a separate cold power-on, run `t` directly as another startup check.
Lowercase `g` retains physical-ROM execution for a baseline comparison;
run full `t` before either boot command. `b`, `p`, `f`, `c` and `a` invalidate the
boot gate. Neither a focused test nor a benchmark substitutes for `t`.
The engine defaults to JIT; the existing U-Boot `emu68_mode=interpreter`
selection remains available for a separate engine comparison.

On FAIL/STOP, retain the log and power off before retrying. No failed test
is automatically retried or bypassed. Test scratch can remain changed.

## Cold-start correction

Both v3 cold-failure logs begin with DMACONR BUSY already set (`4000`)
before the test programs the blitter. DMA enables subsequently read back
correctly, completion is observed, but all 2048 destination words retain
their sentinels. The tests had omitted the idle precondition.

V4 checks the inherited state before saving RAM and before programming any
blitter control/pointer/size registers. It disables other DMA/interrupts,
and if BUSY is set, enables only DMA master/blitter to let the inherited
operation finish. It requires two idle reads, disables DMA again and
acknowledges inherited completion. A bounded poll limit stops on failure;
no new blit is programmed in that failure path. The same initialization
runs after the final reset pulse before either ROM boot mode.

Letting an inherited operation finish can change **other Amiga Chip RAM**
before the test snapshot. This is a pre-boot initialization operation with
no OS running, not a save/restore test of the inherited blit's unknown
destination. It never uses Amiga DMA to access M5 firmware/kernel RAM.

This follows Commodore's requirement to wait for
[blitter idle before programming its registers](https://www.amigascene.nl/AmigaDevDocs/Hardware_Manual/Hardware_Manual_guide/node012D.html).
It corrects the observed missing precondition; a cold hardware run must
still establish that it resolves the reported failure.

## Performance changes and limits

GPIO updates still read the actual register. If its value already matches
the requested level/latch state, v4 skips a redundant write and verification
read. Changed values remain written/read back. This applies to plain RW
level registers, not command/FIFO operations. Packet setup and WR high/low
default to 2 us. `f` selects a 500 ns candidate for those three guards only;
read settling and post-TXN bus release remain 2 us. The fast guard uses the
hardware counter with a finite poll bound, including a frozen-counter stop.
TXN checks and transaction timeout handling are retained. The host
model verifies that a repeated STATUS0 uses eight MMIO writes while all
data-lane/ordering/fault invariants still hold. This is an operation count,
not a physical throughput measurement. Both profiles pass the host model;
the 500 ns profile still requires testing on the fitted hardware.

Uppercase `G` avoids physical-bus trips and EL1 data aborts for reads in
the high ROM window. The backing is a 512 KiB page-aligned static kernel
reservation, checked page-by-page for physical contiguity and confinement
to the allowed M5 RAM window. No copy is written into low firmware RAM.
The CPU instruction engines, low ROM overlay, Chip RAM and custom-chip
access paths are unchanged. Only a fitted 512 KiB ROM is covered; extended
ROM layouts require further work. No ROM file is included in the image.

The low overlay stays physical, even under `G`. Real Chip RAM and custom
registers still incur physical transactions using the selected profile. No M5 Fast RAM
board, M5 SD driver, HDMI RTG or clock overclock is added. Further bus pulse
tuning needs measurements and repeated data/DMA checks on the actual
board; v4 supplies timing evidence for that next iteration. Reaching a
hardware limit cannot be established from a compiled image or host model.

`p` reports counter frequency, physical ROM/Chip RAM/custom read durations,
transaction counts and checksums. It changes reset/CIA state during setup,
and the inherited-blit drain can modify Chip RAM as described above; the
benchmark loop itself only reads. `[RS]` separately reports copy duration
and mapped CRC duration. These numbers include their loops/checksum work;
they are not 68k instruction benchmarks.

## Construction and validation

Use the existing native M5 CMake target described in
[the native guide](bananapi_m5_native_bus.md). Existing local workspace
recipes are now versioned under `build-scripts/`:

```sh
python3 build-scripts/build_native_bus.py --release native-bus-v4
python3 -m unittest discover -s tests -p 'test_*.py' > build-m5/native-bus-v4/python-tests.txt 2>&1
python3 build-scripts/verify_native_bus.py --release native-bus-v4
python3 build-scripts/package_native_bus.py --release native-bus-v4
```

The recipes retain previous images and require the existing workspace
tool/source cache. The guides' standalone CMake and image commands are the
portable build path. Source archive, provenance and host logs accompany
the v4 image. Previous hardware observations are recorded separately in
[the v3 hardware checkpoint](bananapi_m5_hardware_results.md).

Host validation covers inherited idle/busy/timeout/false-idle states with
no premature register programming, fresh completion handling, the GPIO
transport and its fixed-register ABI, vector layout, BSS backing alignment,
and Raspberry Pi object-code preservation. Runtime guards verify actual
ROM copy/mapping CRCs and physical translations on the board. None of
those runtime hardware checks are claimed to have passed until captured.
