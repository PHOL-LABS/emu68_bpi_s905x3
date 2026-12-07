#!/usr/bin/env python3
"""Input-only classic PiStorm GPIO24/TMS route probe on M5 AO8.

Connect physical M5 12 to PiStorm RPi 18 through 1 kOhm, plus ground.
All accesses are ordinary 68k instructions to real GPIO/UART registers.
No clock, strobe, reset, output latch or CPLD programming operation.
"""

import struct

from m5_gpio_probe import swap32


def make_pistorm_probe(jit=True):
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
            words(0x0828, 5, 14)
            branch(0x6600, tx)
            words(0x20bc, char << 8, 0)

    def update(offset, and_mask, or_mask, name):
        words(0x2029, offset)
        if and_mask != 0xffffffff:
            immediate(0x0280, swap32(and_mask))
        if or_mask:
            immediate(0x0080, swap32(or_mask))
        words(0x2340, offset, 0x2229, offset, 0xb280)
        branch(0x6600, "fail_" + name)
        failures.append(name)

    def sample(name):
        # Two samples separated by bounded settling loops; an unstable pair
        # is reported as such, rather than labelled a board or a failure.
        for repeat in range(2):
            words(0x323c, 4095)
            delay = name + "_delay_" + str(repeat)
            label(delay)
            branch(0x51c9, delay)
            words(0x2029, 0x28)
            immediate(0x0280, swap32(1 << 8))
            if repeat == 0:
                words(0x2400)  # first reading in d2
        words(0xb082)
        branch(0x6600, name + "_unstable")
        words(0x4a80)  # tst.l d0
        branch(0x6600, name + "_high")
        message("M5 PiStorm AO8 " + name + " LOW\r\n")
        branch(0x6000, name + "_done")
        label(name + "_high")
        message("M5 PiStorm AO8 " + name + " HIGH\r\n")
        branch(0x6000, name + "_done")
        label(name + "_unstable")
        message("M5 PiStorm AO8 " + name + " UNSTABLE\r\n")
        label(name + "_done")

    immediate(0x203c, 0x8000 if jit else 0)
    words(0x4e7b, 0x0002)
    immediate(0x207c, 0xff803000)
    immediate(0x227c, 0xff800000)
    update(0x24, 0xffffffff, 1 << 8, "input")
    update(0x30, ~(1 << 8) & 0xffffffff, 0, "bias-off-start")
    update(0x18, 0xfffffff0, 0, "mux")
    message("\r\nM5 PiStorm input probe BEGIN (" + ("JIT" if jit else "interpreter") + ")\r\n")
    message("M5 link: pin 12 AO8 -- 1k -- PiStorm RPi pin 18 GPIO24/TMS\r\n")
    message("M5 inputs only; no CPLD clock, reset or bus cycles\r\n")
    update(0x2c, ~(1 << 8) & 0xffffffff, 0, "pull-down")
    update(0x30, 0xffffffff, 1 << 8, "bias-on")
    sample("pull-down")
    # Disable bias before changing its direction; retain input direction.
    update(0x30, ~(1 << 8) & 0xffffffff, 0, "bias-off-change")
    update(0x2c, 0xffffffff, 1 << 8, "pull-up")
    update(0x30, 0xffffffff, 1 << 8, "bias-up-on")
    sample("pull-up")
    update(0x30, ~(1 << 8) & 0xffffffff, 0, "bias-off-end")
    message("M5 PiStorm input probe COMPLETE; AO8 INPUT, bias OFF\r\n")
    branch(0x6000, "halt")

    for name in failures:
        label("fail_" + name)
        # Attempt input/bias-off cleanup before a potentially blocked UART.
        words(0x2029, 0x24)
        immediate(0x0080, swap32(1 << 8))
        words(0x2340, 0x24, 0x2029, 0x30)
        immediate(0x0280, swap32(~(1 << 8) & 0xffffffff))
        words(0x2340, 0x30)
        message("M5 PiStorm input setup FAIL at " + name + "; cleanup attempted\r\n")
        branch(0x6000, "halt")
    label("halt")
    branch(0x6000, "halt")

    for offset, target in fixups:
        struct.pack_into(">h", code, offset, labels[target] - offset)
    while len(code) % 4:
        words(0x4e71)
    count = len(code) // 4
    header = struct.pack(">8I", 0x3f3, 0, 1, 0, 0, count, 0x3e9, count)
    return header + code + struct.pack(">I", 0x3f2)
