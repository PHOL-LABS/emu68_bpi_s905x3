# Banana Pi M5: isolated MCLK1 scope test

This image tests a second hardware clock route on physical header pin 7
(GPIOX5). The earlier PWM_C v2 image produced the user-reported 1 and
2 MHz outputs and stopped on `s`. MCLK1 v1 produced no waveform on the
same setup. Revision 2 corrected the pad controls but stopped at its
CLK81-enable check in both engines; native U-Boot also could not latch
that bit. Revision 3 keeps CLK81 read-only and tests the separate master
and pad clock path. The user reports working 1/2/10 MHz output in JIT
mode and the capture includes stop. This bounded clock test has passed.
It is the next step toward a possible CPLD clock;
it does not enable PiStorm transactions or establish Amiga compatibility.

## Connections and image

Keep the present bridge arrangement. PiStorm remains outside the Amiga.
Physical contacts **7 (PICLK), 26 (WR), 31 (RD), 37 (TCK) stay open**.
The 1 kOhm input links on 13, 18, 22 and 29 may remain. Power is
user-managed; this test does not change the previous rail arrangements.

Flash `build-m5/mclk-probe-v3/emu68-bananapi-m5-pin7-mclk-scope-v3.img` with
Win32DiskImager. This is a raw 128 MiB disk image; select the SD card's
drive letter and write it. Kernel, DTB and signed U-Boot are reused from
the tested releases. Only the ordinary 68k test payload/profile changes.

Probe **M5-side physical pin 7** relative to **M5 GND, physical pin 6**.
Use a compensated 10x, high-impedance probe and a short ground connection;
do not use a 50-ohm termination. The PiStorm-side pin 7 remains isolated.
Keep UART at 115200 baud, 8N1, without flow control.

## Test sequence

The clock starts OFF. Capture the full startup UART log, including all
`[MC]` audit words. Expected progress includes:

```text
[MC] Pin7 MCLK1 scope probe v3; PICLK/WR/RD/TCK OPEN
[MC] Enabling audio APB gate and releasing audio reset
[MC] CLK81_EN audit-only; inherited MCLK_F=...
[MC] Clock OFF at boot; input baseline ready (JIT)
...
[SH] READY (r/t/h)
```

Send each command separately and observe the scope before advancing:

| Command | Action | Record |
| --- | --- | --- |
| `r` | Read clock/pad registers | Complete UART response |
| `1` | MCLK1 /400, nominal 1 MHz | Frequency, duty, LOW and HIGH levels |
| `r` | Read active configuration | Complete UART response |
| `s` | Detach pin 7, gate pad1 and master F off | Confirm waveform stops |
| `2` | MCLK1 /200, nominal 2 MHz | Frequency, duty and levels |
| `s` | Stop and release | Confirm waveform stops |
| `3` | MCLK1 /40, nominal 10 MHz | Frequency and approximate duty/levels |
| `r` | Read active configuration | Complete UART response |
| `s` | Stop and release | Confirm waveform stops |

The nominal rates assume the existing FCLK_DIV5 parent is 400 MHz.
`PROGRAMMED` means masked register readbacks matched; it is not a
waveform PASS. Send the measurements and UART log even if the measured
rates differ. The fixed-PLL audit words let us check the running parent
configuration. If the first command produces no waveform, use `r` then
`s` and report those responses before continuing.

The 25 MHz scope can inspect these low-frequency selections; its bandwidth
limits interpretation of the 10 MHz waveform's edges, peaks and duty.
This test cannot validate a 100/200 MHz clock. There is no high-frequency
command in this image. `h` prints help; `t` retains the earlier TMS weak
bias input test and does not start the clock.

After the JIT run, repeat in interpreter mode if practical:

```text
setenv emu68_mode interpreter
run bootcmd
```

Interrupt U-Boot's autoboot to enter these commands. Do not save the
environment. If startup stalls, send the last UART line; do not attach
PICLK to try to resolve it. A detected readback failure reports stage,
register, expected, observed and mask, then attempts input/clock-off
cleanup. An unlocked/disabled/reset fixed PLL is rejected at stage 43.
An already selected alternate MCLK1 pad is refused before output starts.

## Implementation and limits

This profile retains the existing U-Boot input preflight and all-header
GPIO input setup. It disables the prior PWM_C route, enables the audio
APB gate and deasserts the audio reset without pulsing it. It then uses
the SM1 audio block at `ff660000`: master F at offset `1c`, source bits
26:24 = 7 (FCLK_DIV5), divider bits 15:0 = N-1, gate bit 31. Force-XTAL
bit 30 is cleared. MCLK pad1 at offset `20` is a second composite clock:
source bits 26:24 = 5 (master F), divider bits 23:16 = 0 (divide1),
gate bit 31 = 1. Its force-XTAL/control bits 30:29 are cleared to use
the normal source path. Pad0's lower halfword is preserved. X5 selects
mux 2. This follows the S905X3 datasheet and vendor SM1 clock driver;
the G12A-style pad selector at bits 6:4 is incorrect for this chip.

The only fixed-PLL register write enables the FCLK_DIV5 gate in CNTL1,
bit 22. PLL frequency, fractional and reset fields are preserved. The
audio root gate is HHI_GCLK_MPEG1 bit 0; audio reset is RESET_LEVEL2 bit
1 (1 deasserts). Every update uses a masked read/modify/write with
readback. V3 reads AUDIO_CLK81_CTRL and AUDIO_CLK81_EN for diagnostics,
without writing them or requiring their bit31 to be set. The test M5
did not latch that enable bit through native U-Boot or either 68k engine.
The vendor SM1 driver describes the master-F/pad1 composite clock path
without an explicit CLK81_EN write. This justifies a bounded isolated
scope test of that path; it does not prove that the entire audio block
is correctly initialized or that the output will work. Root APB/reset,
PLL status, master-F, pad1 and X5 pinmux checks remain mandatory.
Access readiness is tracked so an early root-gate/reset failure does
not attempt cleanup through a gated audio register block.

`s` leaves X5 as a GPIO input and disables both pad1 and master F. Shared
audio APB and FCLK_DIV5 gates remain enabled; disabling them could affect other
users. No GPIO output-latch, CPU PLL, core-role, JIT, EL2, bus-strobe,
reset-output or CPLD programming change is made. As before, preflight
begins at `boot.scr`; earlier firmware pad states are not characterized.

The user identifies the fitted EPM240 firmware as classic PiStorm
**"longer hold"**. The public firmware collection has a separate
`EPM240_longer_hold.svf`, selected by `flash_longer_hold.sh`. This is a
variant reference, not verification of the installed binary or its
precise timing. We preserve the fitted firmware. Successful low-rate
MCLK tests would justify evaluating faster clock generation next;
clocked CPLD checks and measured bus timing still precede Amiga tests.

## Reproduction and actual validation

```text
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --mclk-probe --output new-mclk-scope.img
python -B -m unittest discover -s tests -p test_m5*.py
```

58 host tests passed on 2026-12-05 for v3. They include an independent MMIO/pad
model walking both generated 68k modes, access ordering, preservation of
unrelated fields, slow dividers, alternate-route and PLL guards,
stop/reconfiguration and injected failure cleanup. Released input and
PWM v2 payloads remain byte-identical. Packaging additionally checks
disassembly, FAT integrity, independent extraction of every file, script
checksums, source snapshot and gzip round-trip. Logs, provenance and
SHA256SUMS accompany the image. These checks do not replace M5 waveform
measurements, which are pending for v3. The model now treats CLK81_EN
as read-only and covers both observed full-word values (0 and100), while
continuing to inject failures in the master/pad/pinmux updates. This
guards the emitted control flow, not physical clock propagation.
This work is AI-assisted.

## V1 hardware result and V2 correction, 2026-12-05

The user reported no pin7 clock for the MCLK1 image, with the previous
PWM image still working on the same setup. The supplied cumulative UART
capture ends with an MCLK1 v1 JIT boot, all three PROGRAMMED messages,
stop messages and a command3 register audit:

```text
FIX0=D00104A6       FIX1=03F15555
AUDIO_GATE=FFFFFFFF RESET_LEVEL2=0000FFFF
MCLK_F=87000027     PAD_CTRL0=00000050
AUDIO_CLK81_CTRL=00000100 AUDIO_CLK81_EN=00000100
```

These are actual user-supplied readbacks, not agent measurements.
The v1 code programmed the correct master-F offset, but incorrectly
used the older pad-selector layout found in upstream Linux v6.12's SM1
clock description. On S905X3, writing `50` changes the pad0 divider;
pad1's source remains A and its gate31 remains disabled. The vendor
SM1 composite-clock driver and S905X3 table10-4 agree on pad1's mux24,
divider16 and gate31 fields. The CLK81 top-enable bit was also left off;
table10-9 requires it for the audio system clock. These software setup
errors are corrected in v2. The old host model shared the wrong pad
layout; it has been corrected against these separate references and
now checks the pad gate, pad divider, source and paired-pad preservation.

On a cold boot with pad0 initially zero, v2 command `1` should read
`MCLK_F=8700018F`, `PAD_CTRL0=85000000`; command `2` gives master
`870000C7`, command `3` gives `87000027`. Pad0's inherited lower half
may differ and is preserved. `AUDIO_CLK81_EN` should retain its old bits
with bit31 set (the captured `100` would become `80000100`). X5's mux
field, bits23:20 of `X5_MUX`, should equal2 while active and0 after `s`.
These values remain configuration expectations until the new waveform
is measured. V1's image/source snapshot and original UART evidence are
preserved separately from v2.

## V2 setup failure and diagnostic, 2026-12-05

The user's v2 JIT log reaches the existing runtime successfully, then
reports the following. Hex stage39 is decimal57, the CLK81-enable check:

```text
[MC] Pin7 MCLK1 scope probe v2; PICLK/WR/RD/TCK OPEN
[MC] Enabling audio APB gate and releasing audio reset
[CK] Clock-off/p7-input cleanup attempted
[MC] Master-F-off cleanup attempted if audio access was ready
[SH] GPIO FAIL; input/bias-off cleanup attempted
[SH] stage=00000039 reg=FF660034 expected=80000000 observed=00000000 mask=80000000
```

This does not validate the corrected pad controls: execution never
reached them. Root APB/reset updates completed their masked checks;
the top-enable bit did not read back. The log does not identify whether
the cause is a hardware register restriction or the 68k MMIO access
path. Do not remove the check and claim a fix from this evidence.

First repeat the existing v2 image in interpreter mode at U-Boot:

```text
setenv emu68_mode interpreter
run bootcmd
```

Send the result including the stage/register diagnostic if it fails.
If it reaches READY, test `1`, measure, send `r`, then `s`. This changes
the selected existing engine only; there is no JIT or kernel change.

Then cold-boot to the U-Boot prompt for the direct native comparison
below. Keep PICLK7, WR26, RD31 and TCK37 open; keep PiStorm outside the
Amiga. The commands preserve unrelated fields, enable the same root
APB gate, deassert the same audio reset without a pulse, print the
inherited CLK81 words, attempt only CLK81_EN bit31 and print the words
again. They do not select a pinmux, enable a master/pad clock or generate
PiStorm strobes. Use the existing CMD_SETEXPR-enabled U-Boot in the v2
image, and paste these lines at its prompt; do not use saveenv.

```text
setexpr.l m5_apb *0xff63c144
setexpr.l m5_apb ${m5_apb} '|' 0x00000001
mw.l 0xff63c144 ${m5_apb} 1
setexpr.l m5_reset *0xffd01088
setexpr.l m5_reset ${m5_reset} '|' 0x00000002
mw.l 0xffd01088 ${m5_reset} 1
md.l 0xff63c144 1
md.l 0xffd01088 1
md.l 0xff660030 2
setexpr.l m5_clk81 *0xff660034
setexpr.l m5_clk81 ${m5_clk81} '|' 0x80000000
mw.l 0xff660034 ${m5_clk81} 1
md.l 0xff660030 2
```

Send the complete prompt transcript. If a command reports an error,
stop that sequence and report it. Cold-reset after the comparison.
The native result will establish whether the enable bit can latch via
U-Boot's 32-bit MMIO accesses; the interpreter result will help separate
engine-specific behavior from a common access/setup problem. No
corrected waveform or new working image is claimed at this stage.

The subsequent user attachment selected interpreter mode in U-Boot,
loaded the 31152-byte interpreter HUNK, and reached the identical
stage39/FF660034 failure (expected80000000, observed00000000,
mask80000000). Thus the failure is not confined to the JIT path; a
shared access/setup or hardware cause remains possible. That capture
contains no direct U-Boot register comparison. The raw attachment and
separate interpreter observation record accompany the v2 release.

## Native result and V3 scope test, 2026-12-05

The user completed the native comparison at the U-Boot prompt. The root
registers read `ff63c144: ffffffff`, `ffd01088: 0000ffff`. Both before
and after the masked CLK81_EN write, the direct dump was:

```text
ff660030: 00000100 00000100
```

Thus bit31 did not latch in the native test either. This rules out an
Emu68-only explanation for that particular failed bit, but does not
identify why it fails. The complete native full-word readback is100;
the 68k failure diagnostic had observed0. That difference remains
unexplained and is recorded without calling the full readbacks equal.

V3 removes the extra CLK81_EN write/boot prerequisite introduced in v2.
It does not retry, pulse the audio reset, alter the CLK81 divider/select
or manipulate undocumented registers to force that bit. The APB gate
and reset-release checks from v1 remain. The corrected SM1 pad1 clock
fields from v2 remain, with mandatory readbacks for every write before
X5 is selected. CLK81_EN remains visible in `r` even when its bit31 is0.

This next isolated clock experiment is supported by the vendor SM1
clock-provider initialization and MCLK composite definitions: these
configure master clocks and the pad mux/divider/gate separately and
contain no explicit CLK81_EN write. This is a reason to test that path,
not evidence that the CLK81 control register is globally unnecessary.
If the master/pad path also fails its own readback checks, v3 halts and
attempts both gates off/X5 input cleanup. If it reads back correctly
but still has no waveform, use `r` then `s` and report that result.

V3 retains the prior command sequence and wiring. After a cold boot,
test `1`, measure, send `r`, then `s` first. Only proceed to `2` and `3`
when there is an output at the first selection. Expected master/pad/X5
values are as described above; there is no expected CLK81_EN bit31=1
for this revision. Native evidence and the v1/v2 images are preserved
separately. No MCLK waveform PASS is claimed.

## V3 user hardware result, 2026-12-05

The user supplied a v3 JIT UART capture and reported that all selections
work, including10 MHz. The capture shows PROGRAMMED for /400, /40,
/200, then /400 again, followed by STOPPED. The active register audits
after /200 and /400 respectively show:

```text
MCLK_F=870000C7 / 8700018F
PAD_CTRL0=85000000
X5_MUX=00200000
AUDIO_CLK81_CTRL=00000100
AUDIO_CLK81_EN=00000100
```

These are user-supplied measurements/readbacks. They establish the
bounded working low-rate MCLK1 output and selection changes in the
reported JIT run. CLK81_EN bit31 remained clear while that output worked.
The UART STOPPED message confirms software completion of stop/release;
the user's general report says everything works, without a separate
quantified stop/impedance measurement. An interpreter v3 waveform run
is not present in this capture.

The user initially described slight10 MHz waveform distortion and
suggested the probe as a cause, then clarified that they consider the
10 MHz output good for the CPLD. Record10 MHz as a working output.
The capture does not establish a cause for the waveform appearance;
no new voltage, duty, probe configuration or uncertainty values were
provided. Do not copy the earlier PWM v1 voltage/duty measurements
into this MCLK result.

The clock stage is complete at the reported1/2/10 MHz selections. The
next hardware stage is clock delivery to the CPLD outside the Amiga,
followed by measured CPLD/protocol responses. The isolated test has
not measured clocked CPLD behavior, normal-speed bus timing or Amiga
operation. The reported confidence in future CPLD operation is not
recorded as an already executed CPLD test. Original image/source
artifacts are retained; UART evidence and hardware observations are
added separately to the v3 release.

The separate [CPLD clock-delivery image](bananapi_m5_cpld_clock.md) is
prepared for that next stage. It adds only the removable pin7 clock
connection, keeps WR/RD/TCK open and disables the earlier TMS test.

Primary references:

- [Linux v6.12 SM1 audio clocks](https://github.com/torvalds/linux/blob/v6.12/drivers/clk/meson/axg-audio.c)
- [SM1 device tree and clock parents](https://github.com/torvalds/linux/blob/v6.12/arch/arm64/boot/dts/amlogic/meson-sm1.dtsi)
- [G12A/SM1 fixed PLL and audio root gate](https://github.com/torvalds/linux/blob/v6.12/drivers/clk/meson/g12a.c)
- [Pin controller routes](https://github.com/torvalds/linux/blob/v6.12/drivers/pinctrl/meson/pinctrl-meson-g12a.c)
- [Longer-hold EPM240 flashing selection](https://github.com/LemaruX/PiStorm-Firmware/blob/main/flash_longer_hold.sh)
- [Vendor SM1 pad composite clocks](https://github.com/khadas/common_drivers/blob/khadas-vims-5.15.y/sound/soc/amlogic/auge/clks/clk-sm1.c)
- [Vendor clock-provider initialization](https://github.com/khadas/common_drivers/blob/khadas-vims-5.15.y/sound/soc/amlogic/auge/clks/audio_clks.c)
- [S905X3 public datasheet, tables10-4 and10-9](https://dn.odroid.com/S905X3/ODROID-C4/Docs/S905X3_Public_Datasheet_Hardkernel.pdf)
