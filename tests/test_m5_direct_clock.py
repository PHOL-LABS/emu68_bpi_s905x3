"""Direct-header clock selection model; measurements still require hardware."""

import unittest

from test_m5_straight_header import walk, swap, DIRS, BIASES, MUX
from m5_straight_header import make_straight_header


class DirectClockTests(unittest.TestCase):
    def test_boot_is_clock_off_and_identifies_the_new_command_rates(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,direct_clock=True)
                self.assertEqual(state,"waiting")
                self.assertIn("Direct-header clock v2; AMIGA DISCONNECTED; JTAG INPUT",log)
                self.assertIn("1=10MHz 2=20MHz 3=25MHz 4=200MHz",log)
                self.assertIn("25MHz scope cannot verify it",log)
                self.assertNotIn("WR/RD/TCK OPEN",log)
                self.assertNotIn("PROGRAMMED",log)
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertNotIn(0xff63445c,[a for a,_ in writes])

    def test_both_modes_select_correct_even_divisors_and_preserve_gpio_inputs(self):
        for jit in (True,False):
            for command,divisor,rate in (("1",40,10), ("2",20,20), ("3",16,25), ("4",2,200)):
                with self.subTest(jit=jit,command=command):
                    log,regs,writes,state = walk(jit=jit,direct_clock=True,commands=command)
                    self.assertEqual(state,"waiting")
                    self.assertIn(f"MCLK1 /{divisor}; nominal {rate}MHz",log)
                    self.assertEqual(400000000/((swap(regs[0xff66001c])&65535)+1),rate*1000000)
                    self.assertTrue(all(regs[a]&swap(m)==swap(m) for a,m in DIRS.items()))
                    self.assertTrue(all(regs[a]&swap(m)==0 for a,m in BIASES.items()))
                    self.assertNotIn(0xff63445c,[a for a,_ in writes])

    def test_changes_reports_stop_and_ignored_bus_commands(self):
        log,regs,_,state = walk(direct_clock=True,commands="1r2r3r4rswtp567890")
        self.assertEqual(state,"waiting")
        self.assertEqual(log.count("PROGRAMMED"),4)
        self.assertIn("STOPPED",log)
        self.assertEqual(swap(regs[0xff66001c])>>31,0)
        self.assertEqual(swap(regs[0xff660020])>>31,0)
        self.assertEqual(swap(regs[MUX+3*4])>>20&15,0)
        self.assertNotIn("TMS COMPLETE",log)

    def test_failed_pinmux_and_pad_setup_or_stop_release_clock(self):
        for commands,stage in (("2",53),("3",60),("4",49),("4",52),("4",53),("4s",61)):
            with self.subTest(stage=stage):
                log,regs,_,state = walk(direct_clock=True,commands=commands,fail_stage=stage)
                self.assertEqual(state,"halted")
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertEqual(swap(regs[MUX+3*4])>>20&15,0)

    def test_unlocked_pll_or_other_mclk_pad_does_not_enable_output(self):
        for options in ({"pll_locked":False},{"alternate_mclk":True}):
            with self.subTest(options=options):
                log,regs,_,_ = walk(direct_clock=True,commands="4",**options)
                self.assertNotIn("PROGRAMMED",log)
                self.assertEqual(swap(regs[0xff660020])>>31,0)

    def test_return_from_operating_candidate_to_slow_rate_and_repeated_stop(self):
        for jit in (True,False):
            with self.subTest(jit=jit):
                log,regs,writes,state = walk(jit=jit,direct_clock=True,commands="4r1r4rss")
                self.assertEqual(state,"waiting")
                self.assertEqual(log.count("MCLK1 /2; nominal 200MHz"),2)
                self.assertEqual(log.count("MCLK1 /40; nominal 10MHz"),1)
                self.assertEqual(log.count("STOPPED"),2)
                self.assertEqual(swap(regs[0xff66001c])>>31,0)
                self.assertEqual(swap(regs[0xff660020])>>31,0)
                self.assertNotIn(0xff63445c,[a for a,_ in writes])

    def test_new_route_requires_explicit_cpld_mclk_profile(self):
        with self.assertRaisesRegex(ValueError,"requires"):
            make_straight_header(direct_clock=True)


if __name__ == "__main__":
    unittest.main()
