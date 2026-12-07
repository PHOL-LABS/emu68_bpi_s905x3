# M5 native bus v7: inline GPIO with no fixed waits

Checkpoint `3a2059de9cbf1897d72a38bcffa7bd0046c0c640` preserves the state
before this rewrite. Previous v4/v5/v6 release images remain unchanged.
This work is AI-assisted. The user supplied an installed A2000 v7 PASS
on 2026-12-07; the release-time manifest retains its original pending status.

## Measured v7 result

Build `939f1b00651f15882e12da4d0e0abe5c20d03c23` completed cold A-only
initialization, 16 repeated blits and the full native suite in the supplied
capture. The user reports everything works. Physical ROM4096 reads took
9238us, ChipRAM4096 reads9279us and DMACONR1024 reads2319us. The previous
500ns profile took83061us for ROM4096: approximately9 times the physical
read throughput in these captures, not a CPU benchmark score.

The512KiB ROM copy took591264us and mapped CRC9400us. Evidence is retained
under `releases/m5-native-bus-v7/`. No SysInfo score, demo compatibility
result or repeated cold-boot count has been supplied.

The native M5 path now uses constant MMIO addresses and forced-inline
packet, selector, direction, sample and transaction helpers. Host tests
substitute GPIO callbacks only in the model. Production transactions do
not use the old function-pointer IO interface. No bus structure is passed
by value. Byte replication uses an OR and shift; generated assembly is
checked for multiplication and stack access in raw byte read/write entry
points.

All fixed packet, RD and post-TXN waits are removed. A WR pulse is one
high store followed by one low store, matching the short Raspberry Pi
GPIO sequence. Actual pin pulse widths depend on the M5 GPIO fabric and
must be measured; zero inserted delay does not mean a measured few-ns
pulse. The existing nominal 200 MHz clock route and CPLD firmware are
unchanged.

Per-write GPIO readback, periodic audits, timer reads, operation counters
and failure-result branches are compiled out by default. Latches and
data direction are cached, and bit packing uses constant shifts/masks.
Cross-bank DMB ordering remains at protocol boundaries; per-access DSB
instructions are removed. Direction changes and the TXN completion loop
remain necessary protocol operations. The default TXN loop is unbounded,
as in the Raspberry Pi implementation: a hardware fault can hang or
produce incorrect data without a transport error message.

Build options, using the existing CMake/toolchain:

| Option | Default | Effect |
| --- | --- | --- |
| `M5_BUS_CHECKS` | `OFF` | `ON` adds data pin, TXN state and result checks, plus a 65536-poll timeout. |
| `M5_BUS_STATS` | `OFF` | `ON` counts GPIO reads/writes and transactions, adding memory operations. |
| `M5_BUS_STROBE_WRITES` | `1` | `3` uses three high stores/two low stores for a longer RPi-style WR pulse. |

The legacy checked/timed implementation remains in `m5_classic_bus.c`
for reference, verified startup, explicit pre-boot audits and cleanup;
native callers select the inline implementation in `m5_bus_native.h`.
The legacy guards/checks are identified in comments beside their native
replacements. The `m5BusRequire` wrapper becomes an inline no-op on the
result by default, while the bus operation itself is still evaluated.

Raw bus reads/writes are specialized independently of guest write-side
instruction-cache invalidation. The latter remains required for
self-modifying 68k code. The optional existing blitter-wait setting also
remains functional. These guest-side services may still call other
functions; they are outside the GPIO packet implementation.

Cold A-only blitter initialization, tests of real Amiga hardware, the
full-test boot gate, ROM shadow, CPU engines, exception decoder, EL1
memory mapping and existing core roles are retained. The transport's
unchecked default does not disable test comparisons or the explicit GPIO
audit at full PASS/runtime entry. No CPLD programming is performed.

## First hardware run

Flash `build-m5/native-bus-v7/emu68-bananapi-m5-native-bus-v7.img` with
Win32DiskImager, using the existing installed direct-header setup. No
wiring change or manual reset jumper is requested.

1. Capture the startup log and `p` benchmark. It reports elapsed time and
   checksums; GPIO counters are explicitly disabled in the default build.
2. Run `b` for 16 blits and scratch restoration, then `t` for the complete
   ROM/RAM/bus/DMA/IPL/CIA/video/reset suite. Confirm the video colors.
3. After complete `NATIVE TESTS PASS`, use `G` for cached-ROM DiagROM
   execution. Use `g` on a separate full-test run for physical-ROM timing.

`p` and `b` invalidate the full-test gate. There are no runtime `f/c/o/v`
timing or latch profiles in v7. Capture logs on failure; a stalled TXN
can prevent further UART commands. Previous images remain available for
comparison. No v7 hardware speedup or timing margin is claimed yet.

## Reproduction and verification

Use the existing WSL environment and provisioned tools:

```sh
python3 build-scripts/build_native_bus.py --release native-bus-v7
python3 build-scripts/verify_native_bus.py --release native-bus-v7
python3 -m unittest discover -s tests -p 'test_*.py' > build-m5/native-bus-v7/python-tests.txt 2>&1
python3 build-scripts/package_native_bus.py --release native-bus-v7
```

Verification runs all eight checks/stats/strobe combinations normally and
with address/undefined-behavior sanitizers. The independent GPIO/CPLD
model exercises byte values, lanes, widths, odd addresses, 24-bit wrap,
IPL and cleanup; checked configurations also exercise faults/timeouts.
Assembly checks inspect the actual linked raw hot entry points for
calls, DSB/counter access and byte-path stack/multiply operations, while
preserving all fixed guest registers. Existing regression checks cover
vector layout, supported paired access opcodes, unchanged CPU/MMU/core
sources and Raspberry Pi shared object code. Packaging verifies the FAT,
extracted files, boot script, archived sources and image hashes. These
checks do not simulate electrical timing or replace the hardware run.

Wider/odd-access entry points can still spill a small number of values
under the fixed guest-register ABI. The byte entry points have no stack
accesses. This release does not claim that every guest-facing wrapper is
stack-free.
