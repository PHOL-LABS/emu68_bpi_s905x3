# M5 adapter review: supplied PiStorm2K v2.1 files

Historical design review: the connection restrictions below describe
the2026-11-30 bring-up stage. Subsequent straight-header mapping and
standalone checks passed in both modes; see the
[current combined-check results](bananapi_m5_cpld_checks.md). First
installed testing now uses a separate
[STATUS0-only reset-hold procedure](bananapi_m5_amiga_reset.md), with
physical reset held externally through startup and no Amiga cycles.
The original review is retained as a record of what was known then.

This is a design-file review dated 2026-11-30, not an electrical
compatibility or assembled-board test. The user identifies the fitted
CPLD as EPM240 and supplied the `PiStorm2K` directory during M5 bring-up.
The supplied PCB describes PiStorm2K v2.1/BOSS Edition. Confirm that its
jumper population and fitted components match the physical board before
using it as an adapter specification. No PiStorm connection is needed
for the isolated M5 loopback test.

## Sources and limits

- `PiStorm2K/Pistorm_Rev_B-1.pdf` is the original PiStorm Rev B reference,
  authored in Altium in 2021. Its symbols include the classic multiplexed
  SD bus, PICLK, MAX II/MAX V options and JTAG pull-ups. It is not a
  schematic for the revised v2.1 PCB; component references differ.
- `PiStorm2K/Version2.1/PiStorm2k_v2.1.kicad_pcb` is the custom board's
  pad/net source. Its SHA-256 is
  `55920fe17726550240cb15f8e790cf673a545a89aaf987192077018c63b9b826`.
- `PiStorm2K/Version2.1/PiStorm2k_v2.1.d356` is an independent exported
  pad/net listing used to cross-check connector, CPLD, resistor, regulator
  and jumper endpoints: 186 entries agree, accounting for the export's
  truncation of long net names to their last 14 characters. Agreement
  does not prove copper continuity or
  that an assembled board follows the files.
- `PiStorm2K/README.md` explains the extra BOSS/clock/E-clock/JTAG jumpers.
  Its proposed firmware features do not identify the firmware fitted to
  the user's CPLD. Preserve the user's existing working firmware.

The PCB's U7 value is a generic QFP footprint name, so it does not verify
the fitted CPLD part number. The resistor CSV also uses generic values;
it cannot establish fitted pull-up resistances. The Rev B PDF specifies
4.7 kOhm JTAG pull-ups, but that value must not be assumed for this board.

## Identification route and JTAG selection

The actual v2.1 route for classic BCM GPIO24 is:

```text
RPi physical 18 -- TMS_PIN -- TMS jumper pad 2
                                |
                  default 1-2 bridge
                                |
                       TMS jumper pad 1 -- TMS -- U7 pad 22
                                              |-- JTAG pad 3
                                              `-- R2 pad 2
                                                  R2 pad 1 -- VCC

TMS jumper pad 3 -- 91_CPLD -- U7 pad 91 (alternate use)
```

Thus the high-level strap expected by the supplied boot configuration
has a plausible physical pull-up through R2 only with the default TMS
route and resistor populated. A rerouted or cut jumper changes what the
connector sees. Confirm powered-off continuity from RPi contact 18 to
TMS/JTAG contact 3 and the fitted R2 before a powered identification test.
Do not toggle this line or infer an exact board model from HIGH alone.

The other JTAG routes are also selectable: RPi 13/TDI_PIN defaults to
TDI/U7-23, with alternate U7-89; RPi 37/TCK_PIN defaults to TCK/U7-24,
with alternate U7-86; RPi 22/TDO_PIN defaults to TDO/U7-25, with alternate
U7-85. They must not be used for additional bus controls merely because
the custom PCB makes them available. No JTAG programming is added.

## Classic interface routes

These PCB names match the connector positions used by the existing
classic protocol in `src/pistorm/ps_protocol.h`. The PiStorm register
selector names below are software signal names; do not rename SA2/SA1
based on their numerical suffixes.

| Protocol role | PiStorm connector contact | Custom PCB net | U7 pad |
|---|---:|---|---:|
| A0 / register selector bit 0 | 3 | SA2 | 27 |
| A1 / register selector bit 1 | 5 | SA1 | 28 |
| CPLD continuous clock | 7 | PICLK | 12 |
| WR | 26 | SWE | 29 |
| Transaction in progress | 27 | AUX0 | 30 |
| IPL zero | 28 | AUX1 | 33 |
| Protocol reset | 29 | SA0 | 34 |
| RD | 31 | SOE | 35 |

SD0-SD15 connector contacts are respectively
`24, 21, 19, 23, 32, 33, 8, 10, 36, 11, 12, 35, 38, 40, 15, 16`.
They match the earlier proposed M5 X0-X15 routing. They are the
multiplexed Pi-side bus, distinct from the board's Amiga-side D0-D15.

PICLK is a direct net between RPi contact 7 and U7 pad 12 in these files.
There is no onboard oscillator on that net. H1/CLK_SEL selects the
separate Amiga clock path; it does not replace PICLK. The existing
classic code describes a 200 MHz Pi GPCLK. Its actual required waveform
and the M5/external clock source remain unresolved and require scope
measurements with the fitted, unchanged firmware.

## Power routes that the adapter must separate

| Connection | Net in v2.1 PCB |
|---|---|
| RPi contacts 2 and 4 | PI_+5V |
| H4 contact 1 | Amiga-side +5V |
| H4 contact 2 | PI_+5V |
| RPi contacts 1 and 17 | +3.3V; only these two pads share this net in the supplied PCB |
| PWR contacts 1/2/3/4 | +5V / GND / VCC_INT / VCC |
| U10 input/output | +5V / VCC |
| U11 input/output | +5V / VCC_INT, if populated |
| R5 endpoints | VCC / VCC_INT |

H4 can therefore connect the host's 5 V rail to the Pi connector's 5 V
rail. The initial adapter should leave PiStorm contacts 1, 2, 4 and 17
unconnected to the independently USB-C-powered M5. Keep common grounds,
and establish the PiStorm board's own power arrangement separately.
This is a wiring constraint, not a complete powered-test procedure.
Neither the current loopback image nor the M5's AO8 pull-up powers a
PiStorm board. Do not attach signal wires to an unpowered PiStorm and
assume that input mode prevents injection current through protection
circuits.

The supplied README's programming instructions say Pi pin "1 or 2" for
5 V. Pin 1 is 3.3 V on the reference Pi pinout and the M5: do not follow
that sentence. PWR contact 1 and RPi contact 1 are different connectors.

For EPM240/MAX II the reference design links VCC_INT to the 3.3 V VCC
rail using R5; its optional 1.8 V regulator arrangement is for MAX V.
The custom PCB gives both regulator footprints a 3.3 V value, while its
README discusses optional 1.8 V population. Neither file proves actual
population. Check the fitted regulator markings, R5 and measured VCC /
VCC_INT before powering a different configuration. Do not change them
based solely on the generic footprint or this review.

## Remaining work before bus connection

The isolated AO8 input test passed by user report: 3.03 V, LOW through
1 kOhm to ground, HIGH after resistor removal and restart. The new X0 to
AO8 series-resistor loopback revision 2 passed all five stages and the
final JIT check in a user UART capture on 2026-11-30. A separate
interpreter capture on the same date also reports all five stages and
the final interpreter PASS. The original stopped at the first direction
readback due to an incorrect parent-bus address, corrected in revision 2.
Those tests
do not establish PiStorm pad levels, reset states, power sequencing,
clock integrity or bus turnaround.

With both loopback modes passed, review the assembled board's jumper and
power population, measure its rails and disconnected host-facing signal
levels, and resolve the CPLD clock source. Only then define an adapter
assembly and powered passive-input test. No Amiga bus transactions,
custom CPLD firmware or claim of Amiga support is made by this review.

## Next measurement sheet: unpowered board

First record the existing installation, power arrangement and whether
a working Raspberry Pi reference setup and suitable oscilloscope are
available. Do not infer a new power arrangement from the M5 loopback.

For the following continuity/resistance checks, disconnect all power,
remove PiStorm from the Amiga and disconnect it from both the M5 and
Raspberry Pi. Identify connector pin 1 from the actual board markings
before probing; PWR and RPi contact numbers refer to different connectors.
Do not bridge, cut or move any jumpers as part of this survey.

| Record | What it establishes |
|---|---|
| Full marking on U7 | Confirms the actual CPLD family and part beyond the PCB's generic footprint value |
| U10/U11 markings and whether each is populated | Identifies the fitted regulator arrangement; schematic options alone are insufficient |
| H4 open/closed state and resistance between RPi contact 2 and PWR contact 1 | Checks whether host-side PI_+5V is linked to Amiga-side +5V; RPi contact 4 shares PI_+5V |
| Resistance between RPi contact 6 and PWR contact 2 | Confirms the common-ground route |
| TMS jumper state and resistance between RPi contact 18 and JTAG contact 3 | Checks whether the default GPIO24-to-TMS pull-up route is intact |
| R2 population and resistance across it, in circuit | Records the pull-up implementation; other circuit paths may affect the reading |
| R5 population and resistance between PWR contacts 3 and 4 | Checks the VCC_INT-to-VCC link; distinguish a near-zero link from an in-circuit resistance reading |

Record numerical resistance readings where possible, rather than only
the meter's continuity beep. These are observations of the assembled
board, not instructions to change its population. Powered rail and
signal-voltage measurements need a procedure matched to the existing
power arrangement. The 200 MHz clock waveform cannot be validated from
UART output or a multimeter alone.

## Direct-header connection reported by the user

On 2026-11-30 the user clarified that the M5 had been connected directly
to PiStorm using the whole 40-pin header, including its 5 V and 3.3 V
contacts, and that it is now disconnected. Keep it disconnected. The
proposed port requires a remapping adapter; matching header dimensions
and power positions do not make the signal assignments interchangeable.
No complete-header connection or Amiga installation has been validated.

For example, the classic CPLD clock enters PiStorm RPi contact 7, while
the M5 candidate PWM_E output is on contact 26. PiStorm contact 26 is
WR/SWE. A clock test connected through a straight header would therefore
toggle the wrong CPLD control. M5 X0/contact 16 also meets PiStorm SD15,
rather than the intended SD0/contact 24. Do not run M5 GPIO or clock
tests while a straight-through connection is attached.

In this supplied custom PCB, RPi contacts 1 and 17 have net +3.3V only
between those two connector pads. The board's actual logic rail is VCC
from U10, with VCC_INT supplied according to the fitted U11/R5 options.
Do not add a connection between M5 3.3 V and those regulator outputs.

## Standalone power-only rail check

The user has elected to manage power independently and skip this test.
It remains a reference procedure, not a prerequisite for the current
[input-only signal connection](bananapi_m5_signal_connection.md).

This check is only for PiStorm removed from the Amiga, with no Raspberry
Pi or other power supply attached. Complete the unpowered population
and resistance checks above first. If fitted components or rail links
differ from the EPM240 arrangement, report them before powering it.
Identify the PWR header contacts on the actual board before wiring.

With the M5 supply off and every 40-pin signal disconnected, the bench
power arrangement is:

```text
M5 physical contact 2 (+5 V) ---- PiStorm PWR contact 1 (+5V)
M5 physical contact 6 (GND)  ---- PiStorm PWR contact 2 (GND)

M5 3.3 V: no connection
PiStorm RPi 40-pin connector: no connection
PiStorm Amiga edge connector: no connection
```

This feeds the existing onboard regulators directly at the board's
documented +5V input; it does not rely on H4's PI_+5V bridge. Use no other
power connection. After applying M5 USB-C power, measure PiStorm PWR
contacts 1, 4 and 3 relative to contact 2, and report the readings:

| Point | Expected for the stated EPM240/3.3 V configuration |
|---|---|
| PWR 1: +5V | Approximately 5 V |
| PWR 4: VCC | Approximately 3.3 V |
| PWR 3: VCC_INT | Approximately 3.3 V |

Switch off if the readings differ materially or a component heats
unexpectedly. Power off before changing wiring. This establishes rail
voltages only; it does not authorize attaching signal wires. Remove the
bench power feed before any later Amiga installation so it cannot join
the USB-C and Amiga 5 V supplies.

## Clock testing with the available 25 MHz scope

The user reports an oscilloscope with 25 MHz bandwidth. That is useful
for an isolated M5 hardware-PWM test targeting approximately 1 MHz; it
cannot establish a 200 MHz pad waveform or its signal integrity. Do not
infer high-frequency operation from UART setup readbacks or a visible
aliased trace.

The manufacturer maps M5 contact 26 to GPIOX_16/PWM_E. The existing
U-Boot pinctrl table gives PWM_E mux function 1 on X16. Its PWM_E/F
controller is separately under CBUS at `0xffd19000`; this must not be
confused with the GPIO pinctrl controller under APB at `0xff634400`.
A separate low-frequency probe still needs implementation and validation;
the current GPIO loopback image does not generate a PWM clock.

Use the low-frequency test only on the disconnected M5, removing the
previous X0/AO8 resistor connection first. Its purpose is to measure
hardware clock routing, frequency and duty cycle with the available
instrument. Do not feed that slow test clock into PiStorm: the existing
firmware may count clock cycles to produce time-dependent bus signals.
Resolve the actual working CPLD clock and a means to validate its
high-frequency output separately; a nominal oscillator rating alone
does not measure the signal at the CPLD pin. No purchase or CPLD firmware
change is required for the power and low-frequency checks described here.

This review and the M5 bring-up code are AI-assisted. The design files
and measured hardware results remain distinct sources of evidence.
