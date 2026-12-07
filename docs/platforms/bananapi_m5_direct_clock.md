# Banana Pi M5 direct-header clock qualification v2

This image provides continuous nominal 10, 20, 25 and 200 MHz on physical7/PICLK
with the currently tested full40-contact direct M5-to-PiStorm connection.
**PiStorm stays outside the Amiga.** No new wiring, resistor, CPLD firmware
or kernel change is needed. Power remains user-managed.

The preceding standalone test passed STATUS writes in JIT and interpreter
mode on this direct connection. The user confirmed good10 MHz output with
the pin7 resistor removed and quiet TCK during startup/clock output and
the isolated bias checks. On2026-12-06 the user subsequently reported
commands1/2 (10/20 MHz) definitely working and25 MHz possibly working.
No additional numeric readings, UART log or execution mode accompanied
that message. The new200 MHz selection is an operating-clock candidate;
its pad delivery, CPLD operation and Amiga timing are unverified.

## Clock-v2 hardware observation received2026-12-06

The subsequent user UART capture shows JIT selections10/20/25/200/25 MHz,
READY after each, then STOPPED and READY. At nominal200 MHz the active
audit is `MCLK_F=87000001`, `PAD_CTRL0=85000000`, `X5_MUX=00200000`;
after returning to25 MHz the master word is `8700000F`. These are the
intended register configurations. The initial clock state is OFF.

The user reports a visible sine-like trace with AC coupling at4 ns timing
and a trace near the middle with DC coupling, and says it works even at
200 MHz. They explicitly leave exact parameters unknown. This supports
observed activity with the200 MHz configuration; the25 MHz-bandwidth
scope does not establish frequency, logic levels, duty or signal integrity.
Only JIT mode appears in this capture; no new interpreter result is inferred.

The complete normalized UART and bounded observation record are
`build-m5/direct-clock-v2/uart-working-clock-v2-2026-12-06.txt` and
`hardware-observation-working-clock-v2-2026-12-06.json`. Original image,
payload and source archive bytes remain unchanged. The next
[combined standalone CPLD checks](bananapi_m5_cpld_checks.md) exercise
functional behavior at nominal200 MHz; PiStorm stays outside the Amiga.

## Image and commands

Flash `build-m5/direct-clock-v2/emu68-bananapi-m5-direct-clock-v2.img` with
Win32DiskImager, then boot with the same direct connection and AO UART
at 115200 8N1. The raw image is128 MiB. Check the distinct banner:

```text
[MC] Direct-header clock v2; AMIGA DISCONNECTED; JTAG INPUT
[MC] Clock OFF at boot; input baseline ready (JIT)
[MC] 1=10MHz 2=20MHz 3=25MHz 4=200MHz nominal; s=stop/p7 input
[MC] 4=operating-clock candidate; 25MHz scope cannot verify it
[SH] READY (1/2/3/4/s/r/h)
```

| Command | Action | Master-F divisor |
|---|---|---|
| `1` | Continuous nominal10 MHz | 40 |
| `2` | Continuous nominal20 MHz | 20 |
| `3` | Continuous nominal25 MHz | 16 |
| `4` | Continuous nominal200 MHz operating-clock candidate | 2 |
| `r` | GPIO snapshot and clock-register audit | No rate change |
| `s` | Gate master F and pad1 off; release physical7 to input | Clock stopped |
| `h` | Help | No rate change |

The older CPLD clock image used1/2/3 for1/2/10 MHz. Direct-header v1 used
10/20/25 MHz; **v2 preserves those selections and adds4 for200 MHz**.
The v1 image and source archive remain unchanged in `build-m5/direct-clock`.
Unlike STATUS WRITE, the clock runs continuously after each selection.
There is no `w`, `p` or `t` operation. Legacy snapshot text about OPEN pins
is static, not a connection detector.

## One measurement batch

1. Keep the existing full matching-pin direct connection outside the
   Amiga. Use the same probe placement as the passing10 MHz measurement:
   PiStorm-side physical7 relative to nearby GND6, high-impedance10x probe
   and short ground. Do not connect a second clock source.
2. At READY send `3`, then `r`, then `s`. Record the25 MHz frequency,
   indicated levels and stop behavior. Commands1/2 remain available for
   comparison; their earlier success does not need another full batch.
3. Send `4`, then `r`, then `s`. Expect `MCLK1 /2; nominal 200MHz`,
   a register audit, then STOPPED and READY. Send all UART output including
   initial preflight words. Do not interpret a missing or distorted trace
   on the25 MHz scope as a200 MHz clock measurement.
4. Confirm TMS remains HIGH and TCK quiet during boot and clock output as
   in the preceding direct-header trial. Stop on FAIL, unexpected strobe
   activity or an unstable output; retain the UART diagnostics.
5. If commands3/4 and stop remain responsive without FAIL in JIT, repeat
   `3/r/s` and `4/r/s` in interpreter mode after interrupting U-Boot:

   ```text
   setenv emu68_mode interpreter
   run bootcmd
   ```

Expected periods are100,50,40 and5 ns respectively, with approximately50%
duty from the even divisors. A25 MHz scope provides useful lower-rate
observations but cannot verify200 MHz frequency, duty, voltage or clock
integrity. Register readback proves configuration only. A suitable
high-bandwidth scope/probe or sufficiently rated counter could establish
frequency; a counter alone cannot assess waveform quality. No new test
equipment is assumed available for this batch.

At command4 the audited words must satisfy `MCLK_F & 0xc700ffff ==
0x87000001` and `PAD_CTRL0 & 0xe7ff0000 == 0x85000000`; these select
FCLK_DIV5, master divide2, master F at pad1, pad divide1, and both gates.
Unmasked bits are preserved. X5 pinmux selects function2. The normal
guards and readback checks still apply; do not treat PROGRAMMED as a
functional CPLD PASS. This profile never pulses WR or RD.

## Implementation and validation limits

This ordinary68k payload reuses SM1 master F, FCLK_DIV5 nominal400 MHz,
pad1 and X5 function2, with even divisors40/20/16/2. It checks readback and
the inherited PLL/pad guards before attaching the clock. It does not
retune the PLL or write the problematic audio CLK81 enable register.
The route follows the
[vendor SM1 clock definitions](https://github.com/khadas/common_drivers/blob/khadas-vims-5.15.y/sound/soc/amlogic/auge/clks/clk-sm1.c).
Register details and earlier measured results are in the
[MCLK guide](bananapi_m5_mclk_probe.md).

The200 MHz choice matches `setup_gpclk()` in the
[existing classic backend](../../src/pistorm/ps_classic_protocol.c),
while the [reference RTL](https://github.com/captain-amygdala/pistorm/blob/88937a623bb71e849c596c86bece4649d815f8e8/rtl/pistorm.v)
uses `PI_CLK` as `c200m`. The requested output follows nominal400 MHz /2;
neither the register definitions nor that arithmetic proves the M5 pad's
high-frequency electrical performance. Vendor source and the latest
bounded user rate report are archived with this release.

All28 header GPIO direction bits stay INPUT with bias OFF; only physical7
is routed to a clock peripheral while active. Data, selectors, WR, RD,
reset feedback and JTAG remain inputs. There are no GPIO output-latch
writes, software bus strobes, STATUS writes or CPLD programming. Pad mux
and clock gates do change. The U-Boot preflight applies the existing
input/mux setup; earlier vendor boot stages are outside its control.
The user's previous quiet-startup observations apply to the tested setup,
not all possible boot firmware. Failure cleanup attempts clock-off and
input release; an MMIO fault can prevent successful cleanup.

106 host tests passed on2026-12-06, covering both payload modes, all four
divisors, rate changes, input preservation, ignored bus commands,
PLL/pad refusal,200-to10 MHz switching and failure/stop cleanup. The earlier
input/PWM/MCLK/CPLD read/write payloads remain byte-identical; this
direct-header profile advances to v2. Packaging checks disassembly, independent FAT
extraction/filesystem consistency, script CRC/syntax, source archive
hashes and gzip round-trip. These checks are not hardware results.

The kernel/DTB/U-Boot are reused; build ID remains
`6260e2c6d5e4bfecca9492630b5fc5cb70f85c95`. The source snapshot, release
recipe, SHA256SUMS and provenance accompany the image. This is AI-assisted
work. Reproduce using the existing toolchain:

```text
python -B -m unittest discover -s tests -p test_m5*.py
python3 -B build-scripts/make_m5_image.py --kernel build-m5/cpu-affinity/Emu68.img --dtb build-m5/cpu-affinity/emu68-bananapi-m5.dtb --bootloader build-m5/straight-header/u-boot.bin.sd.bin --direct-clock --output new-direct-clock.img
```

Step5 is the M5 classic bus backend with bounded timeouts and direction/
strobe checks. Command4 supplies its intended200 MHz clock configuration;
the next functional image can exercise standalone status/data/feedback at
that rate. Source configuration and these functional checks provide
different evidence, and neither replaces electrical clock qualification.
We can implement the backend while pad-delivery verification remains
pending. First powered Amiga testing then proceeds under reset, followed
by ROM/vector reads, RAM/byte-lane/IPL tests and a Kickstart boot attempt.
No Amiga-ready claim follows from this clock-only image.
