"""Status-write strobes and feedback in an independent model, not hardware."""

from pathlib import Path
import unittest

from test_m5_straight_header import walk, swap, DIRS, BIASES, GPIO, MUX, PAD_MAP, DATA_CONTACTS
from m5_cpld_status import make_cpld_status


class CpldWriteTests(unittest.TestCase):
    def assert_released(self, regs):
        self.assertTrue(all(regs[a] & swap(m) == swap(m) for a,m in DIRS.items()))
        self.assertTrue(all(regs[a] & swap(m) == 0 for a,m in BIASES.items()))
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        self.assertEqual(swap(regs[0xff660020])>>31,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
        self.assertEqual(swap(regs[GPIO+7*4]) & (3<<15),0)

    def test_only_explicit_w_starts_a_probe(self):
        log,regs,writes,state = walk(cpld_write=True,commands="p123rtsh")
        self.assertEqual(state,"waiting")
        self.assertIn("READY (w/r/s/h)",log)
        self.assertNotIn("STATUS WRITE BEGIN",log)
        self.assertTrue(all(not swap(v) & 1<<16 for a,v in writes if a == GPIO+7*4))
        self.assert_released(regs)

    def test_both_modes_have_exact_zero_two_zero_strobes_then_status_read(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_write=True,commands="w")
                self.assertEqual(state,"waiting")
                outputs = {}
                captured = []
                previous_wr = False
                for address,value in writes:
                    outputs[address] = swap(value)
                    if address == GPIO+7*4:
                        high = bool(swap(value) & 1<<16)
                        if high and not previous_wr:
                            self.assertEqual(swap(value) & (3<<17),3<<17)
                            self.assertFalse(swap(value) & 1<<15)
                            word = 0
                            for logical,pin in enumerate(DATA_CONTACTS):
                                bank,bit = PAD_MAP[pin]
                                output = (GPIO+7*4,0xff800034,GPIO+10*4)[bank]
                                if outputs[output] & 1<<bit:
                                    word |= 1<<logical
                            captured.append(word)
                        previous_wr = high
                self.assertEqual(captured,[0,2,0])
                self.assertEqual(log.count("ASSERT feedback p29=HIGH"),2)
                self.assertIn("RELEASE feedback p29=LOW",log)
                self.assertIn("ACTIVE SD16=0000E000",log)
                self.assertIn("STATUS WRITE/FEEDBACK PASS ("+("JIT" if jit else "interpreter")+")",log)
                self.assert_released(regs)

    def test_release_high_is_inconclusive_and_still_cleans_up(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,_,state = walk(jit=jit,cpld_write=True,commands="w",reset_release_level=1)
                self.assertEqual(state,"waiting")
                self.assertIn("RELEASE feedback p29=HIGH",log)
                self.assertIn("INCONCLUSIVE: no reset feedback transition",log)
                self.assertNotIn("STATUS WRITE/FEEDBACK PASS",log)
                self.assert_released(regs)

    def test_missing_wr_stuck_feedback_and_unexpected_TXN_fail(self):
        for options,stage in (({"ignore_wr":True},123),({"reset_stuck_low":True},123),({"txn_after_write":True},122)):
            with self.subTest(options=options):
                log,regs,_,state = walk(cpld_write=True,commands="w",**options)
                self.assertEqual(state,"halted")
                self.assertIn(f"stage={stage:08X}",log)
                self.assertNotIn("STATUS WRITE/FEEDBACK PASS",log)
                self.assert_released(regs)

    def test_data_pad_failure_is_detected_before_any_WR_pulse(self):
        log,regs,writes,state = walk(cpld_write=True,commands="w",data_fault_bit=1)
        self.assertEqual(state,"halted")
        self.assertIn("stage=00000075 reg=00000000",log)
        self.assertTrue(all(not swap(v) & 1<<16 for a,v in writes if a == GPIO+7*4))
        self.assert_released(regs)

    def test_latch_direction_and_active_WR_failures_cleanup_before_UART(self):
        for stage in (110,111,112,114,115,116,120,121,96,97,98,80,81,61):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(cpld_write=True,commands="w",fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertNotIn("STATUS WRITE/FEEDBACK PASS",log)
                self.assert_released(regs)

    def test_repeated_commands_and_input_report_leave_outputs_released(self):
        log,regs,_,state = walk(cpld_write=True,commands="wrwsh")
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("STATUS WRITE/FEEDBACK PASS"),2)
        self.assert_released(regs)

    def test_released_data_payloads_unchanged_and_modes_are_exclusive(self):
        release = Path(__file__).resolve().parents[1]/"build-m5/cpld-data"
        if release.exists():
            for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
                self.assertEqual(make_cpld_status(jit,True),(release/name).read_bytes())
        with self.assertRaisesRegex(ValueError,"Select one"):
            make_cpld_status(data_turnaround=True,status_write=True)


if __name__ == "__main__":
    unittest.main()
