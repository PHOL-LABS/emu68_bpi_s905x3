"""Finite status reads against an independent pad model; no hardware claim."""

import unittest

from test_m5_straight_header import walk, swap, DIRS, BIASES, GPIO, MUX


class CpldStatusTests(unittest.TestCase):
    def assert_released(self, regs):
        self.assertTrue(all(regs[a] & swap(m) == swap(m) for a,m in DIRS.items()))
        self.assertTrue(all(regs[a] & swap(m) == 0 for a,m in BIASES.items()))
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        self.assertEqual(swap(regs[0xff660020])>>31,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20 & 15,0)
        self.assertEqual(swap(regs[GPIO+7*4]) & (3<<15),0)

    def test_boot_does_not_run_probe_or_enable_control_outputs(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,cpld_status=True)
                self.assertEqual(state,"waiting")
                self.assertIn("Classic status read v1",log)
                self.assertIn("Clock OFF; data INPUT",log)
                self.assertNotIn("STATUS BEGIN",log)
                self.assertNotIn(GPIO+7*4,[a for a,_ in writes])
                self.assertTrue(all(regs[a] & swap(m) == swap(m) for a,m in DIRS.items()))

    def test_both_modes_challenge_drive_and_release_with_unspecified_IPL(self):
        for jit in (True,False):
            for status in (0,0x2000,0xe000):
                with self.subTest(jit=jit,status=status):
                    log,regs,_,state = walk(jit=jit,cpld_status=True,commands="p",status_word=status)
                    self.assertEqual(state,"waiting")
                    self.assertIn("PRE RD=0 SD16=0000FFFF",log)
                    self.assertIn(f"ACTIVE SD16={status:08X}",log)
                    self.assertIn("RELEASE RD=0 SD16=0000FFFF",log)
                    self.assertIn("STATUS DRIVE/RELEASE PASS ("+("JIT" if jit else "interpreter")+")",log)
                    self.assert_released(regs)

    def test_repeated_commands_and_passive_reads_do_not_leave_outputs(self):
        log,regs,_,state = walk(cpld_status=True,commands="prpsh123t\r\n")
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("STATUS DRIVE/RELEASE PASS"),2)
        self.assertEqual(log.count("[PS] RAW"),2)
        self.assert_released(regs)

    def test_missing_cpld_stuck_data_and_failure_to_release_are_detected(self):
        for fault,stage in (("absent",71),("stuck_low",70),("no_release",72)):
            for jit in (True,False):
                with self.subTest(fault=fault,jit=jit):
                    log,regs,_,state = walk(jit=jit,cpld_status=True,commands="p",status_fault=fault)
                    self.assertEqual(state,"halted")
                    self.assertIn(f"stage={stage:08X} reg=00000000",log)
                    self.assertNotIn("STATUS DRIVE/RELEASE PASS",log)
                    self.assert_released(regs)

    def test_reserved_status_bit_is_reported_as_logical_word(self):
        log,regs,_,state = walk(cpld_status=True,commands="p",status_word=0xe001)
        self.assertEqual(state,"halted")
        self.assertIn("stage=00000047 reg=00000000 expected=00000000 observed=0000E001 mask=00001FFF",log)
        self.assert_released(regs)

    def test_each_of_sixteen_data_routes_is_reported_in_its_logical_position(self):
        for bit in range(16):
            with self.subTest(bit=bit):
                log,regs,_,state = walk(cpld_status=True,commands="p",status_word=1<<bit)
                self.assertIn(f"ACTIVE SD16={1<<bit:08X}",log)
                self.assertEqual(state,"halted" if bit < 13 else "waiting")
                self.assert_released(regs)

    def test_faults_in_controls_clock_bias_and_cleanup_release_pins(self):
        for stage in (62,63,64,47,49,51,52,60,53,65,66,67,75,76,77,80,81,82,55,61,56,83):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(cpld_status=True,commands="p",fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertIn(f"stage={stage:08X}",log)
                self.assertNotIn("STATUS DRIVE/RELEASE PASS",log)
                self.assert_released(regs)

    def test_unlocked_pll_or_other_mclk_pad_refuses_then_releases(self):
        for options in ({"pll_locked":False},{"alternate_mclk":True}):
            with self.subTest(options=options):
                log,regs,_,_ = walk(cpld_status=True,commands="p",**options)
                self.assertNotIn("STATUS DRIVE/RELEASE PASS",log)
                self.assert_released(regs)

    def test_success_only_outputs_selectors_wr_rd_and_never_tck_reset_or_data(self):
        # The walker checks every store, including WR-low, RD selector/clock
        # preconditions, no UART while RD high and no non-control outputs.
        _,regs,writes,_ = walk(cpld_status=True,commands="p")
        directions = [swap(value) & 0xfffff for address,value in writes if address == GPIO+6*4]
        self.assertIn(0xfffff & ~(15<<15),directions)
        latches = [swap(value) for address,value in writes if address == GPIO+7*4]
        self.assertTrue(any(value & 1<<15 for value in latches))
        self.assertTrue(all(not value & 1<<16 for value in latches))
        self.assert_released(regs)


if __name__ == "__main__":
    unittest.main()
