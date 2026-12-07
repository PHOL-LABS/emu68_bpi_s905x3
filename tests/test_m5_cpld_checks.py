"""Combined nominal200MHz CPLD checks in a host pad/protocol model."""

from pathlib import Path
import re
import unittest

from test_m5_straight_header import walk, swap, DIRS, BIASES, GPIO, MUX, DATA_CONTACTS, PAD_MAP
import test_m5_cpld_write as write_tests
from m5_cpld_status import make_cpld_status


class CpldChecksTests(unittest.TestCase):
    def assert_released(self, regs):
        write_tests.CpldWriteTests.assert_released(self,regs)

    def test_boot_is_idle_and_only_p_starts_checks(self):
        for jit in (True,False):
            log,regs,writes,state = walk(jit=jit,cpld_checks=True,commands="1234wdtrsh")
            self.assertEqual(state,"waiting")
            self.assertIn("Classic checks v1; 200MHz nominal",log)
            self.assertIn("JTAG INPUT",log)
            self.assertNotIn("CHECKS BEGIN",log)
            self.assertTrue(all(not swap(v)&1<<16 for a,v in writes if a==GPIO+7*4))
            self.assert_released(regs)

    def test_both_modes_complete_writes_patterns_status_and_cleanup_at_divide_two(self):
        expected = [0,65535,0xaaaa,0x5555]+[1<<b for b in range(16)]+[65535^(1<<b) for b in range(16)]
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_checks=True,commands="p")
                self.assertEqual(state,"waiting")
                self.assertIn("CHECKS PASS ("+("JIT" if jit else "interpreter")+")",log)
                self.assertEqual([int(v,16) for v in re.findall(r'\[PT\] DATA=([0-9A-F]{8}) PASS',log)],expected)
                self.assertEqual(re.findall(r'Writing STATUS=([0-9A-F]{4})',log),["0000","0002","0000"])
                self.assertEqual(re.findall(r'feedback p29=(HIGH|LOW); TXN=LOW',log),["HIGH","LOW","HIGH"])
                self.assertIn("PRE RD=0 SD16=0000FFFF",log)
                self.assertIn("ACTIVE SD16=0000E000",log)
                self.assertIn("RELEASE RD=0 SD16=0000FFFF",log)
                self.assertLess(log.index("Writing STATUS=0002"),log.index("[PT] DATA="))
                self.assertLess(log.index("DATA INPUT release PASS"),log.index("ACTIVE SD16="))
                outputs,captured,wr_high = {},[],False
                for address,value in writes:
                    outputs[address] = swap(value)
                    if address==0xff66001c and swap(value)&1<<31:
                        self.assertEqual(swap(value)&0xc700ffff,0x87000001)
                    if address==GPIO+7*4:
                        high = bool(swap(value)&1<<16)
                        if high and not wr_high:
                            captured.append(sum(1<<n for n,pin in enumerate(DATA_CONTACTS)
                                if outputs[(GPIO+7*4,0xff800034,GPIO+10*4)[PAD_MAP[pin][0]]]&1<<PAD_MAP[pin][1]))
                        wr_high = high
                self.assertEqual(captured,[0,2,0])
                self.assert_released(regs)

    def test_missing_cpld_or_wr_and_bad_feedback_never_pass(self):
        for options in ({"status_fault":"absent"},{"ignore_wr":True},{"reset_stuck_low":True},
                        {"txn_after_write":True},{"status_fault":"no_release"}):
            with self.subTest(options=options):
                log,regs,_,state = walk(cpld_checks=True,commands="p",**options)
                self.assertEqual(state,"halted")
                self.assertNotIn("CHECKS PASS",log)
                self.assert_released(regs)

    def test_reset_release_high_is_inconclusive_after_all_other_checks(self):
        log,regs,_,state = walk(cpld_checks=True,commands="p",reset_release_level=1)
        self.assertEqual(state,"waiting")
        self.assertIn("INCONCLUSIVE",log)
        self.assertNotIn("CHECKS PASS",log)
        self.assertEqual(log.count("[PT] DATA="),36)
        self.assert_released(regs)

    def test_every_data_pad_fault_is_detected_before_PASS(self):
        for bit in range(16):
            with self.subTest(bit=bit):
                log,regs,_,state = walk(cpld_checks=True,commands="p",data_fault_bit=bit)
                self.assertEqual(state,"halted")
                self.assertNotIn("CHECKS PASS",log)
                self.assert_released(regs)

    def test_clock_strobe_and_direction_failures_release_data_and_clock(self):
        for stage in (49,52,53,60,61,93,96,98,110,114,120,121,80,81):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(cpld_checks=True,commands="p",fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertNotIn("CHECKS PASS",log)
                self.assert_released(regs)

    def test_repeated_checks_rearm_feedback_and_cleanup_between_runs(self):
        log,regs,_,state = walk(cpld_checks=True,commands="prpsp")
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("CHECKS PASS"),3)
        self.assertEqual(log.count("[PT] DATA="),108)
        self.assert_released(regs)

    def test_alternate_pad_and_unlocked_PLL_are_refused(self):
        for options in ({"alternate_mclk":True},{"pll_locked":False}):
            log,regs,_,_ = walk(cpld_checks=True,commands="p",**options)
            self.assertNotIn("CHECKS PASS",log)
            self.assert_released(regs)

    def test_old_status_write_payload_is_unchanged_and_flags_are_exclusive(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/cpld-write"
        if release.exists():
            for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
                self.assertEqual(make_cpld_status(jit,status_write=True),(release/name).read_bytes())
        for option in ("data_turnaround","status_write"):
            with self.assertRaisesRegex(ValueError,"Select one"):
                make_cpld_status(operating_checks=True,**{option:True})


if __name__ == "__main__":
    unittest.main()
