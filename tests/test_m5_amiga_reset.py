"""Reset-only installed-test bounds; physical Amiga lines require measurement."""

from pathlib import Path
import re
import unittest

from test_m5_straight_header import walk, swap, GPIO, DATA_CONTACTS, PAD_MAP
import test_m5_cpld_write as write_tests
from m5_cpld_status import make_cpld_status


class AmigaResetTests(unittest.TestCase):
    def assert_released(self, regs):
        write_tests.CpldWriteTests.assert_released(self,regs)

    def test_boot_is_idle_and_does_not_claim_to_assert_physical_reset(self):
        for jit in (True,False):
            log,regs,writes,state = walk(jit=jit,amiga_reset=True,commands="1234wadtrsh")
            self.assertEqual(state,"waiting")
            self.assertIn("Amiga reset-hold v1; STATUS0 ONLY",log)
            self.assertIn("hold external /RESET through startup",log)
            self.assertIn("pin29 is NOT Amiga /RESET voltage",log)
            self.assertNotIn("ASSERT/STATUS BEGIN",log)
            self.assertTrue(all(not swap(v)&(3<<15) for a,v in writes if a==GPIO+7*4))
            self.assert_released(regs)

    def test_both_modes_only_latch_STATUS_zero_then_read_status(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,amiga_reset=True,commands="p")
                self.assertEqual(state,"waiting")
                self.assertIn("ASSERT/STATUS PASS ("+("JIT" if jit else "interpreter")+")",log)
                self.assertEqual(re.findall(r'Writing STATUS=([0-9A-F]{4})',log),["0000"])
                self.assertIn("ASSERT feedback p29=HIGH; TXN=LOW",log)
                self.assertIn("ACTIVE SD16=0000E000",log)
                self.assertIn("RELEASE RD=0 SD16=0000FFFF",log)
                self.assertNotIn("RELEASE feedback",log)
                self.assertNotIn("[PT] DATA=",log)
                outputs,captured,wr_high = {},[],False
                for address,value in writes:
                    outputs[address] = swap(value)
                    if address==GPIO+7*4:
                        high = bool(swap(value)&1<<16)
                        if high and not wr_high:
                            self.assertEqual(swap(value)&(3<<17),3<<17)
                            captured.append(sum(1<<n for n,pin in enumerate(DATA_CONTACTS)
                                if outputs[(GPIO+7*4,0xff800034,GPIO+10*4)[PAD_MAP[pin][0]]]&1<<PAD_MAP[pin][1]))
                        wr_high = high
                self.assertEqual(captured,[0])
                self.assert_released(regs)

    def test_repeated_p_and_cleanup_do_not_release_status(self):
        log,regs,_,state = walk(amiga_reset=True,commands="prpsp")
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("ASSERT/STATUS PASS"),3)
        self.assertEqual(re.findall(r'Writing STATUS=([0-9A-F]{4})',log),["0000"]*3)
        self.assert_released(regs)

    def test_unrelated_IPL_bits_are_not_interpreted_as_failure(self):
        for status in (0,0x2000,0xe000):
            log,regs,_,state = walk(amiga_reset=True,commands="p",status_word=status)
            self.assertEqual(state,"waiting")
            self.assertIn("ASSERT/STATUS PASS",log)
            self.assert_released(regs)

    def test_absent_CPLD_stuck_reset_or_active_transaction_never_pass(self):
        for options in ({"ignore_wr":True},{"reset_stuck_low":True},{"txn_after_write":True},
                        {"status_fault":"absent"},{"status_fault":"no_release"}):
            log,regs,_,state = walk(amiga_reset=True,commands="p",**options)
            self.assertEqual(state,"halted")
            self.assertNotIn("ASSERT/STATUS PASS",log)
            self.assert_released(regs)

    def test_MMIO_clock_data_and_strobe_faults_attempt_cleanup_without_release_write(self):
        for stage in (49,52,53,60,61,110,114,120,121,96,98,80,81):
            log,regs,_,state = walk(amiga_reset=True,commands="p",fail_stage=stage)
            self.assertEqual(state,"halted")
            self.assertNotIn("ASSERT/STATUS PASS",log)
            self.assertNotIn("Writing STATUS=0002",log)
            self.assert_released(regs)

    def test_old_combined_payload_is_byte_identical_and_profile_is_exclusive(self):
        release=Path(__file__).resolve().parents[1]/"build-m5/cpld-checks"
        if release.exists():
            for jit,name in ((True,"jit-input.hunk"),(False,"interpreter-input.hunk")):
                self.assertEqual(make_cpld_status(jit,operating_checks=True),(release/name).read_bytes())
        for option in ("data_turnaround","status_write","operating_checks"):
            with self.assertRaisesRegex(ValueError,"Select one"):
                make_cpld_status(amiga_reset=True,**{option:True})


if __name__ == "__main__":
    unittest.main()
