# M5 native classic PiStorm: installed-machine validation and first ROM boot

Next build: [v7 native inline transport](bananapi_m5_v7.md), with zero fixed transaction waits and checks compiled out by default.
The supplied v5 run passed initialization, full tests and ROM mapping; execution is still slow.
The v2/v3 records below remain the successful baseline.

This experimental target adds an M5 implementation of the existing classic
PiStorm bus interface. It uses the fitted Amiga ROM, real chip RAM, CIAs,
Paula and Agnus. The EPM240 firmware and its protocol remain unchanged.
It is the next stage after the installed DiagROM read/two-byte RAM probe.
The v1 hardware run passed full ROM, address-line, RAM-pattern and direct
bus-width tests, then stopped at an unsupported SIMD store in the test
itself. The corrected **v2 has now completed the hardware suite on a fresh
boot**; the user also reports further passes. One earlier v2 blitter fill
failure remains unexplained. The user now reports DiagROM reaching its
menu on the A2000, with very slow execution and a reproducible cold-start
blitter-state issue. See [current hardware results](bananapi_m5_hardware_results.md)
for the latest evidence and remaining limits.

## Image and procedure

Current release directory: `build-m5/native-bus-v2/`.
Write `emu68-bananapi-m5-native-bus-v2.img` with Win32DiskImager to the SD card,
as for the previous images. The raw image is 128 MiB; `.img.gz` is its
compressed equivalent and must be decompressed for Win32DiskImager.
No image construction command writes a physical device or eMMC.
An optional `build-m5/native-bus-v3/emu68-bananapi-m5-native-bus-v3.img`
adds blitter diagnostics/repetition if the intermittent failure returns;
the user has since supplied v3 cold-start failures and reported repeat-test
passes after restart. A passing v2 run need not be
replaced to attempt `g` under the conditions below.

Use the already tested direct, matching-number 40-pin M5/PiStorm2K
connection in the A2000. The original 68000 must remain removed. Keep
the dedicated M5 debug UART connected at 115200 baud, 8N1. Power wiring
remains the user's arrangement. No manual reset jumper is required.
Connect a display to the **Amiga RGB/composite output** for the color test
and DiagROM. M5 HDMI/RTG is not implemented.

1. Boot and capture the entire UART log. The boot script announces
   `NATIVE CLASSIC v1 - INSTALLED A2000`. The kernel should discover the
   GIC through `f2c01000`/`f2c02000`, assert CPLD STATUS=0, and reach
   `[NB] Console v2; paired128 test; ...`, then `[NB] READY (t/g/a/r/h)`.
   It does not execute the fitted ROM yet. The boot-script banner remains
   `NATIVE CLASSIC v1`; use Console v2 to distinguish the corrected kernel.
2. Send `t` once. The suite releases reset under firmware control and
   tests the real hardware. Allow several minutes; ROM offsets and each
   RAM pattern print progress. Do not send further commands while it runs.
3. Require the complete `[NB] NATIVE TESTS PASS` line and return to READY.
   Also confirm the brief red, green, blue, white, black sequence on the
   Amiga display. UART completion alone does not confirm visible colors.
4. With those checks successful, send `g` to try the fitted DiagROM on the
   **same SD image**. Firmware pulses reset, restores ROM overlay, then
   starts the existing 68k runtime. Expect the usual `[JIT]` context and
   `Let it go...`; DiagROM should then drive the Amiga screen. This first
   execution is a hardware experiment, not an already established result.
5. Send the full capture and describe the screen, including a failure or
   last progress line if applicable. After a successful DiagROM boot,
   testing a known Kickstart ROM is the next stage.

For optional v3, look for `Console v3; blitter completion audit`. Its `b`
command saves the scratch region, runs eight fill/copy rounds (16 blits),
restores/readbacks RAM and asserts reset. Save every `[BD]` audit line,
including on failure. `b` invalidates the previous full-suite PASS and does
not unlock `g`; run full `t` afterward if proceeding with that image.

Commands before ROM execution:

| Key | Action |
| --- | --- |
| `t` | Run the full hardware suite; enables `g` only on complete success. |
| `b` (v3) | Focused eight-round blitter test, save/restore RAM; does not unlock `g`. |
| `g` | Boot the fitted ROM after PASS; refused before PASS. |
| `r` | Print classic status, raw inputs and completed transaction count. |
| `a` | Assert reset; invalidates the previous PASS and boot permission. |
| `h` | Print help. |

There is no automatic transition to ROM execution. After `g`, UART belongs
to the runtime and this pre-boot command console is no longer active.
Restarting the M5 returns to the console and requires another full test.

On FAIL or STOP, save the log and power off before retrying. Cleanup makes
a finite attempt to assert STATUS=0, release GPIOs and stop PICLK; it
cannot promise to abort an already stalled CPLD bus cycle. A failed RAM
test can leave scratch memory modified. A power cycle is the recovery.

## Tests in this image

| Stage | Checks |
| --- | --- |
| Setup | Clock register guards; JTAG remains input; idle data; reset assertion feedback; no pending TXN. |
| ROM | Two complete 512 KiB reads and CRC32 comparison, reference CRC, byte lanes, low reset-vector aliases, aligned ROM entry PC. |
| Address lines | Distinct words for A1–A18 plus `0x7fffe`; original values restored and read back. |
| Chip RAM | Save 64 KiB at `0x40000–0x4ffff`; six full write/read patterns, including address-derived data and complement. |
| Widths | 8/16/32/64/128-bit accesses, odd and boundary-crossing addresses, explicit byte order, walking ones/zeros and UDS/LDS preservation. |
| Runtime bus path | Actual AArch64 scalar loads/stores and 128-bit integer STP/LDP pairs through the existing EL1 data-abort decoder, including odd 32-bit loads. |
| DMA | Real Agnus 4 KiB constant fill and A-to-D copy; completion and CPU-visible results. |
| Restore | Entire saved 64 KiB restored and read back after successful memory/DMA tests. |
| IPL | Paula software requests for levels 1–6, enable/request readback, CPLD status level and IPL_ZERO assert/clear agreement. |
| CIA | CIAA Timer A and CIAB Timer B one-shot interrupts, acknowledgement, VPA transaction completion, levels 2 and 6. |
| Video | Changing real beam counter and five COLOR00 writes; visible result requires user observation. |
| Finish | Assert STATUS=0 and check reset assertion feedback before READY. |

The suite changes real CIA/custom-chip state and temporarily releases
reset. It is intended for this pre-boot machine, with no operating system
running. RAM is restored on success; custom-chip/CIA state is reset before
the fitted ROM starts. Assertion feedback is not a measurement of socket
/RESET or /HALT voltage or waveform. No new physical timing measurements
are claimed. IPL checks here do not establish guest interrupt delivery;
that is exercised when the ROM executes.

## ROM identity and interpreter selection

The default reference is the user's `diagrom_16bit.bin`: 524288 bytes,
SHA256 `d5d5b6b19e22dd8594783676d100319dd2fc6451ac186ebd79cba08d3e231bd6`.
After swapping each programmer-file word, it identifies as DiagROM V1.2.1,
16-Jul-20, and has CRC32 **850209CD** in Amiga bus byte order. The image
contains the reference checksum, not the ROM binary. Its unusual initial
SP `11144EF9` is intentional DiagROM content; the suite checks the PC,
not whether the SP resembles RAM.

The default CPU engine after `g` is JIT. For the interpreter, interrupt
U-Boot and use these volatile settings (no `saveenv`):

```text
setenv emu68_mode interpreter
run bootcmd
```

The `t` suite is native pre-boot code and is independent of that choice.
Repeat `t`, then `g`, to test interpreter ROM execution. To return to JIT,
clear `emu68_mode` before `run bootcmd`, or power cycle without saving it.

For a different fitted 512 KiB ROM, compute its CRC32 in Amiga bus byte
order and supply it at the U-Boot prompt before booting, for example:

```text
setenv emu68_rom_crc 0x12345678
run bootcmd
```

Replace the example with the actual checksum. A value of `0` explicitly
disables the known-reference comparison; full-read stability, vector and
all other tests still apply. The image does not load a PC ROM file or
provide ROM selection. Other ROM sizes/layouts require adapting the
reference test before claiming coverage.

## Implementation boundaries

`TARGET=bananapi-m5`, `VARIANT=pistorm-classic` selects the native backend.
`VARIANT=none` retains the earlier isolated payload target. Shared CPU
instruction translation is reused. The narrow M5-specific changes are the
classic interrupt-status read, omission of Raspberry Pi display-reset
calls, and omission of the VideoCore low-memory mapping.

M5 peripheral physical addresses `0xff000000–0xffffffff` are mapped at
`0xf2000000–0xf2ffffff`, including UART and GIC. This avoids occupying the
guest's high Zorro address region. Low Amiga addresses remain unmapped in
ARM page tables and reach the physical bus through the existing fault
decoder. Initrd ROM copying, VideoCore memory and fast-page-zero are
rejected for this target because their legacy backing would use firmware
reserved physical RAM. The first-boot allocator window is unchanged.

The bus implementation retains the classic DATA/ADDR_LO/ADDR_HI/STATUS
protocol and nominal 200 MHz MCLK1 clock. It checks TXN assertion and
completion with bounded waits and does not retry failed transactions.
The clock frequency/pad waveform and timing margins still need suitable
measurement; a programmed divider is not a frequency measurement.

Core roles remain CPU0 for the 68k runtime, CPU2 for existing housekeeping,
CPU1 reserved for asynchronous debugging (parked until that facility is
ported), and CPU3 for PowerPC (disabled here). The housekeeper observes
IPL/reset inputs without touching the multiplexed data bus. External
reset requests a firmware PSCI system restart; that behavior also awaits
new-image hardware validation. No new EL2 handler, guest control channel,
ARM device emulation, or CPLD programmer is added.

This target has no injected Raspberry Pi boot drivers or Fast RAM board.
M5 SD, HDMI RTG and other AmigaOS drivers remain future pure 68k work.
An existing Pi4 Workbench SD setup cannot be assumed to boot unchanged.
The immediate goal is physical ROM execution and the native Amiga screen.
Firmware asserts reset once the bus backend initializes; it cannot
guarantee reset during the preceding vendor firmware/U-Boot interval.

## Construction and validation

Use the existing toolchain and header preparation described in the
[first-boot guide](bananapi_m5.md). No new build dependencies are added.

```sh
cmake -S . -B build-m5/native-build -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=toolchains/aarch64-linux-gnu.cmake \
  -DTARGET=bananapi-m5 -DVARIANT=pistorm-classic
cmake --build build-m5/native-build
python3 build-scripts/make_m5_image.py --native-bus \
  --kernel build-m5/native-build/Emu68.img \
  --dtb build-m5/native-build/emu68-bananapi-m5.dtb \
  --bootloader build-m5/straight-header/u-boot.bin.sd.bin \
  --output build-m5/emu68-bananapi-m5-native-new.img
```

The release includes source archive, build/verification/packaging recipes,
provenance, hashes, host logs and prior hardware evidence. The existing
signed M5 U-Boot/FIP is reused unchanged; its source/licenses are retained
in `build-m5/release/`. The FAT contains only kernel, DTB, boot commands,
boot script, README and hashes. No HUNK payload or ROM binary is needed.

Actual host validation for this release:

- 137 Python tests passed, including native-image profile checks and old
  image/payload regressions.
- The production transport passed a separate GPIO/CPLD model, normally
  and with address/undefined-behavior sanitizers; CPU-identity regression
  also passed.
- V3's completion guard passes normal and sanitized host cases for stale
  interrupt feedback, fast completion, timeout, lost DMA enables, a false
  idle sample and busy-to-idle completion. These are control-flow tests,
  not measurements of an Agnus or a claim that the intermittent cause is fixed.
- Native AArch64 big-endian build passed. Disassembly confirms the new
  transport preserves the existing reserved guest registers; all 16
  exception-vector entry offsets remain unchanged.
- V2 disassembly checks the actual pair-store/load test opcodes against
  the existing decoder masks and confirms no Q memory instruction in
  either test helper. The exception-decoder source is unchanged from v1.
- Raspberry Pi classic `.text` is byte-identical between original and
  updated builds of the three changed shared C units.
- Image FAT, independent file extraction, boot-script CRC/syntax, source
  hashes and compressed-image round trip are verified during packaging.

Prior physical validation is separate: one unique installed JIT capture
and one interpreter capture matched 23 DiagROM sample words twice and
passed a two-byte RAM/byte-lane restore test using the older payload
image. Those results do not validate this new kernel, full-ROM CRC,
expanded tests, ROM execution, or an AmigaOS boot. AI assistance was used
for the M5 adaptation, tests and packaging; a contributor must review the
code and report actual M5/classic PiStorm2K hardware results before a PR.

## Native v1 failure and v2 correction

The user supplied a capture ending at `STR Q0, [X22]` (`3d8002c0`), with
FAR `0x40120`, during the additional 128-bit fault-path probe. The user
reports the same result on two attempts; one excerpt is retained as
evidence. The preceding full-ROM test, sparse A1–A18 checks, all six 64 KiB
RAM patterns and direct 8/16/32/64/128-bit width checks passed in that
excerpt. Scalar/odd fault-path checks are inferred to have completed
because they precede the failing instruction; v1 did not print their own
completion marker. RAM restoration, DMA, IPL/CIA, video, the final reset
check and ROM execution were not reached.

The existing data-abort decoder handles integer STP/LDP pairs but not
arbitrary SIMD Q-register STR/LDR instructions. V1's test incorrectly
assumed both forms were supported. V2 replaces that invalid probe with
explicit integer pairs, checks their byte order independently, and adds
separate scalar/odd and paired-access progress markers. The shared fault
decoder, CPU engines, bus transport, clock setup and CPLD firmware are
unchanged. This corrects the test; it does not claim support for Q-register
loads/stores to unmapped Amiga bus memory.

The previous v1 image/source/provenance remain in `build-m5/native-bus/`.
Reproduce the v2 release with the existing workspace recipes, passing
`--release native-bus-v2` to `build_native_bus.py`, `verify_native_bus.py`
and `package_native_bus.py` in `build-scripts/`. These helper recipes use the
workspace's already provisioned WSL tools and earlier source snapshots;
the standalone CMake/image commands above remain the portable procedure.

## Native v2 observations and optional v3 diagnostics

On 2026-12-07 the user supplied one v2 failure excerpt: after all ROM/RAM
and scalar/paired fault-path tests passed, the first 4 KiB constant fill
read `08C6` at `0x44000` instead of `FFFF`. `08C6` equals the previous RAM
pattern's value at that location, indicating the first destination word
was unchanged. That excerpt does not establish whether the cause was
completion feedback, register programming, bus timing, or hardware state.

The next supplied PASS tail and a subsequent full fresh-boot capture show
both 4 KiB DMA operations, complete RAM restoration, Paula IPL1–6, both
CIA timers, video-register writes and final reset feedback passing. The
full capture identifies build `8d8dfa32ef43502a6671847b212658c17790252d`.
The user reports additional fresh passes; their exact count is not known.
Visible colors were requested but not confirmed in these text captures.
Guest ROM execution and guest interrupt delivery remain untested here.

V3 keeps the same transport/clock/CPU/exception implementation and adds
pre-boot diagnostics: readable DMA enable/disable checks, verified BLIT
request clear before launch, a dummy custom access, a second idle/request
confirmation before disabling DMA, destination sentinels/guards and
readback dumps with a mismatch count. It retains full destination comparison
and the full-test boot gate; failures are not retried automatically.
These are diagnostic improvements, not proof of the intermittent cause.

The dummy-access treatment follows Commodore's
[Blitter Done Flag](https://www.amigascene.nl/AmigaDevDocs/Hardware_Manual/Hardware_Manual_guide/node0123.html)
guidance for older busy-flag behavior. Pointer/size/channel setup was
checked against the same manual's
[DMA Channels](https://www.amigascene.nl/AmigaDevDocs/Hardware_Manual/Hardware_Manual_guide/node011B.html)
and [BLTCON0/1 register description](https://www.amigascene.nl/AmigaDevDocs/Hardware_Manual/Hardware_Manual_guide/node001A.html).
The programmed v2 constants agree with those descriptions; no consistent
wrong-pointer or minterm explanation has been established from the logs.

For v3 recipes use `--release native-bus-v3`. Earlier release directories
and their source/provenance remain unchanged.

The checked-in helper recipes are preserved under `build-scripts/`;
earlier copies in the ignored `build-m5/` tree belong to the existing
local release workflow. The archived release evidence describes its
packaging-time validation; newer hardware reports are recorded separately.
