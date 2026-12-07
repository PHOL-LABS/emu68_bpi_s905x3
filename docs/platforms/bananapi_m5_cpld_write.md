# Banana Pi M5: classic STATUS write and reset feedback

The user's preceding data-turnaround capture passed all36 patterns and
the subsequent CPLD read in three JIT and four interpreter probes. This
new profile adds WR strobes for the existing classic PiStorm STATUS
register. The user's capture received on 2026-12-06 contains **one JIT
pass and two interpreter passes**, all with HIGH/LOW/HIGH reset feedback.
The CPLD firmware is unchanged.

## Image, wiring and commands

Flash `build-m5/cpld-write/emu68-bananapi-m5-cpld-status-write.img` using
Win32DiskImager. Kernel, DTB, signed U-Boot and core roles are unchanged.
Use the **same bridge** as the passed data test: pin7 through100 Ohm,
WR26/RD31 through1 kOhm, input links13/18/22/29 through1 kOhm,
remaining approved data/selector/status/ground links unchanged.
**PiStorm stays outside the Amiga; physical37/TCK stays open.**

This test controls the board's RESET/HALT via STATUS bit1. It ends with
STATUS=0, requesting RESET/HALT asserted. Physical29 is feedback from
the CPLD and remains an M5 input. No Amiga address/data transaction,
JTAG or firmware programming is requested. Power remains user-managed.

Boot with UART115200 8N1, no flow control. Expect:

```text
[PW] Classic status write v1; AMIGA DISCONNECTED; TCK OPEN
[PW] Clock OFF; data INPUT; w writes STATUS 0/2/0 at 10MHz
...
[PW] READY (w/r/s/h)
```

Send **`w`** once. `p` is ignored in this profile. `r` reports raw inputs;
`h` gives help; `s` releases GPIOs and gates the clock off. **`s` does not
write STATUS or release the board's RESET/HALT request.** No write sequence
runs automatically at boot.

The expected conclusive sequence is:

```text
[PW] STATUS WRITE BEGIN (JIT)
[PS] PRE RD=0 SD16=0000FFFF
[PW] Writing STATUS=0000
[PW] ASSERT feedback p29=HIGH; TXN=LOW
[PW] Writing STATUS=0002
[PW] RELEASE feedback p29=LOW; TXN=LOW
[PW] Writing STATUS=0000
[PW] ASSERT feedback p29=HIGH; TXN=LOW
[PS] ACTIVE SD16=0000xxxx
[PS] RELEASE RD=0 SD16=0000FFFF
[PW] STATUS WRITE/FEEDBACK PASS (JIT)
[PW] READY (w/r/s/h)
```

`xxxx` is a placeholder for actual status; low13 bits must be zero.
The upper3 IPL bits are unspecified outside the Amiga. After success,
all header GPIOs are input/bias off and MCLK1 is detached and gated off.
Send the full output. If JIT passes, reboot into interpreter mode:

```text
setenv emu68_mode interpreter
run bootcmd
```

Send `w` again. The same bridge is used for both modes.

## Interpretation of reset feedback

The reference classic RTL defines `reset_out = !status[1]` and drives
M68K RESET/HALT low when requested. Its PI_RESET feedback is high when
asserting reset, otherwise it samples the M68K reset input. Therefore
STATUS0 should give feedback HIGH; STATUS2 depends on that external input.
With PiStorm outside the Amiga the released input may float or sit high.
The fitted "longer hold" binary has not been identified exactly.

If the release sample is HIGH, the test completes the final STATUS0,
status read and cleanup, then reports:

```text
[PW] INCONCLUSIVE: no reset feedback transition; clock OFF, all INPUT
```

This is **not PASS**. A high external reset input, a floating input,
missing WR/data connection or different fitted behavior can produce
the same observation. Send that log for diagnosis; no extra wiring is
required to obtain the initial result. A LOW assertion-feedback sample,
TXN unexpectedly high or a failed MMIO/data check produces FAIL instead.
After FAIL, the latched STATUS state is not guaranteed; leave PiStorm
outside the Amiga and power-cycle before another attempt.

A conclusive HIGH/LOW/HIGH sequence tests the STATUS bit1/WR path and
reset feedback under these conditions. It does not validate all16 remote
data-bit routes, the physical Amiga-side RESET/HALT waveforms, bus
transactions or Amiga clock/timing compatibility.

## Implementation and validation

### Received hardware result and next bridge checks

The supplied UART capture contains one JIT and two interpreter write
sequences. Each has PRE FFFF, STATUS0/2/0, assertion/release/assertion
feedback HIGH/LOW/HIGH with TXN LOW, ACTIVE status0000, RELEASE FFFF,
final mode-specific PASS and READY. These digital feedback samples
validate the tested status-write/reset-feedback path and subsequent
data direction release. They do not measure the Amiga-side RESET/HALT
waveforms or establish bus timing/Amiga operation.

The raw capture is archived as
`build-m5/cpld-write/uart-write-pass-2026-12-06.txt`, with observations in
`hardware-observation-2026-12-06.json` in that directory. The image and
original source archive remain unchanged; their embedded pending-status
wording and original provenance describe pre-test packaging.

This completes stage1 of the direct-header/Amiga roadmap. Stage2 now
begins by bypassing temporary 1 kOhm series links. **Use this same
STATUS WRITE v1 image; no new image or CPLD firmware is required.**
PiStorm stays outside the Amiga, pin37/TCK stays open and the pin7
100 Ohm clock link remains fitted throughout the following checks.

| Step | With power off, change matching physical contacts | Run after powering on |
| --- | --- | --- |
| A | Bypass the 1 kOhm links on13/TDI,18/TMS,22/TDO,29/PI_RESET with straight links | Boot normally; send `w`; require JIT PASS before stepB |
| B | Bypass the 1 kOhm links on26/WR and31/RD with straight links | Boot; send `w` in JIT, then repeat in interpreter |

Bypass means replace the series resistor with a direct connection of
the **same contact number**, not disconnect the signal. Keep all other
current links and the user-managed power arrangement unchanged.
With stepB complete, cold-boot once more and send `w` in default JIT.
Send the full logs and identify which bridge step each covers. On FAIL
or INCONCLUSIVE, stop before the next wiring step and send that log.

TDI/TMS/TDO/PI_RESET stay M5 inputs in this payload. WR/RD are M5 outputs
to CPLD inputs only during the probe; their sequence was checked with
series resistors in the received captures. Bypassing the links tests
that sequence with direct signal connections, not the clock or JTAG
clock connection. Startup/TCK qualification and bypassing the pin7 clock
resistor still precede a complete direct-header trial. Pin37 must not
be connected as part of stepsA/B. Current evidence does not authorize
inserting PiStorm into the Amiga.

### Direct signal-link results received on 2026-12-06

The user supplied labelled stepA and stepB results. StepA contains two
JIT passes with13/18/22/29 linked directly. StepB contains one JIT pass
and one interpreter pass after26/31 were also linked directly. Every
sequence has PRE FFFF, STATUS0/2/0, feedback HIGH/LOW/HIGH, TXN LOW,
ACTIVE0000, RELEASE FFFF, final PASS and READY. The user additionally
reported "After restart also works"; no separate restart UART sequence
was supplied, so that statement is recorded as a user report, not an
extra captured run or proof of a specific reset method.

The normalized transcript and observation record are
`uart-link-bypass-2026-12-06.txt` and
`hardware-observation-link-bypass-2026-12-06.json` beside the image.
The original image/source bytes are unchanged. This establishes that
the tested status-write/read sequence works with the six direct signal
links. It does not exercise JTAG functions or prove early startup pad
states. Pin37/TCK and the pin7 clock resistor remain outstanding.

### Next: isolated pin37 startup measurements

Use the **same image** and the stepB bridge. Pin7 retains100 Ohm;
PiStorm remains outside the Amiga. Keep the connection between M5
physical37 and PiStorm physical37 **open throughout these measurements**.
The probe and temporary resistors below touch only the isolated M5 side.

1. With power off, connect **10 kOhm from M5 physical37 to M5 physical39
   (GND)**. Probe M5 physical37 relative to physical39 using the scope's
   high-impedance10x probe and DC coupling. With this weak pull-down,
   the expected settled level after READY is near0 V.
2. Observe power-on through READY and a `w` sequence. If available, use
   normal/single acquisition with a rising trigger around1.5 V, armed
   before power-on. Record whether it triggered and the amplitude/duration
   of any excursion. A UART/register dump after boot does not capture
   the earlier waveform.
3. Power off. Move the **same10 kOhm resistor** so it runs from M5
   physical37 to M5 physical17 (+3.3 V). Keep the probe ground on39.
   Repeat with a falling trigger around1.5 V. Expected settled level
   after READY is near the M5 3.3 V rail. The initial rise with that rail
   is expected; report any subsequent low excursion.
4. With each resistor arrangement, also observe one warm restart by
   interrupting autoboot, arming the scope and entering U-Boot `reset`.
   Allow the next boot to reach READY and send `w`. Stop acquisition
   before powering off so the rail falling at shutdown is not confused
   with a startup transient.

For each pull direction report settled voltage, cold-boot excursions,
warm-restart excursions, and whether `w` passed. A crossed trigger may
reflect a driven pin, an inherited internal bias or interference; it
needs interpretation. No trigger means no threshold crossing was
captured with the chosen scope settings, not proof of no narrow glitch.
The complementary weak pulls help distinguish input behavior from a
pin held high or low; neither resistor is connected to CPLD TCK during
this test. Remove the temporary resistor with power off after recording.

This procedure does not drive TCK in software, program the CPLD or
approve closing contact37. The current payload leaves AO9 input and
bias off, but the vendor boot stages before `boot.scr` remain to be
observed. The combined procedure below permits proceeding without an
intermediate agent review only when its explicit criteria are met.
Physical pin references agree with the
[M5 header table](https://docs.banana-pi.org/en/BPI-M5/BananaPi_BPI-M5).

### Combined stages2/3: startup, TCK and direct-header trial

The user requested completing these stages in one batch. Use the same
STATUS WRITE v1 SD image. StageA/B resistor bypass results above stand;
no new firmware or image is needed. All changes below occur with power
off. **PiStorm stays outside the Amiga for the entire batch.**

1. Perform the isolated pin37 pull-down and pull-up startup observations
   above, with CPLD TCK still disconnected. Proceed only if the M5 side
   follows the two weak pulls after READY and no contrary startup/warm
   restart excursion is captured. If a scope threshold crossing occurs,
   leave37 open and send its amplitude/duration and phase; inherited bias
   and active driving need distinguishing before connecting it.
2. Remove the temporary10 kOhm test resistor. Keep pin7's100 Ohm link.
   Add **1 kOhm in series between M5 physical37 and PiStorm physical37**.
   This is the first connected-TCK trial; the software still leaves AO9
   input/bias off and does not issue JTAG commands. Check physical18/TMS
   is HIGH after its supply is established, and physical37 shows no
   clock pulses during cold boot, warm restart or a `w` sequence.
   Require JIT `w` PASS. A pulsing TCK, TMS unexpectedly LOW, FAIL or
   INCONCLUSIVE stops the batch before direct connection.
3. If both observations pass, power off, remove the interposer and make
   the intended full matching-pin40-contact direct connection. This also
   bypasses the temporary37-series1 kOhm and pin7-series100 Ohm links.
   Remove the isolated-pin test resistor if still present. Use the
   correct pin1 orientation and accessible PiStorm-side pin7/GND points
   for probing on this final physical arrangement.
4. On that direct connection, cold-boot and send `w` in JIT mode with
   the scope armed for PICLK. Probe PiStorm-side physical7 relative to
   nearby PiStorm GND6 with a high-impedance10x probe and short ground.
   The command produces a finite clock burst; use single/normal trigger
   to capture it. Check steady cycles within the burst: nominal10 MHz
   (about100 ns period), approximately50% duty, LOW near0 V and HIGH near
   the3.3 V logic rail. Note changes in overshoot/ringing relative to the
   earlier resistor-equipped measurement. Repeated apparent threshold
   crossings or a materially worse waveform stop this trial; restore
   the clock resistor/interposer with power off and send the capture.
5. Require JIT `w` PASS, interpreter `w` PASS after U-Boot selection,
   and one further cold-boot JIT PASS on the direct arrangement. Observe
   TCK/TMS during direct startup as well. If a check fails, keep the
   Amiga disconnected and return to the last passing bridge setup.

Report these separately: isolated37 pull-down/pull-up observations,
connected37-series1 kOhm result, direct-connection clock measurement,
direct JIT/interpreter logs and restart result. No intermediate message
is needed when each preceding criterion is met. None of these waveform
criteria makes the25 MHz scope suitable for validating a200 MHz clock;
its resolution also limits what can be said about narrow transients.

Successful completion validates the measured direct connection for this
standalone10 MHz test profile. The operating-clock and real bus-backend
stages still precede first powered Amiga testing. Should either pin7 or
pin37 require continued conditioning/isolation, retain the corresponding
bridge rather than claiming fully adapter-free operation.

### Direct-header result received2026-12-06

The user supplied one JIT PASS with TCK37 connected through1 kOhm and
reported TMS still HIGH. On the full direct header, the capture contains
one JIT PASS and one interpreter PASS. The heading "Direct jit" above the
second sequence is a user label; the payload identifies interpreter mode.
Every sequence has STATUS0/2/0, p29 HIGH/LOW/HIGH, idle TXN, PRE FFFF,
ACTIVE0000, RELEASE FFFF, PASS and READY. Cold-boot success was separately
reported, without another captured sequence.

For continuous scope measurements the user correctly used the older
CPLD clock-only image, selecting command3 (10 MHz) twice. They reported
a good waveform and explicitly confirmed full direct connection with
the pin7 resistor removed. TCK was reported fully quiet during cold/warm
startup and clock output, including the earlier isolated pull-up/down
checks. No numerical pulse-width, voltage or waveform capture accompanies
this confirmation; the25 MHz scope cannot exclude very narrow transients.

The direct-header standalone milestone is complete for this tested setup.
The archived excerpt and observation record are
`build-m5/cpld-write/uart-direct-header-2026-12-06.txt` and
`hardware-observation-direct-header-2026-12-06.json`. Released binaries are
unchanged. This is not validation of Amiga bus timing or runtime support.

The STATUS WRITE v1 banner's "TCK OPEN" text describes its original wiring
procedure; it does not detect the connection. Its `w` command generates
only a finite clock burst. Use the new
[direct-header clock image](bananapi_m5_direct_clock.md) for continuous
10/20/25 MHz measurements on the current full direct connection.

The ordinary 68k payload reuses the tested 10 MHz MCLK1 route and
REG_STATUS=3 selection. It checks TXN idle, drives only data words0/2/0,
verifies each word using GPIO input samples, and pulses active-high WR.
Each write has separate finite4096-iteration setup, high, hold and release
loops; these are not calibrated time measurements. RD remains low while
data are outputs. All data pins are verified input before each post-write
release check, feedback read and final RD/status cycle. No UART output
occurs while WR or RD is high. GPIO/clock cleanup runs before PASS or
INCONCLUSIVE. Failure handling first attempts WR/RD low and data release,
then the existing clock/input cleanup; MMIO failures can prevent cleanup.

The STATUS values and strobe direction follow
[`ps_write_status_reg()` / `ps_pulse_reset()`](../../src/pistorm/ps_classic_protocol.c)
and the [reference classic RTL](https://github.com/captain-amygdala/pistorm/blob/88937a623bb71e849c596c86bece4649d815f8e8/rtl/pistorm.v).
Unlike the full runtime reset routine, this standalone test has finite
waits, keeps the Amiga disconnected and deliberately ends STATUS0.

FAIL diagnostics retain the earlier format. Decimal stages110-112
(hex6E-70) check data latches, 114-116 (72-74) output directions,
117-119 (75-77) physical write words, 120/121 (78/79) WR high/low,
122 (7A) TXN idle, and123/125 (7B/7D) assertion feedback. Stages96-99
retain data-input/release checks. `reg=00000000` denotes logical SD16;
other addresses identify MMIO registers. Expected/observed/mask are
shown as the logical register words.

97 host tests passed on2026-12-06. New checks cover both payload modes,
exact writes0/2/0, conclusive/inconclusive feedback, absent WR, stuck
feedback, unexpected TXN, physical data mismatches, active-strobe and
direction failures, repeated commands and cleanup. The model checks
STATUS selection and data outputs for WR, data inputs for RD, no UART
while either strobe is high, and no unrelated GPIO changes. Earlier
status and data payloads remain byte-identical to their releases.
These are host checks, not hardware results for this new image.

Both payloads are disassembled during packaging. FAT extraction,
filesystem, boot-script CRC/syntax, source archive and gzip checks
accompany the image. This work is AI-assisted.

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --cpld-write --output new-status-write.img
```
