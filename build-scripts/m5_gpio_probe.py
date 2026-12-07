#!/usr/bin/env python3
"""Pure 68k GPIOAO_8 input/pull-up probe, for an isolated M5 first.

This programs one pin's input enable, mux and weak bias. It never writes
the AO output latch. All MMIO accesses are standard 68k instructions to
real hardware, with masks byte-swapped for the little-endian peripheral.
"""

import struct

# Offsets from AO base 0xff800000, masks expressed in peripheral byte order.
# AO GPIO direction: 1=input. Program input before switching the mux to GPIO.
# Derived from upstream G12A AO bank/pinmux tables and the M5 board DT.
SETUP = (
    ("input", 0x24, 0xffffffff, 0x00000100),
    ("mux", 0x18, 0xfffffff0, 0),
    ("pull", 0x2c, 0xffffffff, 0x00000100),
    ("pullen", 0x30, 0xffffffff, 0x00000100),
)


def swap32(value):
    return struct.unpack(">I", struct.pack("<I", value))[0]


def make_gpio_probe(jit=True):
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
            words(0x0828, 5, 14)  # UART TX-full, little-endian status bit 21
            branch(0x6600, tx)
            words(0x20bc, char << 8, 0)

    immediate(0x203c, 0x8000 if jit else 0)
    words(0x4e7b, 0x0002)  # movec d0,cacr
    immediate(0x207c, 0xff803000)  # a0 = real UART
    immediate(0x227c, 0xff800000)  # a1 = real AO register block
    message("\r\nM5 GPIO probe BEGIN (" + ("JIT" if jit else "interpreter") + ")\r\n")
    message("M5 GPIO target: AO8 / header pin 12; isolate PiStorm\r\n")

    for name, offset, and_mask, or_mask in SETUP:
        words(0x2029, offset)  # move.l offset(a1),d0: preserve unrelated pins
        if and_mask != 0xffffffff:
            immediate(0x0280, swap32(and_mask))  # andi.l
        if or_mask:
            immediate(0x0080, swap32(or_mask))  # ori.l
        words(0x2340, offset)  # move.l d0,offset(a1)
        words(0x2229, offset, 0xb280)  # readback d1; cmp.l d0,d1
        branch(0x6600, "fail_" + name)

    message("M5 GPIO AO8 input+pullup READY\r\n")
    words(0x78ff)  # moveq #-1,d4: force the first sample to be reported
    label("sample")
    words(0x2029, 0x28)  # GPIO input register, AO8 is bit 8 in little-endian word
    immediate(0x0280, swap32(1 << 8))
    words(0x2400, 0x323c, 4095)  # keep sample in d2; bounded software delay
    label("delay")
    branch(0x51c9, "delay")
    words(0x2029, 0x28)
    immediate(0x0280, swap32(1 << 8))
    words(0xb082)  # cmp.l d2,d0
    branch(0x6600, "sample")  # require two matching samples
    words(0xb084)  # cmp.l d4,d0
    branch(0x6700, "sample")  # only report a changed level
    words(0x2800)  # move.l d0,d4
    branch(0x6600, "high")
    message("M5 GPIO AO8 LOW\r\n")
    branch(0x6000, "sample")
    label("high")
    message("M5 GPIO AO8 HIGH\r\n")
    branch(0x6000, "sample")

    for name, _, _, _ in SETUP:
        label("fail_" + name)
        message("M5 GPIO setup FAIL at " + name + "\r\n")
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
