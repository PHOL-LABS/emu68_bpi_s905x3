#!/usr/bin/env python3
"""Generate bounded, staged 68040 checks for the real M5 UART.

No assembler is needed to generate this HUNK. These explicit standard 68k
words are independently disassembled during release validation. This is a
bring-up payload, not a full ISA, FPU or multicore coherency test suite.
"""

import struct


def make_cpu_checks(jit=True):
    code = bytearray()
    labels = {}
    fixups = []
    stage = "flags"

    def words(*values):
        code.extend(struct.pack(">" + "H" * len(values), *values))

    def label(name):
        if name in labels:
            raise ValueError("Duplicate label: " + name)
        labels[name] = len(code)

    def relative(opcode, target):
        words(opcode, 0)
        fixups.append((len(code) - 2, target))

    def compare(register, expected):
        expected &= 0xffffffff
        words(0x0c80 | register, expected >> 16, expected & 0xffff)  # cmpi.l #n,Dn
        relative(0x6600, "fail_" + stage)

    def message(text):
        for char in text.encode("ascii"):
            tx = "tx_" + str(len(code))
            label(tx)
            words(0x0828, 5, 14)  # btst #5,14(a0): real little-endian UART TX-full
            relative(0x6600, tx)
            words(0x20bc, char << 8, 0)  # move.l #bswap32(char),(a0)

    def snapshot_ccr():
        words(0x42c1, 0x0241, 0x001f)  # move.w ccr,d1; andi.w #31,d1

    mode = "JIT" if jit else "interpreter"
    words(0x203c, 0, 0x8000 if jit else 0, 0x4e7b, 0x0002)  # CACR: as in original smoke
    words(0x207c, 0xff80, 0x3000)  # a0 = real AO UART
    message("\r\nM5 CPU checks BEGIN (" + mode + ")\r\n")

    message("M5 CPU flags BEGIN\r\n")
    words(0x7200, 0x70ff, 0x5280)  # d1=0; d0=-1; addq.l #1,d0
    snapshot_ccr()
    compare(0, 0)
    compare(1, 0x15)  # X,Z,C
    words(0x203c, 0x7fff, 0xffff, 0x5280)  # signed overflow
    snapshot_ccr()
    compare(0, 0x80000000)
    compare(1, 0x0a)  # N,V
    words(0x7000, 0x5380)  # subq.l #1,d0: borrow
    snapshot_ccr()
    compare(0, 0xffffffff)
    compare(1, 0x19)  # X,N,C
    words(0x203c, 0x1234, 0x56ff, 0x5200)  # addq.b: upper register bits preserved
    snapshot_ccr()
    compare(0, 0x12345600)
    compare(1, 0x15)
    words(0x203c, 0x1234, 0xffff, 0x5240)  # addq.w: upper register bits preserved
    snapshot_ccr()
    compare(0, 0x12340000)
    compare(1, 0x15)
    message("M5 CPU flags PASS\r\n")

    stage = "integer"
    message("M5 CPU integer BEGIN\r\n")
    words(0x74f9, 0xc5fc, 9)  # moveq #-7,d2; muls.w #9,d2
    compare(2, -63)
    words(0x769b, 0x87fc, 4)  # divs.w: -101 / 4 = quotient -25, remainder -1
    compare(3, 0xffffffe7)
    words(0x7000, 0x720f)
    label("integer_loop")
    words(0x5280)
    relative(0x51c9, "integer_loop")  # dbra d1: 16 iterations
    compare(0, 16)
    words(0x48e7, 0xf000, 0x4280, 0x4cdf, 0x000f)  # MOVEM save/restore d0-d3
    compare(0, 16)
    compare(2, -63)
    relative(0x6100, "subroutine")
    compare(0, 17)
    message("M5 CPU integer PASS\r\n")

    stage = "memory"
    message("M5 CPU memory BEGIN\r\n")
    relative(0x43fa, "scratch")  # lea scratch(pc),a1
    words(0x237c, 0x1122, 0x3344, 1)  # move.l #0x11223344,1(a1): odd address
    words(0x2029, 1)
    compare(0, 0x11223344)
    words(0x7000, 0x1029, 1)  # first byte proves big-endian layout
    compare(0, 0x11)
    words(0x3029, 2)
    compare(0, 0x2233)
    words(0x337c, 0xa1b2, 7, 0x3029, 7)  # word at odd address
    compare(0, 0xa1b2)
    words(0x137c, 0x00c3, 8, 0x3029, 7)  # byte overwrite preserves adjacent byte
    compare(0, 0xa1c3)
    message("M5 CPU memory PASS\r\n")

    stage = "exceptions"
    message("M5 CPU exceptions BEGIN\r\n")
    words(0x4e7a, 0x6801)  # movec vbr,d6: save existing standard CPU register
    relative(0x43fa, "vectors")
    relative(0x45fa, "unexpected_exception")
    words(0x200a, 0x323c, 255)  # d0=handler; d1=vector count-1
    label("fill_vectors")
    words(0x22c0)  # move.l d0,(a1)+
    relative(0x51c9, "fill_vectors")
    relative(0x43fa, "vectors")
    relative(0x45fa, "trap_handler")
    words(0x234a, 128, 0x2009, 0x4e7b, 0x0801)  # vector 32; movec d0,vbr
    words(0x7e00, 0x7a00, 0x4e40)  # d7=0; d5=0; trap #0
    compare(7, 1)
    compare(5, 0x0080)  # format-0 frame, vector byte offset 32*4
    message("M5 CPU exceptions PASS\r\n")

    stage = "FPU"
    message("M5 CPU FPU BEGIN\r\n")
    words(0xf23c, 0x4000, 0, 7)  # fmove.l #7,fp0
    words(0xf23c, 0x4022, 0, 5)  # fadd.l #5,fp0
    words(0xf23c, 0x4023, 0, 3)  # fmul.l #3,fp0
    words(0xf23c, 0x4028, 0, 2)  # fsub.l #2,fp0
    words(0xf23c, 0x4020, 0, 2)  # fdiv.l #2,fp0
    words(0xf200, 0x6000)  # fmove.l fp0,d0: exact result 17
    compare(0, 17)
    message("M5 CPU FPU PASS\r\n")

    stage = "code-cache"
    message("M5 CPU code-cache BEGIN\r\n")
    relative(0x43fa, "modified_code")
    words(0x4e91)  # jsr (a1): populate instruction/JIT cache
    compare(0, 1)
    words(0x32bc, 0x7002)  # replace moveq #1,d0 with moveq #2,d0
    words(0xf478, 0xf498)  # cpusha dc; cinva ic: standard 68040 coherency sequence
    words(0x4e91)
    compare(0, 2)
    words(0x4e7b, 0x6801)  # restore original VBR
    message("M5 CPU code-cache PASS\r\n")
    message("M5 CPU checks PASS (" + mode + ")\r\n")
    label("done")
    relative(0x6000, "done")

    for name in ("flags", "integer", "memory", "exceptions", "FPU", "code-cache"):
        label("fail_" + name)
        message("\r\nM5 CPU checks FAIL at " + name + "\r\n")
        relative(0x6000, "done")
    label("unexpected_exception")
    message("\r\nM5 CPU checks FAIL unexpected exception\r\n")
    relative(0x6000, "done")
    label("subroutine")
    words(0x5280, 0x4e75)
    label("trap_handler")
    words(0x3a2f, 6, 0x5287, 0x4e73)  # move.w 6(sp),d5; addq.l #1,d7; rte
    label("modified_code")
    words(0x7001, 0x4e75)
    while len(code) % 4:
        words(0x4e71)
    label("scratch")
    code.extend(bytes(16))
    label("vectors")
    code.extend(bytes(256 * 4))

    for offset, target in fixups:
        struct.pack_into(">h", code, offset, labels[target] - offset)
    count = len(code) // 4
    header = struct.pack(">8I", 0x3f3, 0, 1, 0, 0, count, 0x3e9, count)
    return header + code + struct.pack(">I", 0x3f2)
