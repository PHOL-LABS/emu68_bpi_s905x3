# M5 pin-7 clock scope test v2

This is the next test after the straight-header input monitor. It reuses
the tested kernel, DTB and setexpr-enabled U-Boot. A pure 68k payload
programs the real PWM_C peripheral and the GPIOX_5 mux. The clock is OFF
at boot and is enabled only by a serial command. This tests a physical
clock route at low frequency; it does not supply or validate a PiStorm
operating clock, issue bus cycles or change CPLD firmware.

## Connections

Keep the Amiga disconnected. **M5 physical pin 7 must remain disconnected
from PiStorm physical pin 7/PICLK throughout this test.** The bridge may
remain installed with its current input connections. Keep physical
**26/WR, 31/RD and 37/TCK open** as well. The 1 kOhm input links on 13,
18, 22 and 29 may remain; 13 is optional for this clock test. Power stays
user-managed, including the previously discussed 1/17 pass-through.

With power off, connect a high-impedance scope probe to **M5 physical 7**
and its ground lead to **M5 ground, e.g. physical 6**. Use a short ground
lead, a 10x probe and a 1 MOhm scope input. Do not select 50 Ohm input
termination. Probe the M5 side of the open bridge contact. The PiStorm
side of that contact stays isolated. No jumper or resistor is added
across contact 7.

## Image and commands

Flash `build-m5/clock-probe-v2/emu68-bananapi-m5-pin7-clock-scope-v2.img` with
Win32DiskImager. The raw `.img` is 128 MiB. Serial remains 115200 8N1,
no flow control. Boot and save the complete log. Expected markers:

```text
Emu68 Banana Pi M5 PIN7 CLOCK SCOPE v2 - KEEP PICLK DISCONNECTED
... U-Boot input preflight and existing Emu68 startup ...
[CK] Pin7 PWM_C scope probe v2 (JIT)
[CK] Clock OFF at boot; only commands 1/2 select PWM_C output
...
[CK] 1=nominal 1MHz 2=nominal 2MHz s=stop+release p7
[SH] READY (r/t/h)
```

1. Type **`1`**. Expect `[CK] PROGRAMMED p7 PWM_C nominal 1MHz` and a
   register-readback confirmation. Measure the actual frequency, duty
   cycle, low/high voltage and overshoot/undershoot on the scope.
2. Type **`2`**. Expect the nominal 2 MHz programming marker. Record the
   same measurements and whether the frequency doubles.
3. Type **`s`**. Expect `[CK] STOPPED; p7 GPIO INPUT, PWM_C disabled`.
   Verify the repetitive waveform stops. An input pin may float; no
   particular DC level is required after release.
4. Send the log and measurements. `r`, `t` and `h` retain their existing
   functions. No terminal echo or Enter is required. The compact READY
   prompt still says `r/t/h`; the preceding help includes `1/2/s`.

If the payload prints GPIO FAIL, save the stage/register diagnostics.
It attempts to restore GPIO input and disable PWM_C before stopping.
Cleanup is best effort if hardware readback itself is failing. A reset
returns the next boot to the clock-off setup. The console does not
implement a watchdog timeout; PWM continues until `s`, a detected error,
or reset. Keep the scope-only clock physically isolated for that reason.

The software cannot measure its own output waveform or detect the
bridge's open contacts. A programming marker is not a hardware PASS.

## Register basis and limits

The existing upstream G12A/SM1 device tree maps the EE C/D PWM pair under
CBUS `ffd00000`, at offset `1a000`: PWM_C counter `ffd1a000`, shared
misc register `ffd1a008`. This is distinct from the **AO** PWM C/D used
for rail control. No AO PWM, rail controller, PLL or clock-tree parent
register is changed.

PWM_C uses source selector 0 (24 MHz XTAL), pre-divider 0 (divide by 1),
equal high/low count fields **11/11 or 5/5**. With constant mode disabled,
each field lasts N+1 clock ticks, so the frequency is
`24 MHz / ((HIGH+1)+(LOW+1))`, giving nominal 1/2 MHz. The Amlogic vendor
driver subtracts one from each desired half-period count; the user's v1
measurements also support this encoding. The corrected image's actual
rate and duty remain for scope verification. C constant/invert/delta-sigma modes are
cleared; unrelated fields for the paired PWM_D channel are preserved.
Pin 7/GPIOX_5 selects PWM_C with mux function 4. All other header pins
remain GPIO inputs. Switching frequency first detaches pin 7 as a GPIO
input, disables/configures C, checks its registers, then attaches PWM_C.
`s` detaches the pad before disabling PWM_C. No GPIO output latch is
written. The U-Boot preflight establishes the same GPIO-input baseline
as the existing image before kernel loading.

Sources:

- [G12A/SM1 PWM addresses and input clocks](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/amlogic/meson-g12-common.dtsi)
- [Pin mux definitions, pwm_c_x5](https://github.com/torvalds/linux/blob/master/drivers/pinctrl/meson/pinctrl-meson-g12a.c)
- [PWM counter, source, divider and gate definitions](https://github.com/torvalds/linux/blob/master/drivers/pwm/pwm-meson.c)
- [Vendor count correction and N+1 behaviour](https://android.googlesource.com/kernel/arm64/+/f5269100977385d1fd4a5ef68e49631892cf4fe4/drivers/amlogic/pwm/pwm_meson.c)
- [M5 physical header](https://docs.banana-pi.org/en/BPI-M5/BananaPi_BPI-M5)

These are references for bare-metal register access, not runtime Linux
dependencies. The pinned U-Boot copies under `build-m5/deps/u-boot`
provide the matching local address/mux definitions used for this build.

PWM_C at these rates does not establish 100/200 MHz pad capability.
MCLK1 on the same pin remains a separate candidate for a fast continuous
clock and is not programmed here. We still need the working CPLD
firmware's timing requirements and appropriate high-frequency waveform
measurements before enabling PICLK or claiming Amiga operation.

## Reproduction and validation

Generate a new image from existing artifacts:

```text
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --clock-probe --output new-pin7-clock.img
```

Host checks cover the independent register/pad model, output-off startup,
both frequency command paths, paired-channel preservation, stop/release,
failure cleanup, FAT extraction and script checksums. The original JIT
and interpreter input-monitor payloads remain byte-identical to their
release. Both clock payload modes disassemble; user-reported waveform
observations are recorded below. Source snapshot, logs, provenance
and SHA256SUMS accompany the image. No new build dependency, ARM kernel
change or CPLD firmware change is introduced. This work is AI-assisted.

## Reported v1 scope measurements, 2026-12-05

The user reported command `1` at approximately **923.7 kHz**, command `2`
at approximately **1.716 MHz**, duty close to **50%**, maximum **3.52 V**,
minimum **0 V**, and `s` stopping the repetitive waveform. These are
user measurements, not readings obtained by the agent. Probe settings,
captures, calibration and peak-versus-plateau details were not supplied.
The reported maximum is recorded as a maximum, not a DC HIGH plateau.

V1 programmed 12/12 and 6/6. The original implementation incorrectly
treated those as 12 and 6 elapsed ticks per half-period. N+1 encoding
instead predicts **923.077 kHz** and **1.714286 MHz** at 24 MHz input,
close to both approximate reports. V2 fixes the fields to 11/11 and 5/5.
This changes timing only; connections and commands stay the same.
Keep the v1 image and its hardware record separate from the corrected
v2 image; the later v2 measurement is recorded separately below.

This validates a bounded low-frequency PWM route and the stop action.
It does not establish a safe 100/200 MHz CPLD clock or permit connecting
PICLK to PiStorm. PICLK, WR, RD and TCK remain disconnected.

## Reported v2 scope measurements, 2026-12-05

The user subsequently reported: "Outputs exactly 1 and 2 MHz, then
stops". This confirms the requested low-frequency selections and stop
action for the corrected image in the prescribed test context. No
scope resolution, uncertainty, UART capture or explicit engine-mode
selection accompanied that report. Duty cycle and voltage were not
reported again for v2; retain the earlier numbers as v1 measurements.

The corrected frequency and stop stage is complete at this bounded
level. This is not a measurement of output impedance while stopped,
clocked CPLD protocol operation or high-frequency signal integrity.
The v2 hardware observation report is stored separately alongside the
v2 image; its original image and source snapshot are preserved.

### Next clock route: isolated MCLK1 test

The S905X3 datasheet and vendor SM1 driver map MCLK1's pad selector to
bits 26:24 of `AUDIO_SM1_MST_PAD_CTRL0`, offset `0x20` in the audio block
at `ff660000`, with a separate pad divider and gate. The initial MCLK1
image used an incorrect upstream pad layout and produced no waveform;
the separate v2 image corrects it. It can select master clocks A-F;
each has a parent selector, a 16-bit N+1 divider and a gate. The SM1 device tree connects parent
`mst_in7` to FCLK_DIV5. If that parent is confirmed at 400 MHz on this
board, division by two is a candidate 200 MHz source without retuning
a PLL. The pin controller routes MCLK1 to X5 with mux function 2.

The separate [MCLK1 scope test](bananapi_m5_mclk_probe.md) now implements
slow 1/2/10 MHz selections, clock-off startup, register audits and
stop/release. The v3 JIT run has user-reported working1/2/10 MHz output
and a UART stop completion; see its guide for the captured evidence.
It does not
expose a 200 MHz command. The SM1 audio register layout differs from
G12A; its controller and parent/pad dependencies are handled separately.
PICLK stays isolated during that work. The user identifies the fitted
classic EPM240 firmware as "longer hold"; exact binary identity and
timing remain unverified, and the firmware is preserved.

References: [SM1 audio clock definitions](https://github.com/torvalds/linux/blob/master/drivers/clk/meson/axg-audio.c),
[SM1 clock parents and address](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/amlogic/meson-sm1.dtsi).
