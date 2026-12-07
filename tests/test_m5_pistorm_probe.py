"""Host-only AO8 circuit/control-flow checks; no hardware or CPU claim."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-scripts"))
from m5_pistorm_probe import make_pistorm_probe  # noqa: E402


def run_probe(jit=True, external=None, fail_mux=False, unstable=False):
    raw = make_pistorm_probe(jit)[32:-4]
    masks = {0xff800024: 0x00010000, 0xff800018: 0x0f000000,
             0xff80002c: 0x00010000, 0xff800030: 0x00010000}
    registers = {address: 0xa5a5a5a5 for address in masks}
    original = dict(registers)
    d = [0, 0, 0]
    a = [0, 0]
    pc = 0
    zero = False
    output = []
    input_reads = 0

    def word():
        nonlocal pc
        value = struct.unpack_from(">H", raw, pc)[0]
        pc += 2
        return value

    def long():
        return (word() << 16) | word()

    def read(address):
        nonlocal input_reads
        if address == 0xff800028:
            input_reads += 1
            level = external if external is not None else bool(registers[0xff80002c] & 0x00010000)
            if unstable:
                level = bool(input_reads & 1)
            return 0x00010000 if level else 0
        if address not in registers:
            raise AssertionError(f"Unintended MMIO read {address:x}")
        return registers[address]

    for _ in range(100000):
        start = pc
        op = word()
        if op == 0x203c:
            d[0] = long()
        elif op in (0x207c, 0x227c):
            a[(op >> 9) & 1] = long()
        elif op == 0x4e7b:
            assert word() == 2
        elif op in (0x2029, 0x2229):
            d[(op >> 9) & 1] = read(a[1] + word())
        elif op in (0x0280, 0x0080):
            value = long()
            d[0] = d[0] & value if op == 0x0280 else d[0] | value
        elif op == 0x2340:
            address = a[1] + word()
            assert address in masks, f"Unintended GPIO store {address:x}"
            assert not ((d[0] ^ original[address]) & ~masks[address]), "Another pin changed"
            if not (fail_mux and address == 0xff800018):
                registers[address] = d[0]
        elif op == 0xb280:
            zero = d[0] == d[1]
        elif op == 0xb082:
            zero = d[0] == d[2]
        elif op == 0x4a80:
            zero = d[0] == 0
        elif op == 0x2400:
            d[2] = d[0]
        elif op == 0x323c:
            d[1] = word()
        elif op == 0x0828:
            assert (word(), word(), a[0]) == (5, 14, 0xff803000)
            zero = True
        elif op == 0x20bc:
            assert a[0] == 0xff803000
            output.append(chr(long() >> 24))
        elif op in (0x6000, 0x6600, 0x51c9):
            origin = pc
            offset = struct.unpack(">h", struct.pack(">H", word()))[0]
            taken = op == 0x6000 or (op == 0x6600 and not zero)
            if op == 0x51c9:
                d[1] = (d[1] - 1) & 0xffff
                taken = d[1] != 0xffff
            if taken:
                pc = origin + offset
                if op == 0x6000 and pc == start:
                    return "".join(output), registers
                assert 0 <= pc < len(raw) and not pc & 1
        else:
            raise AssertionError(f"Unknown instruction {op:x} at {start:x}")
    raise AssertionError("Probe did not terminate")


class M5PiStormProbeTests(unittest.TestCase):
    def test_disconnected_input_follows_the_two_biases(self):
        for jit in (True, False):
            with self.subTest(jit=jit):
                log, registers = run_probe(jit)
                self.assertIn("pull-down LOW", log)
                self.assertIn("pull-up HIGH", log)
                self.assertIn("probe COMPLETE", log)
                self.assertTrue(registers[0xff800024] & 0x00010000)
                self.assertFalse(registers[0xff800030] & 0x00010000)

    def test_external_bias_is_reported_without_board_classification(self):
        for high in (False, True):
            with self.subTest(high=high):
                log, _ = run_probe(external=high)
                for bias in ("pull-down", "pull-up"):
                    self.assertIn(bias + (" HIGH" if high else " LOW"), log)
                self.assertNotIn("PASS", log)

    def test_unstable_readings_are_not_silently_accepted(self):
        log, registers = run_probe(unstable=True)
        self.assertEqual(log.count("UNSTABLE"), 2)
        self.assertFalse(registers[0xff800030] & 0x00010000)

    def test_setup_failure_leaves_input_and_attempts_bias_off(self):
        log, registers = run_probe(fail_mux=True)
        self.assertIn("setup FAIL at mux", log)
        self.assertNotIn("probe COMPLETE", log)
        self.assertTrue(registers[0xff800024] & 0x00010000)
        self.assertFalse(registers[0xff800030] & 0x00010000)


if __name__ == "__main__":
    unittest.main()
