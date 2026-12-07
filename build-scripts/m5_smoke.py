#!/usr/bin/env python3
"""Generate a relocatable 68k HUNK smoke test, using only standard instructions.

The payload polls the real M5 AO UART. There is no Emu68 debug-port/trap API.
All instruction words and branch fixups are explicit for review without a
separate Amiga assembler. This is a bring-up test, not an ISA conformance suite.
"""

import struct


def make_smoke(jit=True):
    code = bytearray()
    labels = {}
    branches = []

    def words(*values):
        code.extend(struct.pack(">" + "H" * len(values), *values))

    def label(name):
        labels[name] = len(code)

    def branch(opcode, target):
        words(opcode, 0)
        branches.append((len(code) - 2, target))

    def compare(register, expected):
        words(0x0c80 | register, expected >> 16, expected & 0xffff)  # cmpi.l #n,Dn
        branch(0x6600, "fail")  # bne.w

    def message(text):
        for char in text.encode("ascii"):
            label("tx_" + str(len(code)))
            target = "tx_" + str(len(code))
            # Little-endian status bit 21 is byte +14, bit 5.
            words(0x0828, 5, 14)  # btst #5,14(a0)
            branch(0x6600, target)  # bne.w (FIFO full)
            # 32-bit UART FIFO writes are little-endian on the physical bus.
            words(0x20bc, char << 8, 0)  # move.l #bswap32(char),(a0)

    words(0x203c, 0, 0x8000 if jit else 0)  # move.l #CACR_IE,d0
    words(0x4e7b, 0x0002)  # movec d0,cacr (standard 68040 register)
    words(0x7000, 0x7209)  # moveq #0,d0; moveq #9,d1
    label("sum")
    words(0x5280)  # addq.l #1,d0
    branch(0x51c9, "sum")  # dbra d1,sum
    compare(0, 10)
    words(0x7407, 0xc4fc, 9)  # moveq #7,d2; mulu.w #9,d2
    compare(2, 63)
    words(0x7664, 0x86fc, 4)  # moveq #100,d3; divu.w #4,d3
    compare(3, 25)
    words(0x48e7, 0xf000, 0x4280, 0x4cdf, 0x000f)  # movem, clear, restore d0-d3
    compare(0, 10)
    branch(0x6100, "subroutine")  # bsr.w
    compare(0, 11)
    words(0x207c, 0xff80, 0x3000)  # movea.l #real AO UART,a0
    message("\r\nM5 68k smoke PASS (" + ("JIT" if jit else "interpreter") + ")\r\n")
    label("done")
    branch(0x6000, "done")
    label("fail")
    words(0x207c, 0xff80, 0x3000)
    message("\r\nM5 68k smoke FAIL\r\n")
    branch(0x6000, "done")
    label("subroutine")
    words(0x5280, 0x4e75)  # addq.l #1,d0; rts

    for offset, target in branches:
        struct.pack_into(">h", code, offset, labels[target] - offset)
    while len(code) % 4:
        words(0x4e71)  # nop
    count = len(code) // 4
    # HUNK_HEADER, no resident libraries, one code hunk; no relocations needed.
    header = struct.pack(">8I", 0x3f3, 0, 1, 0, 0, count, 0x3e9, count)
    return header + code + struct.pack(">I", 0x3f2)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--interpreter", action="store_true")
    args = parser.parse_args()
    with args.output.open("xb") as output:
        output.write(make_smoke(not args.interpreter))
