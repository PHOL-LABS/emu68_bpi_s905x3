#!/usr/bin/env python3
"""Pure 68k X0-to-AO8 loopback, for an isolated M5 with a 1 kOhm link.

Drives physical contact 16 only. Contact 12 remains an input. Release X0
on success and on detected failure; never enable a PiStorm clock or bus.
Register offsets follow the existing U-Boot G12A pinctrl tables and DT.
"""

import struct

from m5_gpio_probe import SETUP, swap32

# /soc/apb@ff600000/periphs@34400: the parent is APB, not CBUS.
# Also defined as G12A_PERIPHS_BASE in U-Boot's arch-meson/g12a.h.
PERIPHS_BASE = 0xff634400


def make_gpio_loopback(jit=True):
    code = bytearray()
    labels = {}
    fixups = []
    failures = []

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
            words(0x0828, 5, 14)  # Poll the real UART, as in the input probe.
            branch(0x6600, tx)
            words(0x20bc, char << 8, 0)

    def failure(name):
        if name not in failures:
            failures.append(name)
        return "fail_" + name

    def update(base, offset, and_mask, or_mask, name):
        words(0x47e8 | base, offset)  # lea offset(aN),a3: diagnostic address
        words(0x2028 | base, offset)  # move.l offset(aN),d0
        if and_mask != 0xffffffff:
            immediate(0x0280, swap32(and_mask))
        if or_mask:
            immediate(0x0080, swap32(or_mask))
        words(0x2400)  # retain expected value in d2 across failure cleanup
        words(0x2140 | (base << 9), offset)  # move.l d0,offset(aN)
        words(0x2228 | base, offset, 0x2601)  # readback d1; retain in d3
        immediate(0x283c, 0xffffffff)  # d4 = full-register comparison mask
        words(0xb280)  # cmp.l d0,d1
        branch(0x6600, failure(name))

    def release():
        # Always try to release X0 before a terminal UART message, even if a
        # setup readback failed. Do not restore an inherited output direction.
        words(0x202a, 0x58)
        immediate(0x0080, swap32(1))
        words(0x2540, 0x58)

    def sample(name, high):
        # Two separated reads of both pads. This is a functional check with
        # a bounded software settling delay, not a measured timing test.
        for repeat in range(2):
            words(0x323c, 4095)
            delay = name + "_delay_" + str(repeat)
            label(delay)
            branch(0x51c9, delay)  # dbra d1
            for base, offset, bit in ((2, 0x60, 0), (1, 0x28, 8)):
                words(0x47e8 | base, offset)
                words(0x2028 | base, offset, 0x2600)  # retain raw read in d3
                immediate(0x0280, swap32(1 << bit))
                immediate(0x243c, swap32(1 << bit) if high else 0)  # d2
                immediate(0x283c, swap32(1 << bit))  # d4 = sampled bit mask
                words(0xb082)  # cmp.l d2,d0
                branch(0x6600, failure(name))
        message("M5 GPIO loopback " + name + " PASS\r\n")

    immediate(0x203c, 0x8000 if jit else 0)
    words(0x4e7b, 0x0002)  # Standard 68040 CACR; existing JIT/interpreter.
    immediate(0x207c, 0xff803000)  # a0 = AO UART
    immediate(0x227c, 0xff800000)  # a1 = AO pinctrl
    immediate(0x247c, PERIPHS_BASE)  # a2 = APB main peripheral pinctrl
    # Release X0 before UART polling or pinmux changes.
    update(2, 0x58, 0xffffffff, 1, "X0-input")
    message("\r\nM5 GPIO loopback BEGIN (" + ("JIT" if jit else "interpreter") + ")\r\n")
    message("M5 GPIO loopback revision 2; PERIPHS=ff634400\r\n")
    message("M5 GPIO link: pin 16 X0 -- 1k -- pin 12 AO8; disconnect PiStorm\r\n")

    for name, offset, and_mask, or_mask in SETUP:
        update(1, offset, and_mask, or_mask, "AO8-" + name)
    update(2, 0x128, 0xfffffffe, 0, "X0-bias-off")
    update(2, 0x2cc, 0xfffffff0, 0, "X0-mux")
    # With X0's bias off and direction input, the linked AO8 pull-up
    # should bring both pads high. A missing link must fail a later stage.
    sample("inputs", True)
    # Preload the low latch before enabling X0's output driver.
    update(2, 0x5c, 0xfffffffe, 0, "preload-low")
    update(2, 0x58, 0xfffffffe, 0, "X0-output")
    sample("drive-low", False)
    update(2, 0x5c, 0xffffffff, 1, "latch-high")
    sample("drive-high", True)
    update(2, 0x5c, 0xfffffffe, 0, "latch-low")
    sample("drive-low-again", False)
    # Leave the latch LOW, then release the driver. Both input readings
    # must return HIGH through AO8's weak pull-up across the resistor.
    update(2, 0x58, 0xffffffff, 1, "X0-release")
    sample("release", True)
    message("M5 GPIO loopback PASS (" + ("JIT" if jit else "interpreter") + "); X0 left INPUT\r\n")
    branch(0x6000, "halt")

    for name in failures:
        label("fail_" + name)
        release()
        message("M5 GPIO loopback FAIL at " + name + "; X0 input release attempted\r\n")
        branch(0x6000, "diagnostic")
    label("diagnostic")
    message("M5 GPIO loopback revision 2 diagnostic; values in CPU byte order\r\n")
    for text, move in (("reg=", 0x200b), (" expected(BE)=", 0x2002),
                       (" observed(BE)=", 0x2003), (" mask(BE)=", 0x2004)):
        message(text)
        words(move)  # move.l a3/d2/d3/d4,d0
        branch(0x6100, "hex")
    message("\r\n")
    branch(0x6000, "halt")

    # Print d0 as eight hex digits. Only d0/d1/d6 and condition codes change;
    # d2/d3/d4 and a3 retain the failed comparison through cleanup and UART.
    label("hex")
    words(0x7c07)  # moveq #7,d6
    label("hex_digit")
    words(0xe998, 0x2200)  # rol.l #4,d0; move.l d0,d1
    immediate(0x0281, 15)
    words(0x0c01, 9)  # cmpi.b #9,d1
    branch(0x6300, "hex_decimal")  # bls.w
    words(0x0601, 7)
    label("hex_decimal")
    words(0x0601, 48, 0xe099)  # addi.b #'0',d1; ror.l #8,d1
    label("hex_tx")
    words(0x0828, 5, 14)
    branch(0x6600, "hex_tx")
    words(0x2081)  # move.l d1,(a0): real UART FIFO
    branch(0x51ce, "hex_digit")  # dbra d6
    words(0x4e75)
    label("halt")
    branch(0x6000, "halt")

    for offset, target in fixups:
        struct.pack_into(">h", code, offset, labels[target] - offset)
    while len(code) % 4:
        words(0x4e71)
    count = len(code) // 4
    header = struct.pack(">8I", 0x3f3, 0, 1, 0, 0, count, 0x3e9, count)
    return header + code + struct.pack(">I", 0x3f2)
