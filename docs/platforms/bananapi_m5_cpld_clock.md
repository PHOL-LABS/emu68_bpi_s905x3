# Banana Pi M5 to PiStorm2K: clock delivery only

This profile advances from the user's working isolated MCLK1 v3 test
to delivering the same 1/2/10 MHz selections to PiStorm's PICLK input.
PiStorm stays **outside the Amiga**. It starts clock OFF and keeps all
data, selectors, status and JTAG GPIOs as inputs. It does not generate
host WR/RD strobes, request bus cycles, drive reset or program the CPLD.
The earlier TMS weak-pull command and automatic TMS test are disabled.
On 2026-12-06 the user reported this connected-clock profile works.
The supplied JIT capture shows repeated selections and clean stops;
no CPLD register or Amiga bus transaction was exercised by this profile.

## Image and connection

Write `build-m5/cpld-clock/emu68-bananapi-m5-cpld-clock-only.img` using
Win32DiskImager. It is a raw 128 MiB SD image. Kernel, DTB and signed
U-Boot are unchanged. The ordinary 68k payload reuses the tested MCLK
path with a distinct clock-delivery banner and command set.

With power off, add **one signal connection** to the present bridge:

```text
 Banana Pi M5                 temporary bridge              PiStorm RPi header

 physical 7 / X5  -----------[ 100 ohm ]-------------------- physical 7 / PICLK
                                                               |
                                                           CPLD U7 pin 12

 physical 6 / GND ---------------------------------------- physical 6 / GND
                         existing common ground
```

Use a short 100-ohm series link near the M5 end, with access to the
PiStorm side for probing. This is a removable adapter connection; no
PiStorm PCB or CPLD firmware modification is required. The resistor is
a bring-up choice, not a measured final termination for a faster clock.

Leave **physical contacts 26 (WR), 31 (RD) and 37 (TCK) open**. Keep
the existing 1 kOhm links on13/18/22/29 and the rest of the approved
straight bridge unchanged. No Raspberry Pi or external clock generator
is connected to PICLK at the same time. Power remains user-managed.

The supplied v2.1 board's `PICLK` net has two component-pad endpoints:
RPi pad7 and U7 pad12. Its exported IPC-D-356 netlist records these at
lines942 and609 respectively; the KiCad PCB agrees. There is also a via
on this net. This is evidence for the supplied design, not an electrical
measurement of the assembled PCB. The prior M5 pin7 scope test had no
PiStorm receiver load; this step measures the delivered clock with it.

## Measurements

Use the same high-impedance 10x probe, but now probe **PiStorm-side
physical pin7**, after the resistor, relative to PiStorm GND/pin6.
This samples the board's PICLK net. Probe the accessible header or test
point rather than risking a short across the CPLD's fine-pitch legs.

On UART115200 8N1, without flow control, expect:

```text
[MC] CPLD clock delivery v1; AMIGA DISCONNECTED; WR/RD/TCK OPEN
...
[MC] Clock OFF at boot; input baseline ready (JIT)
...
[SH] READY (1/2/3/s/r/h)
```

The kernel's existing "PiStorm bus not enabled" line remains correct:
the payload enables the clock later, but no host bus backend is active.

1. Capture the full startup log. There should be no repeating PICLK
   waveform before an output command.
2. Send `1`. Measure the delivered nominal **1 MHz** at PiStorm pin7.
   Record frequency, duty and LOW/HIGH voltage levels.
3. Send `r`, capture the audit, then send `s`. Confirm the waveform stops.
4. If that first selection works, repeat with `2` (**2 MHz**) and then
   `3` (**10 MHz**), using `r` and `s` for each selection. Stop on a
   missing clock, an unexpected voltage level or a software FAIL, and
   send the available readings/log before changing the link.
5. After a successful JIT run, repeat in interpreter mode if practical:

```text
setenv emu68_mode interpreter
run bootcmd
```

Enter those at the U-Boot prompt after rebooting. Do not use saveenv.
The new clock profile accepts `1`, `2`, `3`, `s`, `r` and `h`. `t` is
ignored. It does not enable any data, selector, WR/RD, reset or JTAG
output. Software readbacks do not verify the physical adapter link;
`PROGRAMMED` is not a CPLD protocol PASS. Raw GPIO/data snapshots may
change when the CPLD starts clocking; the test does not act on them or
interpret them as successful transactions.

The expected active audit fields are unchanged from the isolated test:

| Selection | Master F | Pad1 fields | X5 mux bits23:20 |
| --- | --- | --- | --- |
| 1 MHz | `8700018F` | `85000000` | `2` |
| 2 MHz | `870000C7` | `85000000` | `2` |
| 10 MHz | `87000027` | `85000000` | `2` |

Pad0's lower halfword and unrelated fields are preserved. CLK81 words
remain audit-only: the measured v3 M5 output worked with CLK81_EN
bit31 clear. `s` detaches X5, gates pad1 and master F off, and leaves
X5 as a GPIO input. Detected failures attempt that same cleanup.

## Scope and next step

The aim is delivered clock and stop behavior at the CPLD net, not proof
that the fitted "longer hold" firmware completes bus cycles at these
rates. The fitted firmware remains unchanged; its exact binary identity
is still unverified. After reviewing this capture, the next image can
exercise the existing CPLD protocol with bounded timeouts and controlled
GPIO direction changes, still outside the Amiga. Amiga tests follow
measured bus behavior; this image is not an Amiga accelerator release.

65 host tests passed on2026-12-05, including both clock-delivery payload
modes, all three slow rate selections, stop/failure cleanup, ignored
TMS commands, input preservation and image-profile exclusivity. The
isolated input, PWM v2 and MCLK v3 payloads remain byte-identical to their
releases. Independent FAT extraction, filesystem/script checks,
disassembly and source/gzip verification accompany the image. Connected
CPLD clock-delivery results were received on 2026-12-06: the user said
"It works" and supplied a JIT UART capture with repeated 1/2/10 MHz
selections, matching master/pad fields and multiple STOPPED messages.
This is a user-reported connected-clock success. That message did not
include new numerical frequency, duty or voltage readings, nor repeat
the resistor value/probe placement; those remain the instructed setup.
Interpreter clock delivery was not shown in this capture. The raw log
and bounded observation record are in `build-m5/cpld-clock/uart-working-clock-2026-12-06.txt`
and `hardware-observation-2026-12-06.json`. Original image/source archive
bytes are unchanged. This work is AI-assisted.

Subsequently, on2026-12-06, the user reported good10 MHz output using
command3 on the full direct header, explicitly confirming the pin7
resistor was removed. TCK was reported quiet during startup and clock
output. Direct-header STATUS WRITE passed in both execution modes; see
the [status-write record](bananapi_m5_cpld_write.md). The next
[direct-header clock image](bananapi_m5_direct_clock.md) changes commands
1/2/3 to10/20/25 MHz;20/25 MHz hardware results remain pending.

The next profile is the [read-only CPLD status test](bananapi_m5_cpld_status.md),
still outside the Amiga. Physical29 is the CPLD's **PI_RESET output to
the host**, not a host reset-drive pin; it remains an M5 input.

Reproduce with existing artifacts and tools:

```text
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --cpld-clock --output new-cpld-clock.img
python -B -m unittest discover -s tests -p test_m5*.py
```

See the [isolated MCLK guide](bananapi_m5_mclk_probe.md) for register
sources and actual earlier hardware results. Device references:
[MAX II pin information](https://cdrdv2-public.intel.com/656984/epm240.pdf)
and [MAX II device handbook](https://docs.altera.com/api/khub/documents/EVNBSY8oxDghXeEwnyVZvQ/content).
