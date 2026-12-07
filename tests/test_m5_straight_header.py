"""Independent pad/MMIO model and emitted-code walker; not CPU validation."""

from pathlib import Path
import shlex
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-scripts"))
from m5_straight_header import make_straight_header, make_straight_preflight  # noqa: E402
from m5_cpld_status import make_cpld_status  # noqa: E402

# Resolve hardware blocks independently of the generator, following the
# APB/periphs hierarchy and bank/pinmux table entries in upstream G12A.
PERIPHS = 0xff600000 + 0x34400
GPIO = PERIPHS + 0x40
PULL_ENABLE = PERIPHS + 0x120
MUX = PERIPHS + 0x2c0
DIRS = {GPIO+6*4:0xfffff, 0xff800024:0x790, GPIO+9*4:0x20, GPIO+16*4:0xc000}
BIASES = {PULL_ENABLE+2*4:0xfffff, 0xff800030:0x790,
          PULL_ENABLE+3*4:0x20, PULL_ENABLE+5*4:0xc000}
MUXES = {MUX+3*4:0xffffffff, MUX+4*4:0xffffffff, MUX+5*4:0xffff,
         0xff800014:0xf00f0000, 0xff800018:0xfff, MUX+11*4:0xf00000, MUX+14*4:0xff000000}
MASKS = {**DIRS, **BIASES, **MUXES, PERIPHS+0xe8+2*4:2}
INPUTS = (GPIO+8*4, 0xff800028, GPIO+11*4, GPIO+18*4)
# Vendor physical header table; bank order X, AO, H, A.
PAD_MAP = {3:(0,17),5:(0,18),7:(0,5),8:(0,12),10:(0,13),11:(0,3),12:(1,8),
           13:(0,4),15:(0,7),16:(0,0),18:(0,1),19:(0,8),21:(0,9),22:(0,2),23:(0,11),
           24:(0,10),26:(0,16),27:(3,14),28:(3,15),29:(0,14),31:(0,15),32:(0,19),
           33:(0,6),35:(1,7),36:(2,5),37:(1,9),38:(1,10),40:(1,4)}
DATA_CONTACTS = (24,21,19,23,32,33,8,10,36,11,12,35,38,40,15,16)


def swap(value):
    return int.from_bytes(value.to_bytes(4, "little"), "big")


def walk(jit=True, pads=None, external_tms=None, commands="", fail_write=None, toggle_pin=None,
         clock_probe=False, fail_stage=None, mclk_probe=False, pll_locked=True,
         alternate_mclk=False, force_xtal=False, clk81_word=0x100, cpld_clock=False,
         cpld_status=False, status_word=0xe000, status_fault=None,
         cpld_data=False, data_fault_bit=None, cpld_write=False,
         reset_release_level=0, ignore_wr=False, reset_stuck_low=False, txn_after_write=False,
         direct_clock=False, cpld_checks=False, amiga_reset=False,
         rom_read=False, rom_words=None, rom_fault=None, protocol_trace=None,
         ram_words=None, ram_fault=None):
    cpld_write = cpld_write or cpld_checks or amiga_reset or rom_read
    cpld_data = cpld_data or cpld_checks
    cpld_clock = cpld_clock or direct_clock
    cpld_status = cpld_status or cpld_data or cpld_write
    data_outputs = cpld_data or cpld_write
    mclk_probe = mclk_probe or cpld_clock or cpld_status
    raw = (make_cpld_status(jit,rom_read=True) if rom_read else
           make_cpld_status(jit,amiga_reset=True) if amiga_reset else
           make_cpld_status(jit,operating_checks=True) if cpld_checks else
           make_cpld_status(jit,data_turnaround=cpld_data,status_write=cpld_write) if cpld_status else
           make_straight_header(jit, clock_probe=clock_probe, mclk_probe=mclk_probe,
                                cpld_clock=cpld_clock,direct_clock=direct_clock))[32:-4]
    masks = dict(MASKS)
    if clock_probe or mclk_probe:
        masks.update({0xffd00000+0x6800*4:0xffffffff,
                      0xffd00000+0x6802*4:(1<<28)|(1<<26)|(1<<15)|(127<<8)|(3<<4)|5})
    if mclk_probe:
        masks.update({0xff600000+0x3c000+0x144:1,
                      0xffd01004+0x7c+2*4:2,
                      0xff63c2a4:1<<22,
                      0xff600000+0x60000+0x1c:(1<<31)|(1<<30)|(7<<24)|65535,
                      0xff660020:(7<<29)|(7<<24)|(255<<16)})
    control = (1<<15)|(1<<16)|(1<<17)|(1<<18)
    data_masks = {address:0 for address in DIRS}
    # Independent Linux G12A bank indexes: X dir6/out7, H dir9/out10;
    # AO GPIO base24, dir0/out4 (not a periphs-style adjacent output).
    data_registers = ((GPIO+6*4,GPIO+7*4),(0xff800024,0xff800024+4*4),(GPIO+9*4,GPIO+10*4))
    for pin in DATA_CONTACTS:
        bank,bit = PAD_MAP[pin]
        data_masks[data_registers[bank][0]] |= 1<<bit
    if cpld_status:
        masks[GPIO+7*4] = control
        for pin in DATA_CONTACTS:
            bank, bit = PAD_MAP[pin]
            address = (0xff6344f0,0xff80002c,0xff6344f4)[bank]
            masks[address] = masks.get(address,0) | 1<<bit
    if data_outputs:
        for direction,output in data_registers:
            masks[output] = masks.get(output,0) | data_masks[direction]
    regs = {address: 0xa5a5a5a5 for address in masks}
    if mclk_probe:
        regs.update({0xff63c144:0,0xffd01088:0,0xff63c2a4:0xa5000000,
                     0xff66001c:swap(0xc0000000 if force_xtal else 0x80000000),
                     0xff660020:swap(0xe5a5a5a5)})
    for address, mask in DIRS.items():
        if cpld_status:
            regs[address] |= swap(mask)  # status profile follows U-Boot input preflight
        else:
            regs[address] &= ~swap(mask)  # exercise real output-to-input transition
    if cpld_status:
        for address in (0xff6344f0,0xff80002c,0xff6344f4):
            regs[address] &= ~swap(masks[address])  # each pull-up must actually change a field
    original = dict(regs)
    pad_values = {pin: 0 for pin in PAD_MAP}
    pad_values.update(pads or {})
    d = [0] * 8
    a = [0] * 8
    pc = 0
    zero = False
    lower_or_same = False
    returns = []
    rx = list(commands.encode("ascii"))
    log = []
    writes = []
    failed_stage = False
    status_driven = False
    wr_was_high = False
    reset_status = None
    status_writes = []
    rom_busy, rom_pending, rom_address = False, 0, None
    address_low = None
    write_data = None
    memory = ram_words if ram_words is not None else {0x40000:0x1234}
    overlay, cia_ddr = True, 0
    trace = protocol_trace if protocol_trace is not None else []
    reads = {address:0 for address in INPUTS}
    ro = {0xff63c2a0:swap(0x90000cfa if pll_locked else 0x10000cfa),
          0xff660030:swap(0x100),0xff660034:swap(clk81_word),
          0xff6346c4:swap(4 if alternate_mclk else 0)}

    def word():
        nonlocal pc
        value = struct.unpack_from(">H", raw, pc)[0]
        pc += 2
        return value

    def long():
        return word() << 16 | word()

    def rd_active():
        return cpld_status and not (swap(regs[GPIO+6*4]) & 1<<15) and bool(swap(regs[GPIO+7*4]) & 1<<15)

    def wr_active():
        return cpld_status and not (swap(regs[GPIO+6*4]) & 1<<16) and bool(swap(regs[GPIO+7*4]) & 1<<16)

    def selector():
        return swap(regs[GPIO+7*4]) >> 17 & 3

    def read(address):
        nonlocal rom_busy, rom_pending
        if mclk_probe and 0xff660000 <= address < 0xff661000:
            assert swap(regs[0xff63c144]) & 1, "Audio APB read while gate disabled"
            assert swap(regs[0xffd01088]) & 2, "Audio APB read while in reset"
        if mclk_probe and address in ro:
            return ro[address]
        if address == 0xff803004:
            return rx.pop(0) << 24
        if address in INPUTS:
            if rom_read and address == INPUTS[3] and rom_pending and rom_fault != "timeout":
                rom_pending -= 1
                if not rom_pending:
                    rom_busy = False
            bank = INPUTS.index(address)
            reads[address] += 1
            value = 0
            for pin, (pad_bank, bit) in PAD_MAP.items():
                level = pad_values[pin]
                if cpld_status and pin in DATA_CONTACTS:
                    bit_index = DATA_CONTACTS.index(pin)
                    enable = (PULL_ENABLE+2*4,0xff800030,PULL_ENABLE+3*4)[pad_bank]
                    pull = (0xff6344f0,0xff80002c,0xff6344f4)[pad_bank]
                    if swap(regs[enable]) & 1<<bit:
                        level = bool(swap(regs[pull]) & 1<<bit)
                    driven = rd_active() or (status_fault == "no_release" and status_driven)
                    if driven and status_fault != "absent":
                        active_word = (memory.get(rom_address,(rom_words or {}).get(rom_address,0xffff))
                                       if rom_read and selector() == 0 else status_word)
                        if rom_read and selector() == 0 and rom_address is not None and rom_address < 0x80000 and overlay:
                            active_word = (rom_words or {}).get(0xf80000 + rom_address,0x4ef9)
                        level = bool(active_word & 1<<bit_index)
                    if status_fault == "stuck_low" and bit_index == 0:
                        level = 0
                    direction,output = data_registers[pad_bank]
                    if data_outputs and not (swap(regs[direction]) & 1<<bit):
                        assert not driven, "CPLD and M5 both drive data"
                        level = bool(swap(regs[output]) & 1<<bit)
                        if bit_index == data_fault_bit:
                            level = not level
                if cpld_status and pin in (3,5,26,31) and not (swap(regs[GPIO+6*4]) & 1<<bit):
                    level = bool(swap(regs[GPIO+7*4]) & 1<<bit)
                if cpld_write and pin == 29:
                    level = ((1 if rom_read else reset_release_level) if reset_status is not None and reset_status & 2 else
                             int(reset_status is not None))
                    if reset_stuck_low:
                        level = 0
                if cpld_write and pin == 27:
                    level = rom_busy or bool(txn_after_write and status_writes)
                if pin == 18:
                    enabled = bool(regs[PULL_ENABLE+2*4] & swap(2))
                    if external_tms is not None:
                        level = external_tms
                    elif enabled:
                        level = bool(regs[PERIPHS+0xe8+2*4] & swap(2))
                if pin == toggle_pin and reads[address] % 2 == 0:
                    level = not level
                if bank == pad_bank and level:
                    value |= 1 << bit
            return swap(value)
        assert address in regs, f"Unintended MMIO read {address:x}"
        return regs[address]

    def write(address, value):
        nonlocal failed_stage, status_driven, wr_was_high, reset_status
        nonlocal rom_busy, rom_pending, rom_address, address_low, write_data, overlay, cia_ddr
        if address == 0xff803000:
            assert not rd_active(), "UART output while CPLD RD asserted"
            assert not wr_active(), "UART output while CPLD WR asserted"
            log.append(chr(value >> 24))
            return
        assert address in masks, f"Unintended MMIO store {address:x}"
        if mclk_probe and 0xff660000 <= address < 0xff661000:
            assert swap(regs[0xff63c144]) & 1 and swap(regs[0xffd01088]) & 2, "Audio write before access ready"
        assert not ((value ^ original[address]) & ~swap(masks[address])), "Changed unrelated fields"
        if address in DIRS:
            allowed = (control if cpld_status and address == GPIO+6*4 else 0) | (data_masks[address] if data_outputs else 0)
            required = DIRS[address] & ~allowed
            assert value & swap(required) == swap(required), "Enabled a forbidden GPIO output"
        else:
            assert all(regs[addr] & swap(mask & ~((control if cpld_status and addr == GPIO+6*4 else 0) | (data_masks[addr] if data_outputs else 0)))
                       == swap(mask & ~((control if cpld_status and addr == GPIO+6*4 else 0) | (data_masks[addr] if data_outputs else 0)))
                       for addr, mask in DIRS.items()), "Mux/bias before inputs"
        writes.append((address,value))
        if wr_active() and address in [o for _,o in data_registers]:
            allowed_change = swap(1<<16) if address == GPIO+7*4 else 0
            assert not ((value ^ regs[address]) & ~allowed_change), "Data/select changed while WR high"
        if fail_stage is not None and d[7] == fail_stage and not failed_stage:
            failed_stage = True
            return
        if address != fail_write:
            regs[address] = value
        if cpld_status:
            direction, latch = swap(regs[GPIO+6*4]), swap(regs[GPIO+7*4])
            assert cpld_write or direction & 1<<16 or not latch & 1<<16, "WR driven HIGH"
            if wr_active():
                assert not rd_active(), "RD and WR both HIGH"
                assert selector() in ((0,1,2,3) if rom_read else (3,)), "Forbidden WR selector"
                assert all(swap(regs[addr]) & mask == 0 for addr,mask in data_masks.items()), "WR without data OUTPUT"
                assert swap(regs[MUX+3*4])>>20 & 15 == 2, "WR without clock"
                assert swap(regs[0xff66001c]) & 0xc700ffff == (0x87000001 if cpld_checks or amiga_reset or rom_read else 0x87000027), "WR without expected clock"
                assert swap(regs[0xff660020]) & 0xe7ff0000 == 0x85000000, "WR without pad gate"
                if not wr_was_high:
                    captured = 0
                    for logical,pin in enumerate(DATA_CONTACTS):
                        bank,bit = PAD_MAP[pin]
                        if swap(regs[data_registers[bank][1]]) & 1<<bit:
                            captured |= 1<<logical
                    trace.append(("write",selector(),captured))
                    if selector() == 3:
                        assert captured in ((0,) if amiga_reset else (0,2)), "Unknown or forbidden STATUS bits written"
                        status_writes.append(captured)
                        if not ignore_wr:
                            reset_status = captured
                            if rom_read and captured == 0:
                                overlay, cia_ddr = True, 0
                    elif selector() == 0:
                        assert not rom_busy and rom_pending == 0
                        write_data = captured
                    elif selector() == 1:
                        assert not rom_busy and rom_pending == 0, "New address while busy"
                        assert reset_status == 2, "Amiga cycle while reset held"
                        address_low = captured
                        rom_busy = rom_fault != "no_start"
                    else:
                        assert address_low is not None and rom_busy, "High address without low/start"
                        rom_address = (captured & 255) << 16 | address_low
                        if captured & 0x200:
                            assert captured in (0x02f8,0x02f9,0x02ff,0x0200,0x0204), "Forbidden read command"
                            assert (0xf80000 <= rom_address < 0x1000000 or rom_address in (0,2,4,6,0x40000)) and not rom_address & 1
                            trace.append(("read",rom_address))
                        else:
                            assert captured in (0x0004,0x0104,0x01bf), "Forbidden write command"
                            assert write_data is not None
                            if rom_address in (0xbfe201,0xbfe001):
                                assert captured == 0x01bf
                                assert write_data == (0x0101 if rom_address == 0xbfe201 else 0)
                                if rom_address == 0xbfe201:
                                    cia_ddr = 1
                                elif ram_fault != "overlay_stuck":
                                    assert cia_ddr == 1
                                    overlay = False
                                trace.append(("cia_write",rom_address,write_data))
                            else:
                                assert rom_address in (0x40000,0x40001)
                                assert captured & 0x100 or rom_address == 0x40000
                                old = memory.get(0x40000,0)
                                if ram_fault != "ignore_write" and not overlay:
                                    if captured & 0x100:
                                        upper = not rom_address & 1
                                        if ram_fault == "swap_lanes":
                                            upper = not upper
                                        memory[0x40000] = ((write_data & 0xff00) | (old & 0xff) if upper else
                                                            (old & 0xff00) | (write_data & 0xff))
                                    else:
                                        memory[0x40000] = write_data
                                trace.append(("ram_write",rom_address,captured,write_data))
                            write_data = None
                        rom_pending = 3
                        address_low = None
            wr_was_high = wr_active()
            if rd_active():
                assert all(swap(regs[addr]) & mask == mask for addr,mask in data_masks.items()), "RD while M5 data OUTPUT"
                assert selector() in ((0,3) if rom_read else (3,)), "Forbidden RD selector"
                assert swap(regs[MUX+3*4])>>20 & 15 == 2, "RD without clock pad"
                assert swap(regs[0xff66001c]) & 0xc700ffff == (0x87000001 if cpld_checks or amiga_reset or rom_read else 0x87000027), "RD without expected clock"
                assert swap(regs[0xff660020]) & 0xe7ff0000 == 0x85000000, "RD without pad gate"
                status_driven = True
            if data_outputs and any(swap(regs[addr]) & mask != mask for addr,mask in data_masks.items()):
                assert not rd_active(), "Data OUTPUT before RD low"
                assert selector() in ((0,1,2,3) if rom_read else (3,)), "Data OUTPUT with forbidden selector"
        if clock_probe and address == MUX+3*4 and swap(regs[address])>>20 & 15 == 4:
            misc = swap(regs[0xffd1a008])
            assert misc & 0x8001 == 0x8001, "Attached p7 before enabling PWM"
            assert misc & ((3<<4)|(127<<8)|(1<<28)|(1<<26)|4) == 0, "Wrong source/divider/mode"
            assert swap(regs[0xffd1a000]) in (0x000b000b,0x00050005), "Wrong clock counts"
        if mclk_probe and address == MUX+3*4 and swap(regs[address])>>20 & 15 == 2:
            ctrl = swap(regs[0xff66001c])
            assert ctrl & 0xc7000000 == 0x87000000, "MCLK gate/parent incorrect or forced XTAL"
            assert ctrl & 65535 in ((1,) if cpld_checks or amiga_reset or rom_read else (39,19,15,1) if direct_clock else (399,199,39)), "MCLK divider incorrect"
            pad = swap(regs[0xff660020])
            # S905X3 datasheet table10-4 and vendor clk-sm1.c define an
            # independent pad1 gate/divider/mux in the upper halfword.
            assert pad & 0xe7ff0000 == 0x85000000, "Pad1 gate/divider/source incorrect"
            assert swap(regs[0xff63c2a4]) & 1<<22, "FCLK_DIV5 gate disabled"

    for _ in range(3000000):
        start = pc
        op = word()
        if op & 0xf1ff == 0x203c:
            d[(op >> 9) & 7] = long()
        elif op & 0xf1ff == 0x207c:
            a[(op >> 9) & 7] = long()
        elif op & 0xf1ff == 0x2039:
            d[(op >> 9) & 7] = read(long())
        elif op in (0x2011,0x2611):
            d[(op >> 9) & 7] = read(a[1])
        elif op == 0x2280:
            write(a[1],d[0])
        elif op == 0x2028:
            d[0] = read(a[0] + word())
        elif op == 0x2a09:
            d[5] = a[1]
        elif op & 0xf1f8 == 0x2008:
            d[(op >> 9) & 7] = a[op & 7]
        elif op & 0xf1f8 == 0x2040:
            a[(op >> 9) & 7] = d[op & 7]
        elif op & 0xf1f8 == 0x2000:
            d[(op >> 9) & 7] = d[op & 7]
        elif op in (0x0280,0x0281,0x0080,0x0086,0x0087):
            value = long()
            dest = op & 7
            d[dest] = d[dest] & value if op & 0x0200 else d[dest] | value
            zero = d[dest] == 0
        elif op & 0xf1f8 == 0xb180:
            d[0] ^= d[(op >> 9) & 7]
            zero = d[0] == 0
        elif op == 0xb082:
            zero = d[0] == d[2]
        elif op == 0x8086:
            d[0] |= d[6]
            zero = d[0] == 0
        elif op == 0x4a80:
            zero = d[0] == 0
        elif op in (0x7e00,0x7c00,0x7c07):
            d[(op >> 9) & 7] = op & 255
        elif op == 0x323c:
            d[1] = word()
        elif op == 0x4e7b:
            assert word() == 2
        elif op == 0x0828:
            bit, offset = word(), word()
            assert offset == 14 and bit in (4,5) and a[0] == 0xff803000
            if bit == 4 and not rx:
                return "".join(log), regs, writes, "waiting"
            zero = True  # TX ready or RX contains a character
        elif op & 0xfff8 == 0x0800:
            zero = not bool(d[op & 7] & (1 << word()))
        elif op == 0x20bc:
            write(a[0],long())
        elif op == 0x2081:
            write(a[0],d[1])
        elif op == 0xe998:
            d[0] = (d[0] << 4 | d[0] >> 28) & 0xffffffff
        elif op == 0xe099:
            d[1] = (d[1] >> 8 | d[1] << 24) & 0xffffffff
        elif op == 0xe058:
            low = d[0] & 0xffff
            d[0] = (d[0] & 0xffff0000) | ((low >> 8 | low << 8) & 0xffff)
        elif op == 0x4840:
            d[0] = (d[0] << 16 | d[0] >> 16) & 0xffffffff
        elif op == 0x0c01:
            lower_or_same = d[1] & 255 <= word()
        elif op == 0x0601:
            d[1] = (d[1] & ~255) | ((d[1] + word()) & 255)
        elif op == 0x0c80:
            zero = d[0] == long()
        elif op == 0x4e75:
            pc = returns.pop()
        elif op in (0x6000,0x6100,0x6300,0x6600,0x6700,0x51c9,0x51ce):
            origin = pc
            offset = struct.unpack(">h",struct.pack(">H",word()))[0]
            taken = op in (0x6000,0x6100) or (op == 0x6300 and lower_or_same) or (op == 0x6600 and not zero) or (op == 0x6700 and zero)
            if op == 0x6100:
                returns.append(pc)
            if op in (0x51c9,0x51ce):
                register = op & 7
                d[register] = (d[register] - 1) & 0xffff
                taken = d[register] != 0xffff
            if taken:
                pc = origin + offset
                if op == 0x6000 and pc == start:
                    return "".join(log), regs, writes, "halted"
                assert 0 <= pc < len(raw) and not pc & 1
        else:
            raise AssertionError(f"Unknown instruction {op:04x} at {start:x}")
    raise AssertionError("Payload did not reach command wait or failure halt")


class StraightHeaderTests(unittest.TestCase):
    def test_both_modes_initialize_inputs_and_leave_all_bias_disabled(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log, regs, writes, state = walk(jit)
                self.assertEqual(state,"waiting")
                self.assertIn("READY (r/t/h)",log)
                self.assertIn("TMS_X1 pull-down=LOW",log)
                self.assertIn("TMS_X1 pull-up=HIGH",log)
                self.assertEqual({addr for addr,_ in writes[:4]},set(DIRS))
                self.assertTrue(all(regs[addr] & swap(mask) == 0 for addr,mask in BIASES.items()))
                for pin in PAD_MAP:
                    self.assertIn(f"[SH] p{pin:02d} ",log)

    def test_all_data_bit_routes_decode_independently(self):
        for bit, contact in enumerate(DATA_CONTACTS):
            with self.subTest(bit=bit,contact=contact):
                log,_,_,_ = walk(pads={contact:1})
                self.assertIn(f"[SH] SD16={1<<bit:08X}",log)

    def test_serial_commands_repeat_reports_and_tms_tests(self):
        log,_,_,_ = walk(commands="rth\r\n",external_tms=True)
        self.assertEqual(log.count("SNAPSHOT COMPLETE"),2)
        self.assertEqual(log.count("TMS_X1 pull-down=HIGH"),2)
        self.assertEqual(log.count("TMS COMPLETE"),2)
        self.assertEqual(log.count("UART: r="),2)

    def test_changed_bank_and_raw_endianness_are_reported(self):
        log,_,_,_ = walk(pads={24:1,12:1,36:1,28:1},toggle_pin=24)
        self.assertIn("X=00000400 AO=00000100 H=00000020 A=00008000 CHANGED_BANKS=00000001",log)

    def test_readback_failure_preserves_diagnostics_and_attempts_cleanup(self):
        log, regs, _, state = walk(fail_write=MUX+14*4)
        self.assertEqual(state,"halted")
        self.assertNotIn("READY",log)
        self.assertIn("stage=0000000F reg=FF6346F8",log)
        self.assertTrue(all(regs[addr] & swap(mask) == swap(mask) for addr,mask in DIRS.items()))
        self.assertTrue(all(regs[addr] & swap(mask) == 0 for addr,mask in BIASES.items()))

    def test_preflight_has_masked_updates_and_stops_before_kernel_on_error(self):
        script = make_straight_preflight()
        self.assertEqual(script.count("kernel will not start"),15)
        self.assertEqual(script.count("    exit\n"),15)
        operations = []
        for line in script.splitlines():
            if line.startswith("if setexpr.l sh_word"):
                operations.append(int(shlex.split(line)[3][1:],16))
        self.assertEqual(operations[:4],list(DIRS))
        self.assertEqual(set(operations),set(DIRS)|set(BIASES)|set(MUXES))
        self.assertIn("'|'",script)
        self.assertIn("'&'",script)


class ClockProbeTests(unittest.TestCase):
    def test_boot_is_clock_off_and_preserves_paired_channel(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,clock_probe=True)
                self.assertEqual(state,"waiting")
                self.assertIn("Clock OFF at boot",log)
                self.assertNotIn("[CK] PROGRAMMED",log)
                self.assertEqual(swap(regs[0xffd1a008]) & 0x8005,0)
                self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
                self.assertNotIn(0xffd1a000,[addr for addr,_ in writes])

    def test_both_frequencies_select_only_xtal_and_known_counts(self):
        for jit in (True,False):
            for command,count in (("1",11),("2",5)):
                with self.subTest(jit=jit,command=command):
                    log,regs,_,state = walk(jit=jit,commands=command,clock_probe=True)
                    self.assertEqual(state,"waiting")
                    self.assertIn(f"nominal {command}MHz; counter={count:04X}{count:04X}",log)
                    self.assertEqual(swap(regs[0xffd1a000]),count<<16|count)
                    self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,4)
                    counter = swap(regs[0xffd1a000])
                    misc = swap(regs[0xffd1a008])
                    ticks = ((counter>>16)+1) + ((counter&65535)+1)
                    divider = ((misc>>8)&127)+1
                    self.assertEqual(24000000/(divider*ticks),int(command)*1000000)

    def test_v1_scope_measurements_reproduce_N_plus_one_counter_behaviour(self):
        # Recorded measurements are approximate; check the independent timing
        # model against both observations rather than merely the new encoding.
        for count,observed in ((12,923700),(6,1716000)):
            predicted = 24000000/(2*(count+1))
            self.assertLess(abs(observed/predicted-1),0.002)

    def test_stop_releases_pad_and_disables_pwm_after_reconfiguration(self):
        log,regs,writes,_ = walk(commands="12s",clock_probe=True)
        self.assertIn("STOPPED; p7 GPIO INPUT",log)
        self.assertEqual(swap(regs[0xffd1a008]) & 0x8005,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
        self.assertEqual(swap(regs[GPIO+6*4]) & (1<<5),1<<5)
        self.assertEqual(sum('PROGRAMMED' in line for line in log.splitlines()),2)

    def test_output_attach_failure_attempts_clock_off_cleanup(self):
        log,regs,_,state = walk(commands="1",clock_probe=True,fail_stage=31)
        self.assertEqual(state,"halted")
        self.assertIn("stage=0000001F reg=FF6346CC",log)
        self.assertIn("Clock-off/p7-input cleanup attempted",log)
        self.assertNotIn("[CK] PROGRAMMED",log)
        self.assertEqual(swap(regs[0xffd1a008]) & 0x8005,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)

    def test_reports_and_tms_do_not_reenable_stopped_clock(self):
        log,regs,_,state = walk(commands="1srth",clock_probe=True,external_tms=True)
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("SNAPSHOT COMPLETE"),2)
        self.assertEqual(log.count("TMS COMPLETE"),2)
        self.assertEqual(swap(regs[0xffd1a008]) & 0x8005,0)

    def test_original_payloads_remain_identical_to_released_files(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/straight-header"
        if not release.exists():
            self.skipTest("Local release files unavailable")
        for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
            self.assertEqual(make_straight_header(jit), (release/name).read_bytes())


class MclkProbeTests(unittest.TestCase):
    def test_boot_establishes_audio_access_before_reads_and_leaves_clock_off(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,mclk_probe=True)
                self.assertEqual(state,"waiting")
                self.assertIn("Clock OFF at boot",log)
                self.assertIn("FIX0=90000CFA",log)
                self.assertIn("MCLK_F=00000000",log)
                self.assertNotIn("[MC] PROGRAMMED",log)
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertIn("AUDIO_CLK81_EN=00000100",log)
                self.assertNotIn(0xff660034,[address for address,_ in writes])
                self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
                self.assertNotIn(0xff63c2a4,[address for address,_ in writes])

    def test_three_slow_dividers_and_padmux_in_both_modes(self):
        for jit in (True,False):
            for command,divisor in (("1",400),("2",200),("3",40)):
                with self.subTest(jit=jit,command=command):
                    log,regs,writes,state = walk(jit=jit,mclk_probe=True,commands=command)
                    self.assertEqual(state,"waiting")
                    self.assertIn(f"MCLK1 /{divisor}; nominal {400//divisor}MHz",log)
                    self.assertEqual(swap(regs[0xff66001c]) & 0x8700ffff,0x87000000|divisor-1)
                    self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,2)
                    pad = swap(regs[0xff660020])
                    self.assertEqual(pad & 0xe7ff0000,0x85000000)
                    self.assertEqual(pad & 0xffff,0xa5a5)  # paired MCLK0 unchanged
                    master_div = (swap(regs[0xff66001c]) & 65535)+1
                    pad_div = (pad>>16 & 255)+1
                    self.assertEqual(400000000/(master_div*pad_div),400000000/divisor)
                    # The fixed PLL frequency fields are never written; only
                    # the div5 gate in CNTL1 is writable in the model.
                    self.assertNotIn(0xff63c2a0,[address for address,_ in writes])
                    self.assertEqual(swap(regs[0xff63c2a4]) & ~(1<<22),0xa5)

    def test_switch_stop_and_reports_leave_output_detached(self):
        log,regs,_,state = walk(mclk_probe=True,commands="123srth",external_tms=True)
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("[MC] PROGRAMMED"),3)
        self.assertIn("STOPPED; p7 GPIO INPUT, master F disabled",log)
        self.assertEqual(log.count("[MC] FIX0="),2)
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        self.assertEqual(swap(regs[0xff660020])>>31,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
        self.assertEqual(swap(regs[GPIO+6*4]) & 32,32)

    def test_unlocked_pll_is_refused_without_frequency_or_pad_writes(self):
        log,regs,writes,state = walk(mclk_probe=True,commands="1",pll_locked=False)
        self.assertEqual(state,"halted")
        self.assertIn("stage=0000002B reg=FF63C2A0",log)
        self.assertNotIn("[MC] PROGRAMMED",log)
        self.assertNotIn(0xff63c2a4,[address for address,_ in writes])
        self.assertEqual(swap(regs[0xff66001c])>>31,0)

    def test_alternate_mclk_pad_is_refused(self):
        log,regs,_,state = walk(mclk_probe=True,commands="1",alternate_mclk=True)
        self.assertEqual(state,"waiting")
        self.assertIn("REFUSED: another MCLK1 pad is selected",log)
        self.assertNotIn("[MC] PROGRAMMED",log)
        self.assertEqual(swap(regs[0xff66001c])>>31,0)

    def test_access_setup_failures_do_not_touch_gated_audio(self):
        for stage in (40,41):
            with self.subTest(stage=stage):
                log,_,writes,state = walk(mclk_probe=True,fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertIn(f"stage={stage:08X}",log)
                self.assertFalse(any(0xff660000 <= address < 0xff661000
                                     for address,_ in writes))

    def test_clk81_non_latching_bit_does_not_block_the_separate_mclk_path(self):
        # Native U-Boot reported 100 with bit31 clear before/after the write;
        # the 68k failure diagnostic had a full observed word of zero.
        # Both are audit-only here. Any write to this register fails the
        # independent store whitelist, rather than silently accepting it.
        for jit in (True,False):
            for value in (0,0x100):
                with self.subTest(jit=jit,clk81=value):
                    log,regs,writes,state = walk(jit=jit,mclk_probe=True,commands="1r2r3rs",clk81_word=value)
                    self.assertEqual(state,"waiting")
                    self.assertIn(f"AUDIO_CLK81_EN={value:08X}",log)
                    self.assertEqual(log.count("[MC] PROGRAMMED"),3)
                    self.assertNotIn(0xff660034,[address for address,_ in writes])
                    self.assertEqual(swap(regs[0xff66001c])>>31,0)
                    self.assertEqual(swap(regs[0xff660020])>>31,0)

    def test_output_attach_failure_cleans_up_master_and_pad(self):
        log,regs,_,state = walk(mclk_probe=True,commands="1",fail_stage=53)
        self.assertEqual(state,"halted")
        self.assertIn("stage=00000035 reg=FF6346CC",log)
        self.assertNotIn("[MC] PROGRAMMED",log)
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        self.assertEqual(swap(regs[0xff660020])>>31,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)

    def test_v1_hardware_audit_explains_a_disabled_pad_despite_master_enable(self):
        # Actual user UART words on command3: F enabled, pad1 gate disabled.
        master, pad, clk81 = 0x87000027,0x00000050,0x00000100
        self.assertEqual(master>>31,1)
        self.assertEqual(pad>>31,0)
        self.assertEqual(pad>>24 & 7,0)  # selected A, not F
        self.assertEqual(pad & 255,80)  # v1 touched pad0 divider instead
        self.assertEqual(clk81>>31,0)

    def test_inherited_force_xtal_is_cleared_on_start(self):
        _,regs,_,_ = walk(mclk_probe=True,commands="1",force_xtal=True)
        self.assertEqual(swap(regs[0xff66001c]) & 1<<30,0)
        self.assertEqual(swap(regs[0xff660020]) & (3<<29),0)

    def test_pad_enable_or_stop_failure_attempts_both_clock_gates_off(self):
        for commands,stage in (("1",60),("1s",61)):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(mclk_probe=True,commands=commands,fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertIn(f"stage={stage:08X}",log)
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)

    def test_no_high_frequency_commands_or_combined_routes(self):
        log,regs,_,_ = walk(mclk_probe=True,commands="4567890")
        self.assertNotIn("[MC] PROGRAMMED",log)
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        with self.assertRaisesRegex(ValueError,"Select one"):
            make_straight_header(clock_probe=True,mclk_probe=True)

    def test_released_pwm_payloads_remain_identical(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/clock-probe-v2"
        if not release.exists():
            self.skipTest("Local release files unavailable")
        for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
            self.assertEqual(make_straight_header(jit,clock_probe=True),(release/name).read_bytes())


class CpldClockTests(unittest.TestCase):
    def test_released_clock_delivery_payloads_remain_identical(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/cpld-clock"
        if not release.exists():
            self.skipTest("Local release files unavailable")
        for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
            self.assertEqual(make_straight_header(jit,mclk_probe=True,cpld_clock=True),(release/name).read_bytes())

    def test_boot_is_clock_off_with_no_tms_test(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_clock=True)
                self.assertEqual(state,"waiting")
                self.assertIn("CPLD clock delivery v1; AMIGA DISCONNECTED",log)
                self.assertIn("READY (1/2/3/s/r/h)",log)
                self.assertNotIn("TMS_X1",log)
                self.assertNotIn(0xff6344f0,[address for address,_ in writes])
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)

    def test_clock_commands_and_stop_preserve_inputs_and_ignore_tms(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_clock=True,commands="1r2r3rsth",
                                             pads={24:1,12:1,36:1,27:1,28:1,29:1})
                self.assertEqual(state,"waiting")
                self.assertEqual(log.count("[MC] PROGRAMMED"),3)
                self.assertIn("SD16=00000501",log)
                self.assertIn("STOPPED",log)
                self.assertNotIn("TMS COMPLETE",log)
                self.assertNotIn(0xff6344f0,[address for address,_ in writes])
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
                self.assertTrue(all(regs[address] & swap(mask) == swap(mask) for address,mask in DIRS.items()))

    def test_failed_pad_or_pinmux_setup_cleans_up_without_programmed(self):
        for stage in (60,53):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(cpld_clock=True,commands="1",fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertNotIn("[MC] PROGRAMMED",log)
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)

    def test_preflight_names_open_strobes_and_route_requires_mclk(self):
        script = make_straight_preflight(cpld_clock=True)
        self.assertIn("KEEP WR RD TCK OPEN",script)
        self.assertNotIn("KEEP CLOCK AND STROBES OPEN",script)
        self.assertEqual(script.count("kernel will not start"),15)
        with self.assertRaisesRegex(ValueError,"requires the MCLK"):
            make_straight_header(cpld_clock=True)

    def test_released_isolated_mclk_payloads_remain_identical(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/mclk-probe-v3"
        if not release.exists():
            self.skipTest("Local release files unavailable")
        for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
            self.assertEqual(make_straight_header(jit,mclk_probe=True),(release/name).read_bytes())


if __name__ == "__main__":
    unittest.main()
