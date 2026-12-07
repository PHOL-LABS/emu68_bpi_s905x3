#!/usr/bin/env python3
"""Bounded classic PiStorm status read; ordinary 68k and real M5 GPIO only."""

import struct

from m5_gpio_probe import swap32
from m5_straight_header import (BANKS, SETUP, SIGNALS, HIU_AUDIO_GATE,
                               AUDIO_RESET_LEVEL, FIX_PLL0, FIX_PLL1,
                               MCLK_F, MCLK_PAD, MCLK_FIELDS, MCLK_PAD_FIELDS,
                               PWM_MISC_CD, X5_MUX)

X_OUT = 0xff63445c
X_DIR = 0xff634458
RD = 1 << 15
WR = 1 << 16
SELECT = (1 << 17) | (1 << 18)
CONTROL = RD | WR | SELECT
DATA_X = sum(1 << bit for _, name, bank, bit in SIGNALS if name.startswith("SD") and bank == 0)
DATA_AO = sum(1 << bit for _, name, bank, bit in SIGNALS if name.startswith("SD") and bank == 1)
DATA_H = 1 << 5
DATA_PULL = ((0xff6344f0, 0xff634528, DATA_X),
             (0xff80002c, 0xff800030, DATA_AO),
             (0xff6344f4, 0xff63452c, DATA_H))
# AO's GPIO window starts at 0x24: direction index0, output index4,
# input index1. Output is therefore 0x34, not 0x20. G12A bank table.
DATA_BANKS = ((X_DIR, X_OUT, DATA_X, 0),
              (0xff800024, 0xff800034, DATA_AO, 1),
              (0xff634464, 0xff634468, DATA_H, 2))
DATA_PATTERNS = (0, 0xffff, 0xaaaa, 0x5555) + tuple(1 << bit for bit in range(16)) + tuple(0xffff ^ (1 << bit) for bit in range(16))
ROM_READ_ADDRESSES = (tuple(range(0xf80000, 0xf80020, 2)) +
                      (0xf81000, 0xf90000, 0xfffffe, 0, 2, 4, 6))


def make_cpld_status(jit=True, data_turnaround=False, status_write=False, operating_checks=False, amiga_reset=False, rom_read=False):
    if sum(bool(option) for option in (data_turnaround,status_write,operating_checks,amiga_reset,rom_read)) > 1:
        raise ValueError("Select one test profile")
    if operating_checks:
        data_turnaround = status_write = True
    if amiga_reset or rom_read:
        status_write = True
    data_outputs = data_turnaround or status_write
    code = bytearray()
    labels, fixups = {}, []

    def words(*values):
        code.extend(struct.pack(">" + "H" * len(values), *values))

    def immediate(op, value):
        words(op, value >> 16, value & 65535)

    def label(name):
        labels[name] = len(code)

    def branch(op, target):
        words(op, 0)
        fixups.append((len(code) - 2, target))

    def message(text):
        for char in text.encode("ascii"):
            tx = "tx_" + str(len(code))
            label(tx)
            words(0x0828, 5, 14)
            branch(0x6600, tx)
            words(0x20bc, char << 8, 0)

    def update(address, mask, set_bits, stage):
        immediate(0x2e3c, stage)
        immediate(0x227c, address)
        words(0x2011)
        immediate(0x0080 if set_bits else 0x0280,
                  swap32(mask if set_bits else ~mask & 0xffffffff))
        words(0x2400, 0x2280, 0x2611, 0x2003, 0xb580)
        immediate(0x283c, swap32(mask))
        immediate(0x0280, swap32(mask))
        branch(0x6600, "failure")

    def unchecked_update(address, mask, set_bits):
        immediate(0x227c, address)
        words(0x2011)
        immediate(0x0080 if set_bits else 0x0280,
                  swap32(mask if set_bits else ~mask & 0xffffffff))
        words(0x2280)

    def read(address, register=0):
        immediate(0x2039 | register << 9, address)

    def delay(name):
        words(0x323c, 4095)
        label(name)
        branch(0x51c9, name)

    def check_word(register, expected, mask, stage):
        words(0x2000 | register, 0xe058, 0x4840, 0xe058, 0x2600)
        immediate(0x2e3c, stage)
        immediate(0x227c, 0)  # reg=0 denotes the assembled logical SD16 word
        immediate(0x243c, swap32(expected))
        immediate(0x283c, swap32(mask))
        words(0xb580)
        immediate(0x0280, swap32(mask))
        branch(0x6600, "failure")

    def check_input(address, mask, expected, stage):
        immediate(0x2e3c, stage)
        immediate(0x227c, address)
        words(0x2611, 0x2003)
        immediate(0x243c, swap32(expected))
        immediate(0x283c, swap32(mask))
        words(0xb580)
        immediate(0x0280, swap32(mask))
        branch(0x6600, "failure")

    immediate(0x203c, 0x8000 if jit else 0)
    words(0x4e7b, 2)
    immediate(0x207c, 0xff803000)
    immediate(0x247c, 0)  # a2: audio cleanup allowed after root checks
    for stage, (_, address, mask, setting) in enumerate(SETUP, 1):
        update(address, mask, setting, stage)
    update(PWM_MISC_CD, 0x8005, False, 23)
    message("\r\n" + ("[RR] DiagROM bus v1; AUTO RESET HOLD; JTAG INPUT\r\n" if rom_read else
                        "[AR] Amiga reset-hold v1; STATUS0 ONLY; JTAG INPUT\r\n" if amiga_reset else
                        "[PB] Classic checks v1; 200MHz nominal; AMIGA DISCONNECTED; JTAG INPUT\r\n" if operating_checks else
                        "[PW] Classic status write v1; AMIGA DISCONNECTED; TCK OPEN\r\n" if status_write else
                        "[PT] Classic data turnaround v1; AMIGA DISCONNECTED; TCK OPEN\r\n" if data_turnaround else
                        "[PS] Classic status read v1; AMIGA DISCONNECTED; TCK OPEN\r\n"))
    update(HIU_AUDIO_GATE, 1, True, 40)
    update(AUDIO_RESET_LEVEL, 2, True, 41)
    immediate(0x247c, 1)
    update(MCLK_F, 1 << 31, False, 42)
    update(MCLK_PAD, 1 << 31, False, 58)
    message("[RR] Asserting CPLD RESET/HALT before READY\r\n" if rom_read else
            "[AR] Clock OFF; hold external /RESET through startup\r\n" if amiga_reset else
            "[PB] Clock OFF; p=status0/2/0 + 36 patterns + status read\r\n" if operating_checks else
            "[PW] Clock OFF; data INPUT; w writes STATUS 0/2/0 at 10MHz\r\n" if status_write else
            "[PT] Clock OFF; data INPUT; p runs 36 patterns then status read\r\n" if data_turnaround else
            "[PS] Clock OFF; data INPUT; p runs one 10MHz status read\r\n")
    if rom_read:
        immediate(0x267c, 2)  # assertion-only automatic startup phase
        branch(0x6000, "probe_setup")
    branch(0x6100, "report")
    branch(0x6100, "help")
    label("ready")
    message("[RR] READY (p/m/a/r/s/h)\r\n" if rom_read else "[AR] READY (p/r/s/h)\r\n" if amiga_reset else "[PB] READY (p/r/s/h)\r\n" if operating_checks else "[PW] READY (w/r/s/h)\r\n" if status_write else "[PS] READY (p/r/s/h)\r\n")
    label("command")
    words(0x0828, 4, 14)
    branch(0x6600, "command")
    words(0x2028, 4)
    immediate(0x0280, 0xff000000)
    for char, destination in ((("w" if status_write and not (operating_checks or amiga_reset or rom_read) else "p"), "probe"), ("r", "do_report"), ("s", "stop"), ("h", "do_help")):
        immediate(0x0c80, ord(char) << 24)
        branch(0x6700, destination)
    if rom_read:
        immediate(0x0c80, ord("m") << 24)
        branch(0x6700, "ram_command")
        immediate(0x0c80, ord("a") << 24)
        branch(0x6700, "assert_command")
    branch(0x6000, "command")
    for destination, subroutine in (("do_report", "report"), ("do_help", "help"), ("stop", "cleanup")):
        label(destination)
        branch(0x6100, subroutine)
        branch(0x6000, "ready")

    if rom_read:
        label("ram_command")
        words(0x200a)
        immediate(0x0c80, 3)
        branch(0x6700, "ram_allowed")
        message("[RR] RAM REFUSED; run p and compare ROM first\r\n")
        branch(0x6000, "ready")
        label("ram_allowed")
        immediate(0x267c, 1)
        branch(0x6000, "probe_setup")
        label("assert_command")
        immediate(0x267c, 2)
        branch(0x6000, "probe_setup")
    label("probe")
    if rom_read:
        immediate(0x267c, 0)  # A3: requested ROM(0) or RAM(1) phase
        label("probe_setup")
    message(("[RR] PROBE BEGIN (" if rom_read else "[AR] ASSERT/STATUS BEGIN (" if amiga_reset else "[PB] CHECKS BEGIN (" if operating_checks else "[PW] STATUS WRITE BEGIN (" if status_write else "[PT] DATA TURNAROUND BEGIN (" if data_turnaround else "[PS] STATUS BEGIN (") + ("JIT" if jit else "interpreter") + ")\r\n")
    if status_write:
        immediate(0x247c, 1)  # audio ready; 2 below records LOW release feedback
    # Preload RD/WR low and STATUS selector=3 while still inputs. Only
    # these four control pins ever become outputs; PI_RESET is an input.
    update(X_OUT, CONTROL, False, 62)
    update(X_OUT, SELECT, True, 63)
    update(X_DIR, CONTROL, False, 64)
    for address, mask, forbidden in ((0xff6346c4, 15, 4), (0xff6346f8, 15 << 12, 2 << 12)):
        read(address)
        immediate(0x0280, swap32(mask))
        immediate(0x0c80, swap32(forbidden))
        branch(0x6700, "route_conflict")
    immediate(0x2e3c, 43)
    immediate(0x227c, FIX_PLL0)
    words(0x2611, 0x2003)
    immediate(0x243c, swap32(0x90000000))
    immediate(0x283c, swap32(0xb0000000))
    immediate(0x0280, swap32(0xb0000000))
    words(0xb082)
    branch(0x6600, "failure")
    update(FIX_PLL1, 1 << 22, True, 47)
    update(MCLK_F, MCLK_FIELDS, False, 48)
    update(MCLK_F, (7 << 24) | (1 if operating_checks or amiga_reset or rom_read else 39), True, 49)
    update(MCLK_PAD, MCLK_PAD_FIELDS, False, 50)
    update(MCLK_PAD, 5 << 24, True, 51)
    update(MCLK_F, 1 << 31, True, 52)
    update(MCLK_PAD, 1 << 31, True, 60)
    update(0xff6346cc, 2 << 20, True, 53)
    for stage, (pull, enable, mask) in enumerate(DATA_PULL, 65):
        update(pull, mask, True, stage)
        update(enable, mask, True, stage + 10)
    delay("pre_settle")
    branch(0x6100, "sample_data")
    message("[PS] PRE RD=0 SD16=")
    words(0x2007)
    branch(0x6100, "hex")
    message("\r\n")
    check_word(7, 0xffff, 0xffff, 70)
    if status_write:
        check_input(0xff634488, 1 << 14, 0, 122)  # TXN must be idle
        for phase, value in enumerate((0,) if amiga_reset or rom_read else (0, 2, 0)):
            message(f"[PW] Writing STATUS={value:04X}\r\n")
            update(X_OUT, RD | WR, False, 113)
            for bank_index, (_, output, mask, bank) in enumerate(DATA_BANKS):
                packed = sum(1 << bit for _, name, signal_bank, bit in SIGNALS
                             if signal_bank == bank and name.startswith("SD") and value & (1 << int(name[2:])))
                update(output, mask, False, 110 + bank_index)
                if packed:
                    update(output, packed, True, 110 + bank_index)
            for bank_index, (direction, _, mask, _) in enumerate(DATA_BANKS):
                update(direction, mask, False, 114 + bank_index)
            delay("write_setup_" + str(phase))
            branch(0x6100, "sample_data")
            check_word(7, value, 0xffff, 117 + phase)
            update(X_OUT, WR, True, 120)
            delay("write_high_" + str(phase))
            update(X_OUT, WR, False, 121)
            delay("write_hold_" + str(phase))
            for bank_index, (direction, _, mask, _) in enumerate(DATA_BANKS):
                update(direction, mask, True, 96 + bank_index)
            delay("write_release_" + str(phase))
            branch(0x6100, "sample_data")
            check_word(7, 0xffff, 0xffff, 99)
            check_input(0xff634488, 1 << 14, 0, 122)
            if value == 0:
                check_input(0xff634460, 1 << 14, 1 << 14, 123 + phase)
                message("[PW] ASSERT feedback p29=HIGH; TXN=LOW\r\n")
            else:
                read(0xff634460)
                immediate(0x0280, swap32(1 << 14))
                branch(0x6600, "release_high")
                immediate(0x247c, 2)
                message("[PW] RELEASE feedback p29=LOW; TXN=LOW\r\n")
                branch(0x6000, "release_observed")
                label("release_high")
                message("[PW] RELEASE feedback p29=HIGH; TXN=LOW\r\n")
                label("release_observed")
    if data_turnaround:
        # RD/WR remain low and STATUS stays selected. The CPLD is not
        # requested to latch any pattern; verify the physical input pads.
        for bank_index, (_, output, mask, _) in enumerate(DATA_BANKS):
            update(output, mask, False, 90 + bank_index)
        for bank_index, (direction, _, mask, _) in enumerate(DATA_BANKS):
            update(direction, mask, False, 93 + bank_index)
        for index, pattern in enumerate(DATA_PATTERNS):
            immediate(0x2a3c, pattern)  # d5 logical pattern survives MMIO helpers
            for bank_index, (_, output, mask, bank) in enumerate(DATA_BANKS):
                packed = sum(1 << bit for _, name, signal_bank, bit in SIGNALS
                             if signal_bank == bank and name.startswith("SD") and pattern & (1 << int(name[2:])))
                update(output, mask, False, 90 + bank_index)
                if packed:
                    update(output, packed, True, 90 + bank_index)
            delay("pattern_settle_" + str(index))
            branch(0x6100, "sample_data")
            check_word(7, pattern, 0xffff, 0x100 + index)
            branch(0x6100, "pattern_ok")
        for bank_index, (direction, _, mask, _) in enumerate(DATA_BANKS):
            update(direction, mask, True, 96 + bank_index)
        delay("data_release_settle")
        branch(0x6100, "sample_data")
        check_word(7, 0xffff, 0xffff, 99)
        message("[PT] DATA INPUT release PASS; reading CPLD status next\r\n")
    update(X_OUT, RD, True, 80)
    delay("read_settle")
    branch(0x6100, "sample_data")
    words(0x2a07)  # save logical active word in d5 across the RD-low update
    update(X_OUT, RD, False, 81)
    # No UART polling or output while RD is asserted.
    message("[PS] ACTIVE SD16=")
    words(0x2005)
    branch(0x6100, "hex")
    message("\r\n")
    check_word(5, 0, 0x1fff, 71)
    delay("release_settle")
    branch(0x6100, "sample_data")
    message("[PS] RELEASE RD=0 SD16=")
    words(0x2007)
    branch(0x6100, "hex")
    message("\r\n")
    check_word(7, 0xffff, 0xffff, 72)
    if rom_read:
        words(0x200b)
        immediate(0x0c80, 2)
        branch(0x6700, "assert_complete")
        immediate(0x247c, 4)  # release attempted: failure must reassert reset
        branch(0x6100, "release_reset")
        words(0x200b, 0x4a80)
        branch(0x6600, "ram_test")
        # ROM p is strictly read-only; m is an explicit separate phase.
        for sample in (1, 2):
            message(f"[RR] SAMPLE {sample} BEGIN\r\n")
            for address in ROM_READ_ADDRESSES:
                immediate(0x2a3c, address)  # D5 survives GPIO helpers
                branch(0x6100, "rom_word")
            message(f"[RR] SAMPLE {sample} END\r\n")
        check_input(0xff634488, 1 << 14, 0, 0x205)
    if not rom_read:
        branch(0x6100, "cleanup")
    if rom_read:
        branch(0x6100, "assert_reset")
        branch(0x6100, "cleanup")
        immediate(0x247c, 3)  # successful ROM completion gates RAM command
        message("[RR] SAMPLE COMPLETE (" + ("JIT" if jit else "interpreter") + "); compare ROM bytes; RESET HELD\r\n")
        branch(0x6000, "ready")
    elif amiga_reset:
        message("[AR] ASSERT/STATUS PASS (" + ("JIT" if jit else "interpreter") + "); measure /RESET and /HALT\r\n")
        branch(0x6000, "ready")
    elif status_write:
        words(0x200a)
        immediate(0x0c80, 2)
        branch(0x6700, "write_proven")
        message("[PW] INCONCLUSIVE: no reset feedback transition; clock OFF, all INPUT\r\n")
        branch(0x6000, "ready")
        label("write_proven")
        message(("[PB] CHECKS PASS (" if operating_checks else "[PW] STATUS WRITE/FEEDBACK PASS (") + ("JIT" if jit else "interpreter") + ")\r\n")
        branch(0x6000, "ready")
    message(("[PT] DATA TURNAROUND PASS (" if data_turnaround else "[PS] STATUS DRIVE/RELEASE PASS (") + ("JIT" if jit else "interpreter") + ")\r\n")
    branch(0x6000, "ready")

    if rom_read:
        label("assert_complete")
        branch(0x6100, "cleanup")
        immediate(0x247c, 2)
        message("[RR] RESET/HALT ASSERTED; no jumper needed; p=ROM m=RAM a=assert\r\n")
        branch(0x6000, "ready")
        label("ram_test")
        message("[RR] RAM BEGIN; scratch=00040000 size=2; RESET RELEASED\r\n")
        # Same real CIA OVL setup as ps_memtest(): expose low chip RAM.
        # Reset at exit restores CIA state; no guest code is executing.
        for address, value in ((0xbfe201,0x0101),(0xbfe001,0)):
            immediate(0x2a3c, address)
            immediate(0x2a7c, value)
            immediate(0x287c, 0x100)
            branch(0x6100, "bus_write")
        message("[RR] CIA OVL LOW; chip RAM exposed\r\n")
        immediate(0x2a3c, 0x00040000)
        branch(0x6100, "bus_read")
        words(0x2647)  # A3 original scratch word, preserved by bus helpers
        message("[RR] RAM ORIGINAL=")
        words(0x200b)
        branch(0x6100, "hex")
        message("\r\n")
        for index, value in enumerate((0, 0xffff, 0xaa55, 0x55aa)):
            immediate(0x2a7c, value)  # A5 write data
            immediate(0x287c, 0)  # A4 word WRITE
            branch(0x6100, "bus_write")
            branch(0x6100, "bus_read")
            check_word(7, value, 0xffff, 0x230 + index)
            message(f"[RR] RAM WORD {value:04X} PASS\r\n")
        # 55AA -> A5AA -> A55A; the untouched lane must survive each byte write.
        for address, data, expected, lane in ((0x40000,0xa5a5,0xa5aa,"UDS"),
                                              (0x40001,0x5a5a,0xa55a,"LDS")):
            immediate(0x2a3c, address)
            immediate(0x2a7c, data)  # classic protocol repeats byte on both lanes
            immediate(0x287c, 0x100)  # A4 byte WRITE; A0 selects lane
            branch(0x6100, "bus_write")
            immediate(0x2a3c, 0x40000)
            branch(0x6100, "bus_read")
            check_word(7, expected, 0xffff, 0x234 if lane == "UDS" else 0x235)
            message(f"[RR] RAM BYTE {lane} PASS\r\n")
        words(0x200b, 0x2a40)  # restore saved A3 via A5
        immediate(0x287c, 0)
        branch(0x6100, "bus_write")
        branch(0x6100, "bus_read")
        words(0x200b)
        branch(0x6100, "check_packet")  # actual D7 against original D0
        check_input(0xff634488, 1 << 14, 0, 0x205)
        branch(0x6100, "assert_reset")
        branch(0x6100, "cleanup")
        immediate(0x247c, 3)
        message("[RR] RAM PASS; original restored; RESET HELD; measure /RESET and /HALT\r\n")
        branch(0x6000, "ready")

    label("route_conflict")
    branch(0x6100, "cleanup")
    message("[PS] REFUSED: alternate MCLK1 pad selected\r\n")
    branch(0x6000, "ready")

    label("sample_data")
    for _, address, _, register in BANKS[:3]:
        read(address, register)
    words(0x7e00)
    for pin, name, bank, bit in SIGNALS:
        if not name.startswith("SD"):
            continue
        cpu_bit = (3 - bit // 8) * 8 + bit % 8
        words(0x0800 | BANKS[bank][3], cpu_bit)
        branch(0x6700, "sd_low_" + str(pin))
        immediate(0x0087, 1 << int(name[2:]))
        label("sd_low_" + str(pin))
    words(0x4e75)

    label("report")
    message("[PS] RAW ")
    for name, address, _, _ in BANKS:
        message(name + "=")
        read(address)
        branch(0x6100, "hex_hw")
        message(" ")
    message("\r\n")
    words(0x4e75)
    label("help")
    message("[RR] p=ROM m=RAM after comparison a=assert r=inputs s=cleanup h=help\r\n" if rom_read else
            "[AR] p=assert0+status r=inputs s=cleanup h=help\r\n" if amiga_reset else
            "[PB] p=200MHz checks r=inputs s=cleanup h=help\r\n" if operating_checks else
            "[PW] w=status writes 0/2/0 r=inputs s=cleanup h=help\r\n" if status_write else
            "[PT] p=36 data patterns+status r=inputs s=cleanup h=help\r\n" if data_turnaround else
            "[PS] p=status probe r=inputs s=clock off/release h=help\r\n")
    message("[RR] p/m release RESET for bounded cycles, then assert0; no ROM execution\r\n" if rom_read else
            "[AR] No reset release or address requests; pin29 is NOT Amiga /RESET voltage\r\n" if amiga_reset else
            "[PW] Controls RESET/HALT; ends STATUS=0 (asserted); no address/bus requests\r\n" if status_write else
            "[PT] WR stays LOW; RD only after data INPUT; no CPLD writes or JTAG\r\n" if data_turnaround else
            "[PS] WR stays LOW; no data output, status writes or JTAG\r\n")
    words(0x4e75)

    if rom_read:
        def select_register(selector):
            for direction, _, mask, _ in DATA_BANKS:
                update(direction, mask, True, 0x212)
            update(X_OUT, RD | WR | SELECT, False, 0x210)
            if selector:
                update(X_OUT, selector << 17, True, 0x211)

        for name, value in (("release_reset",2),("assert_reset",0)):
            label(name)
            select_register(3)
            immediate(0x203c, value)
            branch(0x6100, "bus_packet")
            for direction, _, mask, _ in DATA_BANKS:
                update(direction, mask, True, 0x219)
            delay(name + "_settle")
            check_input(0xff634488, 1 << 14, 0, 0x205)
            if value == 0:
                check_input(0xff634460, 1 << 14, 1 << 14, 0x206)
                immediate(0x247c, 1)
            message("[RR] RESET/HALT RELEASED for bus test\r\n" if value else
                    "[RR] RESET/HALT ASSERTED after bus test\r\n")
            words(0x4e75)
        label("rom_word")
        message("[RR] READ=")
        words(0x2005)
        branch(0x6100, "hex")
        message("\r\n")
        branch(0x6100, "bus_read")
        message("[RR] DATA=")
        words(0x2007)
        branch(0x6100, "hex")
        message("\r\n")
        words(0x4e75)

        label("bus_read")
        immediate(0x287c, 0x200)  # A4 READ, word
        branch(0x6000, "bus_address")
        label("bus_write")
        check_input(0xff634488, 1 << 14, 0, 0x200)
        select_register(0)  # latch write data before address/request
        words(0x200d)  # A5 -> D0, checked physical data packet
        branch(0x6100, "bus_packet")
        label("bus_address")
        check_input(0xff634488, 1 << 14, 0, 0x200)
        select_register(1)
        words(0x2005)
        branch(0x6100, "bus_packet")
        check_input(0xff634488, 1 << 14, 1 << 14, 0x201)
        select_register(2)
        words(0x2005, 0x4840)
        immediate(0x0280, 0xff)
        words(0x2c0c, 0x8086)  # high address OR A4 READ/BYTE flags
        branch(0x6100, "bus_packet")
        select_register(0)
        words(0x200c, 0x0800, 9)
        branch(0x6700, "bus_poll")  # writes do not assert PI_RD
        update(X_OUT, RD, True, 0x21b)
        label("bus_poll")
        immediate(0x227c, 0xff634488)
        words(0x323c, 65535)
        label("rom_wait")
        words(0x2611, 0x2003)
        immediate(0x0280, swap32(1 << 14))
        branch(0x6700, "rom_done")
        branch(0x51c9, "rom_wait")
        immediate(0x2e3c, 0x204)
        immediate(0x243c, 0)
        immediate(0x283c, swap32(1 << 14))
        branch(0x6000, "failure")
        label("rom_done")
        delay("rom_completion_settle")  # CPLD S5-S7 bus release
        words(0x200c, 0x0800, 9)
        branch(0x6700, "bus_return")
        branch(0x6100, "sample_data")
        words(0x2c07)
        update(X_OUT, RD, False, 0x21c)
        words(0x2e06)
        label("bus_return")
        words(0x4e75)

        label("bus_packet")
        immediate(0x0280, 0xffff)
        words(0x2c40)  # A6 packet survives MMIO helpers
        for _, output, mask, bank in DATA_BANKS:
            words(0x2e0e, 0x7c00)  # A6 -> D7; D6 LE pad bits
            for pin, name, signal_bank, bit in SIGNALS:
                if signal_bank != bank or not name.startswith("SD"):
                    continue
                words(0x0807, int(name[2:]))
                branch(0x6700, f"rom_pack_{pin}")
                immediate(0x0086, swap32(1 << bit))
                label(f"rom_pack_{pin}")
            immediate(0x2e3c, 0x213)
            immediate(0x227c, output)
            words(0x2011)
            immediate(0x0280, swap32(~mask & 0xffffffff))
            words(0x8086, 0x2400, 0x2280, 0x2611, 0x2003, 0xb580)
            immediate(0x283c, swap32(mask))
            immediate(0x0280, swap32(mask))
            branch(0x6600, "failure")
        for direction, _, mask, _ in DATA_BANKS:
            update(direction, mask, False, 0x214)
        delay("packet_setup")
        branch(0x6100, "sample_data")
        words(0x200e)
        branch(0x6100, "check_packet")
        update(X_OUT, WR, True, 0x217)
        delay("packet_wr_high")
        update(X_OUT, WR, False, 0x218)
        delay("packet_wr_hold")
        words(0x4e75)

        label("check_packet")  # D0 expected logical word; D7 actual
        words(0xe058, 0x4840, 0xe058, 0x2400)
        words(0x2007, 0xe058, 0x4840, 0xe058, 0x2600)
        immediate(0x2e3c, 0x215)
        immediate(0x227c, 0)
        immediate(0x283c, swap32(0xffff))
        words(0xb580)
        immediate(0x0280, swap32(0xffff))
        branch(0x6600, "failure")
        words(0x4e75)

    if data_turnaround:
        label("pattern_ok")
        message("[PT] DATA=")
        words(0x2005)
        branch(0x6100, "hex")
        message(" PASS\r\n")
        words(0x4e75)

    label("cleanup")
    if data_outputs:
        for bank_index, (direction, _, mask, _) in enumerate(DATA_BANKS):
            update(direction, mask, True, 96 + bank_index)
    update(X_OUT, CONTROL, False, 82)
    update(X_DIR, 1 << 5, True, 54)
    update(0xff6346cc, X5_MUX, False, 55)
    update(MCLK_PAD, 1 << 31, False, 61)
    update(MCLK_F, 1 << 31, False, 56)
    for _, address, mask, setting in SETUP[:8]:
        update(address, mask, setting, 83)
    words(0x4e75)

    label("failure")
    words(0x2a09)  # diagnostic address in d5; expected/observed/mask remain
    if rom_read:
        words(0x200a)
        immediate(0x0c80, 4)
        branch(0x6600, "skip_reset_reassert")
        # Best effort only. Preserve D2-D5/D7 diagnostics; never wait for
        # a timed-out Amiga cycle or recursively enter checked helpers.
        unchecked_update(X_OUT, RD | WR, False)
        for direction, _, mask, _ in DATA_BANKS:
            unchecked_update(direction, mask, True)
        unchecked_update(X_OUT, SELECT, True)
        for _, output, mask, _ in DATA_BANKS:
            unchecked_update(output, mask, False)
        for direction, _, mask, _ in DATA_BANKS:
            unchecked_update(direction, mask, False)
        delay("failure_reset_setup")
        unchecked_update(X_OUT, WR, True)
        delay("failure_reset_high")
        unchecked_update(X_OUT, WR, False)
        delay("failure_reset_hold")
        label("skip_reset_reassert")
    if status_write:
        unchecked_update(X_OUT, RD | WR, False)
    if data_outputs:
        for direction, _, mask, _ in DATA_BANKS:
            unchecked_update(direction, mask, True)
    unchecked_update(X_OUT, CONTROL, False)
    unchecked_update(X_DIR, 1 << 5, True)
    unchecked_update(0xff6346cc, X5_MUX, False)
    unchecked_update(PWM_MISC_CD, 0x8005, False)
    words(0x200a, 0x4a80)
    branch(0x6700, "skip_audio_cleanup")
    for address in (MCLK_PAD, MCLK_F):
        unchecked_update(address, 1 << 31, False)
    label("skip_audio_cleanup")
    for _, address, mask, setting in SETUP[:8]:
        unchecked_update(address, mask, setting)
    message("[PS] FAIL; RD/WR-low, clock-off, input/bias-off cleanup attempted\r\n[PS] stage=")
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
    if rom_read:
        message("[RR] STOP; reset reassert attempted if released; power OFF before retry. CPLD cycle/RAM may be changed.\r\n")
    label("halt")
    branch(0x6000, "halt")

    label("hex_hw")
    words(0xe058, 0x4840, 0xe058)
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
