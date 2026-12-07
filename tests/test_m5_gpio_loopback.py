"""Check emitted loopback control flow against a small GPIO circuit model.

This host-only instruction walker is not CPU or hardware validation.
It rejects unknown instructions and unintended MMIO stores, and checks
that physical-link faults cannot take the payload's success path.
"""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-scripts"))
from m5_gpio_loopback import make_gpio_loopback  # noqa: E402

# Independently resolve the reference DTS bus hierarchy and G12A bank table.
# apb bus@ff600000 -> periphs bus@34400 -> gpio/mux/pull-enable blocks.
# The earlier model incorrectly repeated the generator's CBUS-based address.
X_DIR = 0xff600000 + 0x34400 + 0x40 + 6 * 4
X_OUT = 0xff600000 + 0x34400 + 0x40 + 7 * 4
X_IN = 0xff600000 + 0x34400 + 0x40 + 8 * 4
X_PULLEN = 0xff600000 + 0x34400 + 0x120 + 2 * 4
X_MUX = 0xff600000 + 0x34400 + 0x2c0 + 3 * 4


def run_payload(jit=True, linked=True, stuck_ao=None, ignore_output_enable=False, ignore_input_enable=False):
    raw = make_gpio_loopback(jit)[32:-4]
    # Peripheral masks, independently specified in CPU big-endian load order.
    allowed = {
        0xff800024: 0x00010000,  # AO8 direction
        0xff800018: 0x0f000000,  # AO8 mux
        0xff80002c: 0x00010000,  # AO8 pull direction
        0xff800030: 0x00010000,  # AO8 pull enable
        X_DIR: 0x01000000,
        X_OUT: 0x01000000,
        X_PULLEN: 0x01000000,
        X_MUX: 0x0f000000,
    }
    registers = {address: 0xa5a5a5a5 for address in allowed}
    if ignore_input_enable:
        registers[X_DIR] &= ~0x01000000
    initial = dict(registers)
    writes = []
    output = []
    d = [0] * 8
    a = [0] * 4
    returns = []
    pc = 0
    zero = False
    lower_or_same = False

    def word():
        nonlocal pc
        value = struct.unpack_from(">H", raw, pc)[0]
        pc += 2
        return value

    def long():
        return (word() << 16) | word()

    def read(address):
        if address in (X_IN, 0xff800028):
            driving = not (registers[X_DIR] & 0x01000000)
            latch = bool(registers[X_OUT] & 0x01000000)
            pull = bool(registers[0xff800030] & registers[0xff80002c] & 0x00010000)
            x_level = latch if driving else True  # benign floating X when disconnected
            ao_level = latch if linked and driving else pull
            if stuck_ao is not None:
                ao_level = stuck_ao
            if linked and not driving:
                x_level = ao_level
            return (0x01000000 if x_level else 0) if address == X_IN else (0x00010000 if ao_level else 0)
        if address not in registers:
            raise AssertionError(f"Unexpected MMIO read {address:08x}")
        return registers[address]

    def write(address, value):
        if address == 0xff803000:
            output.append(chr(value >> 24))
            return
        if address not in allowed:
            raise AssertionError(f"Unexpected MMIO store {address:08x}")
        if (value ^ initial[address]) & ~allowed[address]:
            raise AssertionError(f"Changed another pin's field at {address:08x}")
        writes.append((address, value))
        if address == X_DIR and ignore_output_enable and not value & 0x01000000:
            return
        if address == X_DIR and ignore_input_enable and value & 0x01000000:
            return
        registers[address] = value

    for _ in range(250000):
        start = pc
        op = word()
        if op in (0x203c, 0x243c, 0x283c):
            d[(op >> 9) & 7] = long()
        elif op in (0x207c, 0x227c, 0x247c):
            a[(op - 0x207c) >> 9] = long()
        elif op == 0x4e7b:
            assert word() == 2  # CACR
        elif op in (0x2029, 0x202a, 0x2229, 0x222a):
            d[(op >> 9) & 1] = read(a[op & 7] + word())
        elif op in (0x47e9, 0x47ea):
            a[3] = a[op & 7] + word()
        elif op in (0x2400, 0x2600, 0x2601, 0x2200, 0x2002, 0x2003, 0x2004):
            d[(op >> 9) & 7] = d[op & 7]
        elif op == 0x200b:
            d[0] = a[3]
        elif op in (0x2340, 0x2540):
            write(a[(op >> 9) & 7] + word(), d[0])
        elif op in (0x0280, 0x0281, 0x0080, 0x0c80):
            value = long()
            if op in (0x0280, 0x0281):
                d[op & 7] &= value
            elif op == 0x0080:
                d[0] |= value
            zero = d[0] == value if op == 0x0c80 else d[0] == 0
        elif op == 0xb280:
            zero = d[1] == d[0]
        elif op == 0xb082:
            zero = d[0] == d[2]
        elif op == 0x323c:
            d[1] = (d[1] & 0xffff0000) | word()
        elif op == 0x0828:
            assert (word(), word(), a[0]) == (5, 14, 0xff803000)
            zero = True  # UART TX FIFO is ready
        elif op == 0x20bc:
            write(a[0], long())
        elif op == 0x2081:
            write(a[0], d[1])
        elif op == 0x7c07:
            d[6] = 7
        elif op == 0xe998:
            d[0] = ((d[0] << 4) | (d[0] >> 28)) & 0xffffffff
        elif op == 0xe099:
            d[1] = ((d[1] >> 8) | (d[1] << 24)) & 0xffffffff
        elif op == 0x0c01:
            lower_or_same = (d[1] & 255) <= word()
        elif op == 0x0601:
            d[1] = (d[1] & ~255) | ((d[1] + word()) & 255)
        elif op == 0x4e75:
            pc = returns.pop()
        elif op in (0x6000, 0x6100, 0x6300, 0x6600, 0x51c9, 0x51ce):
            displacement_pc = pc
            displacement = struct.unpack(">h", struct.pack(">H", word()))[0]
            taken = op in (0x6000, 0x6100) or (op == 0x6600 and not zero) or (op == 0x6300 and lower_or_same)
            if op == 0x6100:
                returns.append(pc)
            if op in (0x51c9, 0x51ce):
                register = op & 7
                d[register] = (d[register] & 0xffff0000) | ((d[register] - 1) & 0xffff)
                taken = (d[register] & 0xffff) != 0xffff
            if taken:
                pc = displacement_pc + displacement
                if pc == start and op == 0x6000:
                    return "".join(output), registers, writes
                assert 0 <= pc < len(raw) and not pc & 1
        else:
            raise AssertionError(f"Unsupported instruction {op:04x} at {start:x}")
    raise AssertionError("Payload did not reach its terminal loop")


class M5GpioLoopbackTests(unittest.TestCase):
    def test_connected_link_passes_and_releases_with_latch_low(self):
        for jit in (True, False):
            with self.subTest(jit=jit):
                log, registers, writes = run_payload(jit)
                for stage in ("inputs", "drive-low", "drive-high", "drive-low-again", "release"):
                    self.assertIn(stage + " PASS", log)
                self.assertIn("PASS (" + ("JIT" if jit else "interpreter") + "); X0 left INPUT", log)
                self.assertNotIn("FAIL", log)
                self.assertTrue(registers[X_DIR] & 0x01000000)
                self.assertFalse(registers[X_OUT] & 0x01000000)
                self.assertEqual(writes[0][0], X_DIR)
                self.assertTrue(writes[0][1] & 0x01000000)
                enable = next(i for i, (addr, value) in enumerate(writes)
                              if addr == X_DIR and not value & 0x01000000)
                self.assertEqual(writes[enable - 1][0], X_OUT)
                self.assertFalse(writes[enable - 1][1] & 0x01000000)

    def test_missing_link_fails_and_releases(self):
        log, registers, _ = run_payload(linked=False)
        self.assertIn("FAIL at drive-low", log)
        self.assertNotIn("loopback PASS", log)
        self.assertTrue(registers[X_DIR] & 0x01000000)

    def test_stuck_input_cannot_pass(self):
        for level in (False, True):
            with self.subTest(level=level):
                log, registers, _ = run_payload(stuck_ao=level)
                self.assertIn("loopback FAIL", log)
                self.assertNotIn("loopback PASS", log)
                self.assertTrue(registers[X_DIR] & 0x01000000)

    def test_failed_setup_readback_cannot_pass(self):
        log, registers, _ = run_payload(ignore_output_enable=True)
        self.assertIn("FAIL at X0-output", log)
        self.assertNotIn("loopback PASS", log)
        self.assertTrue(registers[X_DIR] & 0x01000000)

    def test_initial_direction_failure_reports_address_and_preserved_readback(self):
        log, _, writes = run_payload(ignore_input_enable=True)
        self.assertIn("FAIL at X0-input", log)
        self.assertIn("reg=FF634458 expected(BE)=A5A5A5A5 observed(BE)=A4A5A5A5 mask(BE)=FFFFFFFF", log)
        self.assertEqual([address for address, _ in writes], [X_DIR, X_DIR])

    def test_old_cbus_base_is_rejected_by_the_apb_model(self):
        from unittest.mock import patch
        with patch("m5_gpio_loopback.PERIPHS_BASE", 0xffd34400):
            with self.assertRaisesRegex(AssertionError, "Unexpected MMIO read ffd34458"):
                run_payload()


if __name__ == "__main__":
    unittest.main()
