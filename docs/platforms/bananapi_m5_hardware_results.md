# Banana Pi M5 / classic PiStorm2K hardware checkpoint

Recorded on 2026-12-07 from user-supplied UART captures and screen reports.
This checkpoint precedes further cold-start fixes or performance changes.
AI assistance was used for the board port, diagnostics, tests and documentation.

## Setup and release

- Banana Pi BPI-M5, bare metal at EL1, existing Emu68 core roles.
- Custom classic PiStorm2K with EPM240, existing "longer hold" firmware;
  exact fitted firmware binary/version unknown and not changed.
- Matching-number direct 40-pin connection, installed in Amiga 2000;
  original 68000 removed. Power arrangements are user-managed.
- Dedicated M5 UART; screen output is from the real Amiga video hardware.
- Current diagnostic image: `build-m5/native-bus-v3/emu68-bananapi-m5-native-bus-v3.img`.
- V3 build ID: `5142dadee985460b304cd9318f9a13f4b311ee48`.
- Raw image size: 134217728 bytes; SHA256
  `bd76afed591dd7da0eeac6fb00851682390b388edbe41e4c541f757aa7953e5b`.

The latest cold-start excerpts identify Console v3 but omit their build-ID
lines; association with this release follows the test sequence. The
[packaging provenance and host-check records](releases/m5-native-bus-v3/)
are preserved separately. Their `new_profile_hardware_tested: false`
field describes the state at packaging time, before the newer reports.
Generated images, tool caches and source archives remain outside Git.

## Established observations

Earlier isolated payloads passed CPU flags, integer, memory, exceptions,
FPU and code-cache checks in JIT and interpreter modes. Installed native
captures subsequently show:

- Two complete 512 KiB DiagROM reads with CRC32 `850209CD`, correct byte
  lanes and low reset-vector aliases.
- Sparse RAM address checks, six full 64 KiB patterns, direct bus widths
  through 128 bits, odd/boundary accesses, walking bits and UDS/LDS.
- Scalar/odd and integer-paired 128-bit EL1 data-abort paths.
- Both real 4 KiB blitter operations and full RAM restoration on successful
  runs; Paula IPL1–6, IPL_ZERO and CIA timer/VPA checks also pass.
- Beam-counter movement, COLOR00 writes and final reset feedback. The user
  additionally reports a fully filled screen after successful tests.

The user now reports that `g` starts the fitted DiagROM and reaches its
menu on the A2000. It reports processor 68040, 1024k Chip memory and a
bare "512" in the Fast-memory display. The units/meaning of that last
value are not established. No M5 Fast RAM board is advertised by this
native target. The menu takes approximately one minute to appear and
diagnostic tests run very slowly; these are user estimates, not measured
benchmarks. No guest-runtime UART capture or screenshot accompanies this
report, so CPU mode during this specific boot is not independently verified.

## Reproducible cold-start blitter failure

The user reports a failure on the first cold start with both full `t`
and focused `b`. After restart, `b` and subsequent tests pass. The exact
number and power/reset sequence of passing runs are not established.
The same relevant audit values occur in both supplied failure excerpts:

```text
[BD] operation=0 DMA disabled=4000; source=00042000 destination=00044000
[BD] DMA enabled=4240; CON0=01ff CON1=0000 SIZE=1020
[BD] completion error=0 polls=9 busy_seen=1 IRQbefore=0020 IRQclear=0020 DMA=2240 IRQ=0060
[BD] operation=0 mismatched_words=2048/2048 first=00044000
[BD] DMACONR=2000 INTREQR=0060 INTENAR=0000
[BD] offset=0000 source=1739 destination=1357
[BD] destination tail=14a9 14a8; guards=a55a 5aa5
[NB] FAIL blitter DMA result address=00044000 expected=000000000000ffff actual=0000000000001357
```

All 2048 destination words retain the CPU-written sentinels. Both guards
remain intact. DMA-enable readback succeeds and fresh completion feedback
is observed, but the result is wrong. The initial `4000` has BUSY already
set before the test programs its blitter registers; the final `2000`
has the blitter zero-result flag set. This exposes an omitted idle-state
precondition in the test. It does not by itself prove the full root cause.
V3 does not first drain/check an inherited busy operation before changing
blitter registers. A bounded idle-initialization correction remains to be
implemented and tested; no retry or result bypass is in this checkpoint.

## Limits and next work

The production GPIO transport remains deliberately conservative: 2 us
setup/strobe/settle guards, register readbacks and barriers. Physical ROM,
Chip RAM and custom-register transactions use this path; the M5 does not
yet provide an injected Fast RAM board. These are concrete performance
limitations, but their contribution to the observed minute-long startup
has not been measured. No timing reduction, new ROM shadow or Fast RAM
mapping has been implemented in this checkpoint.

Next work is to establish a bounded idle blitter state before register
programming, measure bus costs, and evaluate performance improvements
while preserving the existing CPU engines/protocol. Cold-start stability,
physical timing margins, quantitative speed, guest interrupt delivery,
Kickstart/AmigaOS boot, M5 SD drivers and HDMI RTG remain incomplete or
unverified. Reaching the DiagROM menu is not an AmigaOS compatibility claim.

Actual host checks for the preserved v3 release: 137 Python tests, normal
and sanitized production-transport/completion-guard models, fixed-register
ABI disassembly, unchanged vector offsets, and byte-identical Raspberry Pi
code for the three modified shared units. Packaging checks include FAT,
independent extraction, boot-script CRC/syntax, source hashes and gzip.
