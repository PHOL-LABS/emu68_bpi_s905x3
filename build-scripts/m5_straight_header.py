#!/usr/bin/env python3
"""Straight-header input monitor: real GPIO and AO UART, ordinary 68k only."""

import struct

from m5_gpio_probe import swap32

# Physical addresses resolved from APB ff600000/periphs@34400 and the
# G12A bank/pinmux tables. Do not use the unrelated CBUS parent here.
BANKS = (
    ("X", 0xff634460, 0x000fffff, 2),
    ("AO", 0xff800028, 0x00000790, 3),
    ("H", 0xff63446c, 0x00000020, 4),
    ("A", 0xff634488, 0x0000c000, 5),
)
SETUP = (
    ("X-input", 0xff634458, 0x000fffff, True),
    ("AO-input", 0xff800024, 0x00000790, True),
    ("H-input", 0xff634464, 0x00000020, True),
    ("A-input", 0xff634480, 0x0000c000, True),
    ("X-bias-off", 0xff634528, 0x000fffff, False),
    ("AO-bias-off", 0xff800030, 0x00000790, False),
    ("H-bias-off", 0xff63452c, 0x00000020, False),
    ("A-bias-off", 0xff634534, 0x0000c000, False),
    ("X-mux0", 0xff6346cc, 0xffffffff, False),
    ("X-mux1", 0xff6346d0, 0xffffffff, False),
    ("X-mux2", 0xff6346d4, 0x0000ffff, False),
    ("AO-mux0", 0xff800014, 0xf00f0000, False),
    ("AO-mux1", 0xff800018, 0x00000fff, False),
    ("H-mux", 0xff6346ec, 0x00f00000, False),
    ("A-mux", 0xff6346f8, 0xff000000, False),
)
# Physical contact, PiStorm role, bank index in BANKS, bank-relative bit.
SIGNALS = (
    (3, "SELECT0", 0, 17), (5, "SELECT1", 0, 18), (7, "PICLK_OPEN", 0, 5),
    (8, "SD6", 0, 12), (10, "SD7", 0, 13), (11, "SD9", 0, 3),
    (12, "SD10", 1, 8), (13, "TDI_OPEN", 0, 4), (15, "SD14", 0, 7),
    (16, "SD15", 0, 0), (18, "TMS_OPEN", 0, 1), (19, "SD2", 0, 8),
    (21, "SD1", 0, 9), (22, "TDO_OPEN", 0, 2), (23, "SD3", 0, 11),
    (24, "SD0", 0, 10), (26, "WR_OPEN", 0, 16), (27, "TXN", 3, 14),
    (28, "IPL_ZERO", 3, 15), (29, "RESET_OPEN", 0, 14), (31, "RD_OPEN", 0, 15),
    (32, "SD4", 0, 19), (33, "SD5", 0, 6), (35, "SD11", 1, 7),
    (36, "SD8", 2, 5), (37, "TCK_OPEN", 1, 9), (38, "SD12", 1, 10),
    (40, "SD13", 1, 4),
)

# /soc/cbus@ffd00000/pwm@1a000. C uses the first channel of the C/D pair.
# This is a different bus from the pin controller at APB ff634400.
PWM_C = 0xffd1a000
PWM_MISC_CD = PWM_C + 8
PWM_C_FIELDS = 0x1400ff35  # C constant/invert, gate/divider/source, DS/PWM enable
X5_MUX = 0x00f00000

# SM1 audio block: use master F, routed to MCLK pad1 and X5 function2.
HIU_AUDIO_GATE = 0xff63c144
FIX_PLL0 = 0xff63c2a0
FIX_PLL1 = 0xff63c2a4
AUDIO_RESET_LEVEL = 0xffd01088  # reset base1004 + level7c + bank2*4
MCLK_F = 0xff66001c
MCLK_PAD = 0xff660020
MCLK_FIELDS = 0xc700ffff  # gate, force-XTAL, parent, divider
# S905X3/SM1 pad1 is a separate composite clock, not the G12A 6:4 mux.
# Vendor clk-sm1.c: mux26:24, N+1 divider23:16, gate31. Force-XTAL30
# and alternate control29 are cleared to use that normal clock path.
MCLK_PAD_FIELDS = 0xe7ff0000
AUDIO_CLK81_EN = 0xff660034
MCLK_AUDIT = (("FIX0", FIX_PLL0), ("FIX1", FIX_PLL1),
              ("AUDIO_GATE", HIU_AUDIO_GATE), ("RESET_LEVEL2", AUDIO_RESET_LEVEL),
              ("MCLK_F", MCLK_F), ("PAD_CTRL0", MCLK_PAD),
              ("AUDIO_CLK81_CTRL", 0xff660030), ("AUDIO_CLK81_EN", AUDIO_CLK81_EN),
              ("Z8_MUX", 0xff6346c4), ("A11_MUX", 0xff6346f8),
              ("X5_MUX", 0xff6346cc))


def make_straight_preflight(cpld_clock=False):
    """U-Boot's existing setexpr/mw/itest commands; abort on any failed step."""
    lines = ["echo [SH] " + ("CPLD clock preflight v1 - KEEP WR RD TCK OPEN" if cpld_clock else
                            "Straight-header preflight v1 - KEEP CLOCK AND STROBES OPEN"),
             "echo [SH] Inherited direction, bias and mux registers before changes"]
    for name, address, _, _ in SETUP:
        lines += ["echo [SH] BEFORE " + name, f"md.l 0x{address:08x} 1"]
    for name, address, mask, set_bits in SETUP:
        operation = "|" if set_bits else "&"
        operand = mask if set_bits else (~mask & 0xffffffff)
        expected = mask if set_bits else 0
        lines += [
            f"if setexpr.l sh_word *0x{address:08x} &&",
            f"   setexpr.l sh_word ${{sh_word}} '{operation}' 0x{operand:08x} &&",
            f"   mw.l 0x{address:08x} ${{sh_word}} 1 &&",
            f"   setexpr.l sh_check *0x{address:08x} &&",
            f"   setexpr.l sh_check ${{sh_check}} '&' 0x{mask:08x} &&",
            f"   itest.l ${{sh_check}} == 0x{expected:08x}; then",
            "    true",
            "else",
            "    echo [SH] PREFLIGHT FAIL " + name + " - kernel will not start",
            "    exit",
            "fi",
        ]
    lines += ["echo [SH] U-Boot INPUTS READY - no output-latch or clock writes"]
    return "\n".join(lines) + "\n"


def make_straight_header(jit=True, clock_probe=False, mclk_probe=False, cpld_clock=False, direct_clock=False):
    if clock_probe and mclk_probe:
        raise ValueError("Select one clock route")
    if cpld_clock and not mclk_probe:
        raise ValueError("CPLD clock profile requires the MCLK route")
    if direct_clock and not (mclk_probe and cpld_clock):
        raise ValueError("Direct clock profile requires the CPLD MCLK route")
    code = bytearray()
    labels = {}
    fixups = []

    def words(*values):
        code.extend(struct.pack(">" + "H" * len(values), *values))

    def immediate(opcode, value):
        words(opcode, value >> 16, value & 0xffff)

    def label(name):
        labels[name] = len(code)

    def branch(opcode, target):
        words(opcode, 0)
        fixups.append((len(code) - 2, target))

    def message(text):
        for char in text.encode("ascii"):
            tx = "tx_" + str(len(code))
            label(tx)
            words(0x0828, 5, 14)
            branch(0x6600, tx)
            words(0x20bc, char << 8, 0)

    def delay(name):
        words(0x323c, 4095)
        label(name)
        branch(0x51c9, name)

    def update(address, mask, set_bits, stage):
        immediate(0x2e3c, stage)  # d7: failing stage, if any
        immediate(0x227c, address)
        words(0x2011)  # move.l (a1),d0
        immediate(0x0080 if set_bits else 0x0280,
                  swap32(mask if set_bits else ~mask & 0xffffffff))
        words(0x2400, 0x2280, 0x2611, 0x2003, 0xb580)  # expected, store, observed, xor
        immediate(0x283c, swap32(mask))  # d4 comparison mask
        immediate(0x0280, swap32(mask))
        branch(0x6600, "failure")

    def raw_read(address, register):
        immediate(0x2039 | (register << 9), address)

    def bit_test(register, hardware_bit):
        cpu_bit = (3 - hardware_bit // 8) * 8 + hardware_bit % 8
        words(0x0800 | register, cpu_bit)

    immediate(0x203c, 0x8000 if jit else 0)
    words(0x4e7b, 0x0002)
    immediate(0x207c, 0xff803000)
    if mclk_probe:
        immediate(0x247c, 0)  # a2: audio-register access is not ready yet
    for stage, (_, address, mask, set_bits) in enumerate(SETUP, 1):
        update(address, mask, set_bits, stage)
    if mclk_probe:
        update(PWM_MISC_CD, 0x8005, False, 23)
        message("\r\n[MC] " + ("Direct-header clock v2; AMIGA DISCONNECTED; JTAG INPUT" if direct_clock else
                                "CPLD clock delivery v1; AMIGA DISCONNECTED; WR/RD/TCK OPEN" if cpld_clock else
                                "Pin7 MCLK1 scope probe v3; PICLK/WR/RD/TCK OPEN") + "\r\n")
        message("[MC] Enabling audio APB gate and releasing audio reset\r\n")
        update(HIU_AUDIO_GATE, 1, True, 40)
        update(AUDIO_RESET_LEVEL, 2, True, 41)
        # Native U-Boot and both 68k engines could not latch CLK81_EN bit31
        # on the test M5. The vendor SM1 MCLK composite path does not use
        # that register; retain it as an audit word, not a boot prerequisite.
        # Root, master F, pad1 and pinmux readback checks remain mandatory.
        immediate(0x247c, 1)
        message("[MC] CLK81_EN audit-only; inherited MCLK_F=")
        raw_read(MCLK_F, 0)
        branch(0x6100, "hex_hw")
        message("\r\n")
        update(MCLK_F, 1 << 31, False, 42)
        update(MCLK_PAD, 1 << 31, False, 58)
        message("[MC] Clock OFF at boot; input baseline ready (" + ("JIT" if jit else "interpreter") + ")\r\n")
    elif clock_probe:
        update(PWM_MISC_CD, 0x8005, False, 23)
        message("\r\n[CK] Pin7 PWM_C scope probe v2 (" + ("JIT" if jit else "interpreter") + ")\r\n")
        message("[CK] KEEP p7 DISCONNECTED from PiStorm; WR/RD/TCK open\r\n")
        message("[CK] Clock OFF at boot; only commands 1/2 select PWM_C output\r\n")
    else:
        message("\r\n[SH] Straight-header input monitor v1 (" + ("JIT" if jit else "interpreter") + ")\r\n")
    message("[SH] 28 header GPIOs INPUT; bias OFF; no bus clock or strobes\r\n")
    branch(0x6100, "report")
    if not cpld_clock:
        branch(0x6100, "tms")
    branch(0x6100, "help")
    label("ready")
    message("[SH] READY " + ("(1/2/3/4/s/r/h)" if direct_clock else "(1/2/3/s/r/h)" if cpld_clock else "(r/t/h)") + "\r\n")
    label("command")
    words(0x0828, 4, 14)  # RX empty: physical status bit 20
    branch(0x6600, "command")
    words(0x2028, 4)  # 32-bit read from real UART RX FIFO
    immediate(0x0280, 0xff000000)
    commands = [("r", "do_report"), ("h", "do_help")]
    if not cpld_clock:
        commands.insert(1, ("t", "do_tms"))
    if clock_probe or mclk_probe:
        commands += [("1", "clock_1"), ("2", "clock_2"), ("s", "clock_stop")]
    if mclk_probe:
        commands += [("3", "clock_3")]
    if direct_clock:
        commands += [("4", "clock_4")]
    for char, destination in commands:
        immediate(0x0c80, ord(char) << 24)
        branch(0x6700, destination)
    branch(0x6000, "command")
    for destination, subroutine in (("do_report", "report"), ("do_tms", "tms"), ("do_help", "help")):
        label(destination)
        branch(0x6100, subroutine)
        branch(0x6000, "ready")

    label("report")
    for _, address, _, register in BANKS:
        raw_read(address, register)
    delay("snapshot_delay")
    words(0x7e00)  # changed-bank bitmap in d7
    for index, (_, address, mask, register) in enumerate(BANKS):
        raw_read(address, 0)
        words(0xb180 | register << 9)  # eor.l dN,d0
        immediate(0x0280, swap32(mask))
        branch(0x6700, "bank_stable_" + str(index))
        immediate(0x0087, 1 << index)
        label("bank_stable_" + str(index))
    if mclk_probe:
        message("[MC] SCOPE ONLY: p7 may be MCLK1 output; snapshots do not measure frequency\r\n")
    elif clock_probe:
        message("[CK] SCOPE ONLY: p7 may be PWM output; snapshots do not measure frequency\r\n")
    message("[SH] RAW ")
    for name, _, _, register in BANKS:
        message(name + "=")
        words(0x2000 | register)
        branch(0x6100, "hex_hw")
        message(" ")
    message("CHANGED_BANKS=")
    words(0x2007)
    branch(0x6100, "hex")
    message("\r\n")
    # Pack the existing classic multiplexed data word from the actual pads.
    words(0x7e00)
    for pin, name, bank, bit in SIGNALS:
        if name.startswith("SD"):
            bit_test(BANKS[bank][3], bit)
            branch(0x6700, "sd_low_" + str(pin))
            immediate(0x0087, 1 << int(name[2:]))
            label("sd_low_" + str(pin))
    message("[SH] SD16=")
    words(0x2007)
    branch(0x6100, "hex")
    message("\r\n")
    for pin, name, bank, bit in SIGNALS:
        if mclk_probe:
            break  # Compact snapshot leaves room for clock audit/guards.
        message(f"[SH] p{pin:02d} {name}=")
        bit_test(BANKS[bank][3], bit)
        branch(0x6700, "pin_low_" + str(pin))
        message("1\r\n")
        branch(0x6000, "pin_done_" + str(pin))
        label("pin_low_" + str(pin))
        message("0\r\n")
        label("pin_done_" + str(pin))
    message("[SH] SNAPSHOT COMPLETE; OPEN pins may float\r\n")
    if mclk_probe:
        for name, address in MCLK_AUDIT:
            message("[MC] " + name + "=")
            raw_read(address, 0)
            branch(0x6100, "hex_hw")
            message("\r\n")
    words(0x4e75)

    label("tms")
    for index, high in enumerate((False, True)):
        update(0xff634528, 2, False, 16 + index * 3)
        update(0xff6344f0, 2, high, 17 + index * 3)  # X pull direction
        update(0xff634528, 2, True, 18 + index * 3)
        for repeat in range(2):
            delay(f"tms_delay_{index}_{repeat}")
            raw_read(0xff634460, 0)
            immediate(0x0280, swap32(2))
            if not repeat:
                words(0x2400)
        words(0xb082)
        branch(0x6600, "tms_unstable_" + str(index))
        words(0x4a80)
        branch(0x6600, "tms_high_" + str(index))
        message("[SH] TMS_X1 " + ("pull-up" if high else "pull-down") + "=LOW\r\n")
        branch(0x6000, "tms_done_" + str(index))
        label("tms_high_" + str(index))
        message("[SH] TMS_X1 " + ("pull-up" if high else "pull-down") + "=HIGH\r\n")
        branch(0x6000, "tms_done_" + str(index))
        label("tms_unstable_" + str(index))
        message("[SH] TMS_X1 " + ("pull-up" if high else "pull-down") + "=UNSTABLE\r\n")
        label("tms_done_" + str(index))
    update(0xff634528, 2, False, 22)
    message("[SH] TMS COMPLETE; X1 INPUT, bias OFF\r\n")
    words(0x4e75)
    label("help")
    message("[SH] UART: " + ("r=snapshot h=help; no TMS test or bus commands" if cpld_clock else
                                "r=snapshot t=TMS weak-bias test h=help") + "\r\n")
    if clock_probe:
        message("[CK] 1=nominal 1MHz 2=nominal 2MHz s=stop+release p7\r\n")
        message("[CK] Expected rates assume XTAL=24MHz; measure on scope\r\n")
    if mclk_probe:
        message("[MC] 1=10MHz 2=20MHz 3=25MHz 4=200MHz nominal; s=stop/p7 input\r\n" if direct_clock else
                "[MC] 1=1MHz 2=2MHz 3=10MHz nominal; s=stop/p7 input\r\n")
        if direct_clock:
            message("[MC] 4=operating-clock candidate; 25MHz scope cannot verify it\r\n")
        message("[MC] Assumes FCLK_DIV5=400MHz; send all audit words and scope readings\r\n")
    words(0x4e75)

    if mclk_probe:
        # Direct profile also exposes the classic backend's200MHz target.
        # No PLL frequency fields are changed; pad delivery needs hardware validation.
        rates = ((1, 40), (2, 20), (3, 16), (4, 2)) if direct_clock else ((1, 400), (2, 200), (3, 40))
        for choice, divisor in rates:
            label("clock_" + str(choice))
            update(0xff634458, 1 << 5, True, 44)
            update(0xff6346cc, X5_MUX, False, 45)
            update(MCLK_PAD, 1 << 31, False, 59)
            update(MCLK_F, 1 << 31, False, 46)
            # Refuse to reroute MCLK1 while another pad already selects it.
            for address, mask, forbidden in ((0xff6346c4, 15, 4),
                                              (0xff6346f8, 15 << 12, 2 << 12)):
                raw_read(address, 0)
                immediate(0x0280, swap32(mask))
                immediate(0x0c80, swap32(forbidden))
                branch(0x6700, "route_conflict")
            immediate(0x2e3c, 43)
            immediate(0x227c, FIX_PLL0)
            words(0x2611, 0x2003)
            immediate(0x243c, swap32(0x90000000))  # lock+enable, reset clear
            immediate(0x283c, swap32(0xb0000000))
            immediate(0x0280, swap32(0xb0000000))
            words(0xb082)
            branch(0x6600, "failure")
            update(FIX_PLL1, 1 << 22, True, 47)  # FCLK_DIV5 gate only
            update(MCLK_F, MCLK_FIELDS, False, 48)
            update(MCLK_F, (7 << 24) | (divisor - 1), True, 49)
            update(MCLK_PAD, MCLK_PAD_FIELDS, False, 50)
            update(MCLK_PAD, 5 << 24, True, 51)  # master F, pad divide1
            update(MCLK_F, 1 << 31, True, 52)
            update(MCLK_PAD, 1 << 31, True, 60)
            update(0xff6346cc, 2 << 20, True, 53)
            message(f"[MC] PROGRAMMED p7 MCLK1 /{divisor}; nominal {400//divisor}MHz\r\n")
            message("[MC] Registers verified; measure waveform. r=audit s=stop\r\n")
            branch(0x6000, "ready")
        label("route_conflict")
        message("[MC] REFUSED: another MCLK1 pad is selected; p7 input, F disabled\r\n")
        branch(0x6000, "ready")
        label("clock_stop")
        update(0xff634458, 1 << 5, True, 54)
        update(0xff6346cc, X5_MUX, False, 55)
        update(MCLK_PAD, 1 << 31, False, 61)
        update(MCLK_F, 1 << 31, False, 56)
        message("[MC] STOPPED; p7 GPIO INPUT, master F disabled\r\n")
        branch(0x6000, "ready")
    elif clock_probe:
        # Detach the pad while programming. No GPIO output latch writes;
        # GPIO direction remains input even while the peripheral owns p7.
        # With constant mode disabled each field generates N+1 clock ticks.
        # Vendor pwm_meson.c subtracts one from each desired half-period;
        # the user's v1 measurements (12/12, 6/6) agree with that behaviour.
        for choice, count in ((1, 11), (2, 5)):
            label("clock_" + str(choice))
            update(0xff634458, 1 << 5, True, 24)
            update(0xff6346cc, X5_MUX, False, 25)
            update(PWM_MISC_CD, PWM_C_FIELDS, False, 26)
            update(PWM_C, 0xffffffff, False, 27)
            update(PWM_C, count << 16 | count, True, 28)
            update(PWM_MISC_CD, 0x8000, True, 29)  # XTAL source0, divide1
            update(PWM_MISC_CD, 1, True, 30)
            update(0xff6346cc, 4 << 20, True, 31)  # PWM_C on GPIOX_5
            message(f"[CK] PROGRAMMED p7 PWM_C nominal {choice}MHz; counter={count:04X}{count:04X}\r\n")
            message("[CK] Registers verified; waveform NOT measured. Type s to stop\r\n")
            branch(0x6000, "ready")
        label("clock_stop")
        update(0xff634458, 1 << 5, True, 32)
        update(0xff6346cc, X5_MUX, False, 33)
        update(PWM_MISC_CD, 0x8005, False, 34)
        message("[CK] STOPPED; p7 GPIO INPUT, PWM_C disabled\r\n")
        branch(0x6000, "ready")

    label("failure")
    words(0x2a09)  # preserve failed register address in d5 across cleanup
    if clock_probe or mclk_probe:
        for address, mask, set_bits in ((0xff634458, 1 << 5, True),
                                       (0xff6346cc, X5_MUX, False),
                                       (PWM_MISC_CD, 0x8005, False)):
            immediate(0x227c, address)
            words(0x2011)
            immediate(0x0080 if set_bits else 0x0280,
                      swap32(mask if set_bits else ~mask & 0xffffffff))
            words(0x2280)
        message("[CK] Clock-off/p7-input cleanup attempted\r\n")
    if mclk_probe:
        words(0x200a, 0x4a80)  # move.l a2,d0; tst.l d0
        branch(0x6700, "skip_audio_cleanup")
        for address in (MCLK_PAD, MCLK_F):
            immediate(0x227c, address)
            words(0x2011)
            immediate(0x0280, swap32(0x7fffffff))
            words(0x2280)
        label("skip_audio_cleanup")
        message("[MC] Master-F-off cleanup attempted if audio access was ready\r\n")
    for _, address, mask, set_bits in SETUP[:8]:
        immediate(0x227c, address)
        words(0x2011)
        immediate(0x0080 if set_bits else 0x0280,
                  swap32(mask if set_bits else ~mask & 0xffffffff))
        words(0x2280)
    message("[SH] GPIO FAIL; input/bias-off cleanup attempted\r\n[SH] stage=")
    words(0x2007)
    branch(0x6100, "hex")
    message(" reg=")
    words(0x2005)
    branch(0x6100, "hex")
    for name, register in ((" expected=", 2), (" observed=", 3), (" mask=", 4)):
        message(name)
        words(0x2000 | register)
        branch(0x6100, "hex_hw")
    message("\r\n")
    label("halt")
    branch(0x6000, "halt")

    label("hex_hw")
    words(0xe058, 0x4840, 0xe058)  # bswap32: ror.w #8; swap; ror.w #8
    label("hex")
    words(0x7c07)
    label("hex_digit")
    words(0xe998, 0x2200)
    immediate(0x0281, 15)
    words(0x0c01, 9)
    branch(0x6300, "hex_decimal")
    words(0x0601, 7)
    label("hex_decimal")
    words(0x0601, 48, 0xe099)
    label("hex_tx")
    words(0x0828, 5, 14)
    branch(0x6600, "hex_tx")
    words(0x2081)
    branch(0x51ce, "hex_digit")
    words(0x4e75)

    for offset, target in fixups:
        struct.pack_into(">h", code, offset, labels[target] - offset)
    while len(code) % 4:
        words(0x4e71)
    count = len(code) // 4
    return struct.pack(">8I", 0x3f3, 0, 1, 0, 0, count, 0x3e9, count) + code + struct.pack(">I", 0x3f2)
