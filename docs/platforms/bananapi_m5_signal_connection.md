# M5 to classic PiStorm2K signal adapter

The user manages board power and has declined further power-rail tests.
This procedure therefore covers signals and firmware only. Both boards
need their intended operating power and common ground during the test.
PiStorm remains outside the Amiga for this first connected-signal stage.

For standalone operation of the supplied v2.1 board with its onboard
regulators fitted, supply 5 V and ground; a separate M5 3.3 V feed is
not needed. M5 physical contact 2 (+5 V) can feed PiStorm PWR contact 1,
with M5 ground/contact 6 to PiStorm PWR contact 2. If supplying 5 V via
PiStorm's RPi connector contacts 2/4 instead, H4 must connect PI_+5V to
the board's +5V net. RPi contacts 1/17 do not supply the logic VCC net
in the supplied PCB; the onboard regulators provide its required rails.
PWR contacts 3/4 are regulator/core rail connections, not an instruction
to inject M5 3.3 V. This standalone feed must not join an Amiga supply.

The complete assembly map is
[`bananapi_m5_pistorm2k_signals.csv`](bananapi_m5_pistorm2k_signals.csv),
also presented in the main [platform guide](bananapi_m5.md#bus-routing-and-clock).
It uses physical header numbers in separate columns for the two boards.
The PiStorm endpoint names were checked against the supplied custom v2.1
PCB, and the M5 GPIO names against the manufacturer's pin table. The
data bank is deliberately X0-X15. This is an adapter assembly reference,
not a claim of validated bus timing or a working Amiga connection.

The CSV `stage` column identifies what to connect now:

- `input_probe` and `input_probe_1k_series`: the two routes below.
- `later_bus`: prepare these adapter routes, but leave them disconnected
  during this first input test. The M5 bus backend is not enabled yet.
- `leave_open`: no connection in this stage, including the CPLD clock.
  The clock route is a reserved candidate, not an established clock source.

Do not fit a straight-through 40-pin cable. It would place the proposed
M5 PWM_E output on PiStorm WR instead of PICLK. The CSV intentionally
contains no power wiring. Keep the existing CPLD firmware and JTAG
selection jumpers unchanged.

## First connected signal: GPIO24 / TMS

Remove the previous M5 X0-to-AO8 loopback resistor. With power off, wire:

```text
        BANANA PI M5                    PISTORM RPi HEADER

physical pin 12 (AO8 input) ---[ 1 kOhm ]--- physical pin 18 (GPIO24/TMS)
physical pin  6 (GND)      ---------------- physical pin  6 (GND)

All other SIGNAL wires: disconnected, especially PICLK, WR, RD and RESET.
Power connections: managed separately by the user.
```

PiStorm contact 18 is on its Raspberry Pi connector, not the four-pin
JTAG connector. On the supplied PCB it reaches TMS via the default
TMS jumper's 1-2 bridge. R2 supplies the external pull-up to VCC. A cut,
rerouted or differently populated board can give different results.
This test does not change those components or toggle TCK.

## Input-probe image

Use `emu68-bananapi-m5-pistorm-input.img`, not the old input/pull-up image
or the X0 output loopback image. It reuses the same tested ARM kernel
and runs a separate pure 68k payload. It configures only AO8 as an input,
samples with weak pull-down then weak pull-up, and disables its bias at
completion. There are no GPIO output-latch writes, CPLD clock, strobes,
reset, bus transactions or programming commands.

For comparison, boot the new image once with the TMS signal disconnected
and once connected through the resistor. Power off between wiring changes.
The expected disconnected baseline is:

```text
M5 PiStorm AO8 pull-down LOW
M5 PiStorm AO8 pull-up HIGH
M5 PiStorm input probe COMPLETE; AO8 INPUT, bias OFF
```

With a powered classic board's normal R2 pull-up and default TMS route,
the expected connected readings are HIGH/HIGH. These are expectations,
not results measured on the user's board. The probe reports raw levels;
it does not select a board model or print a bus PASS. HIGH/HIGH alone
does not identify PiStorm2K separately from original classic PiStorm.
LOW/LOW, LOW/HIGH, HIGH/LOW or UNSTABLE should be reported verbatim,
without changing wiring or enabling the bus to force a desired result.

Send both UART logs. Interpreter selection uses the existing U-Boot
commands `setenv emu68_mode interpreter` and `run bootcmd` on a separate
boot. Software setup/readback failure prints the affected stage and
attempts input/bias-off cleanup before halting.

To build the container with the existing artifacts:

```sh
python3 build-scripts/make_m5_image.py \
  --kernel build-m5/cpu-affinity/Emu68.img \
  --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb \
  --bootloader build-m5/fip/u-boot.bin.sd.bin \
  --pistorm-probe \
  --output build-m5/pistorm-input/emu68-bananapi-m5-pistorm-input.img
```

The image is 128 MiB and can be written with Win32 Disk Imager. The
packaging option is mutually exclusive with the earlier test payloads.
It has no new toolchain dependency, ISA extension or ARM service.

This work is AI-assisted. Host checks and design-file agreement do not
replace measurements of connected hardware. CPLD clock and bus timing
validation remain necessary before claiming Amiga support.
