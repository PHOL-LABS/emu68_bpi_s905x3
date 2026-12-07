"""Data direction/physical-pad checks in the host model, not hardware results."""

from pathlib import Path
import re
import unittest

from test_m5_straight_header import walk, swap, DIRS, BIASES, GPIO, MUX
from m5_cpld_status import make_cpld_status


class CpldDataTests(unittest.TestCase):
    def assert_released(self, regs):
        self.assertTrue(all(regs[a] & swap(m) == swap(m) for a,m in DIRS.items()))
        self.assertTrue(all(regs[a] & swap(m) == 0 for a,m in BIASES.items()))
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        self.assertEqual(swap(regs[0xff660020])>>31,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)

    def test_boot_waits_with_clock_off_and_data_inputs(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_data=True)
                self.assertEqual(state,"waiting")
                self.assertIn("Classic data turnaround v1",log)
                self.assertNotIn("DATA TURNAROUND BEGIN",log)
                self.assertNotIn(GPIO+7*4,[a for a,_ in writes])
                self.assert_released(regs)

    def test_both_modes_cover_all_36_patterns_then_cpld_drive_and_release(self):
        expected = [0,65535,0xaaaa,0x5555] + [2**b for b in range(16)] + [65535-2**b for b in range(16)]
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_data=True,commands="p")
                self.assertEqual(state,"waiting")
                actual = [int(x,16) for x in re.findall(r'\[PT\] DATA=([0-9A-F]{8}) PASS',log)]
                self.assertEqual(actual,expected)
                self.assertIn("DATA INPUT release PASS",log)
                self.assertIn("ACTIVE SD16=0000E000",log)
                self.assertIn("RELEASE RD=0 SD16=0000FFFF",log)
                self.assertIn("DATA TURNAROUND PASS ("+("JIT" if jit else "interpreter")+")",log)
                self.assertTrue({0xff63445c,0xff800034,0xff634468}.issubset({a for a,_ in writes}))
                self.assert_released(regs)

    def test_each_of_sixteen_incorrect_driven_pads_fails_before_RD(self):
        for bit in range(16):
            with self.subTest(bit=bit):
                log,regs,writes,state = walk(cpld_data=True,commands="p",data_fault_bit=bit)
                self.assertEqual(state,"halted")
                self.assertIn(f"stage=00000100 reg=00000000 expected=00000000 observed={1<<bit:08X} mask=0000FFFF",log)
                # First pattern is all zero; failed physical sample must not
                # advance to any CPLD read or leave any bank driving.
                self.assertNotIn("ACTIVE SD16=",log)
                self.assertNotIn("DATA TURNAROUND PASS",log)
                self.assert_released(regs)

    def test_faults_preloading_enabling_and_releasing_each_bank_cleanup(self):
        for stage in range(90,99):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(cpld_data=True,commands="p",fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertIn(f"stage={stage:08X}",log)
                self.assertNotIn("DATA TURNAROUND PASS",log)
                self.assert_released(regs)

    def test_rd_enable_disable_and_clock_failure_after_patterns_cleanup(self):
        for stage in (53,80,81,61):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(cpld_data=True,commands="p",fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertNotIn("DATA TURNAROUND PASS",log)
                self.assert_released(regs)

    def test_repeated_probes_cleanup_between_runs_and_ignore_old_clock_commands(self):
        log,regs,_,state = walk(cpld_data=True,commands="prpsh123t")
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("DATA TURNAROUND PASS"),2)
        self.assertEqual(log.count("[PT] DATA="),72)
        self.assert_released(regs)

    def test_missing_cpld_and_other_pad_route_are_refused(self):
        for options in ({"status_fault":"absent"},{"alternate_mclk":True}):
            with self.subTest(options=options):
                log,regs,_,_ = walk(cpld_data=True,commands="p",**options)
                self.assertNotIn("DATA TURNAROUND PASS",log)
                self.assert_released(regs)

    def test_status_payloads_remain_byte_identical_to_hardware_tested_release(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/cpld-status"
        if not release.exists():
            self.skipTest("Local release files unavailable")
        for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
            self.assertEqual(make_cpld_status(jit),(release/name).read_bytes())


if __name__ == "__main__":
    unittest.main()
