# Straight-through 2x20 interposer

[Connector drawing with the open contacts marked](bananapi_m5_straight_header.svg)

This proposal responds to the user's preference for detachable 2.54 mm
male-to-female 2x20 rails, with selected contacts interrupted. It is an
alternative to the earlier remapped X0-X15 adapter, not an instruction
to attach the existing images to a whole straight-through header. No
connected-hardware validation exists for this layout yet. An explicit
input-only firmware profile is now available: see the
[straight-header test image guide](bananapi_m5_straight_header_test.md).
Power management remains with the user.

## Why a second map is possible

The M5 and PiStorm do not assign the same functions to corresponding
header contacts. That prevents using the current remapped firmware with
a straight connection; it does not, by itself, prevent implementing a
different GPIO backend for that physical layout. Ordinary GPIO lines
can be assigned their actual PiStorm protocol roles in software.

The earlier adapter kept all 16 data bits on one M5 bank for simpler
reads, writes and direction changes. A straight-through data bus instead
spans X, AO and H banks. The backend must collect/scatter bits and switch
direction across three controllers while preserving the existing CPLD
protocol. Actual overhead and turnaround timing remain unmeasured.
No CPLD firmware change or new Emu68 instruction is proposed.

Endpoint references are the supplied custom PiStorm2K v2.1 PCB and the
[manufacturer's M5 GPIO table](https://docs.banana-pi.org/en/BPI-M5/BananaPi_BPI-M5).

## Physical pin to physical pin mapping

Every row below assumes equal contact numbers on both connectors:

| Physical contact | PiStorm role/net | M5 GPIO |
|---:|---|---|
| 24 | SD0 | X10 |
| 21 | SD1 | X9 |
| 19 | SD2 | X8 |
| 23 | SD3 | X11 |
| 32 | SD4 | X19 |
| 33 | SD5 | X6 |
| 8 | SD6 | X12 |
| 10 | SD7 | X13 |
| 36 | SD8 | H5 |
| 11 | SD9 | X3 |
| 12 | SD10 | AO8 |
| 35 | SD11 | AO7 |
| 38 | SD12 | AO10 |
| 40 | SD13 | AO4 |
| 15 | SD14 | X7 |
| 16 | SD15 | X0 |
| 3 | Register selector bit 0 / SA2 | X17 |
| 5 | Register selector bit 1 / SA1 | X18 |
| 26 | WR / SWE | X16 |
| 31 | RD / SOE | X15 |
| 29 | Protocol reset / SA0 | X14 |
| 27 | Transaction in progress / AUX0 | A14 |
| 28 | IPL zero / AUX1 | A15 |
| 7 | CPLD clock / PICLK | X5 |
| 13 | JTAG TDI_PIN | X4 |
| 18 | JTAG TMS_PIN / GPIO24 candidate strap | X1 |
| 22 | JTAG TDO_PIN | X2 |
| 37 | JTAG TCK_PIN | AO9 |

Upstream G12A pinctrl also lists a PWM_C route on X5/contact 7. That is
a possible route to investigate for this profile, not evidence that it
can supply the actual required CPLD clock. The earlier PWM_E/contact 26
candidate would meet WR on a straight header and must not be used there
as a clock. Keep an independently selectable external PICLK route.

## Interposer breakpoints

Use individually removable links on a small interposer rather than
permanently changing the PiStorm PCB or its CPLD firmware. The rail
arrangement should preserve pin 1 orientation and prevent an offset of
one contact. Labels must distinguish physical numbers from GPIO names.

| Contacts | Suggested provision | Initial state for the input-only profile |
|---|---|---|
| 7 | PICLK disconnect, test point, alternate clock-source input | Open |
| 26, 31, 29 | Separate WR, RD and RESET disconnect links | Open |
| 13, 18, 22, 37 | Separate JTAG disconnect links | Open; 18 enabled only for the new X1 input test |
| 1, 17 | 3.3 V contacts | Initially isolated; may pass through if the assembled board matches the supplied v2.1 PCB, where only these two pads share this net |
| 2, 4 | 5 V contacts | User's selected power arrangement; avoid joining independent supplies |
| 6, 9, 14, 20, 25, 30, 34, 39 | Grounds | Connected |
| Remaining data/select/status contacts | Straight-through routes | For group connection after the input-only profile and startup pad states have been checked |

Conceptually, each controlled contact has a break that can be bridged:

```text
M5 pin N ----o [removable link] o---- PiStorm pin N
             accessible test points
```

The data, select and status connections can therefore remain together
on one adapter. No permanent loose-wire harness is required. Links are
changed with power off. Bring-up with a tall header does not establish
signal quality for the final high-frequency PICLK; keep its eventual
route short and check the actual clock at the CPLD input.

## Bring-up stages

1. Use only the explicit STRAIGHT HEADER image for this layout. It sets
   all 28 header GPIOs to inputs and reports the data/select/status lines.
2. First boot without PiStorm and check inherited bootloader pad states,
   including alternate functions;
   configuring inputs only after reaching a 68k payload is not proof
   of input mode throughout boot.
3. After reviewing that capture, attach the prepared bridge with the
   documented contacts open and repeat the input snapshot. The clock,
   WR, RD and RESET links stay open.
4. The new strap test uses X1/physical 18. The earlier AO8 test on
   physical 12 would sample SD10 on this adapter, not GPIO24/TMS.
5. Add output/turnaround and protocol tests in groups after observing the
   inputs. Resolve and measure PICLK before enabling normal bus cycles.

The old X0/AO8 output loopback must also not be run with this adapter:
it would drive SD15. This profile only monitors inputs; it does not
implement active bus cycles. Electrical and bus
timing measurements are still required before claiming Amiga support.

This proposal is AI-assisted; there are no new measured hardware results.
