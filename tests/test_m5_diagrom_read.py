"""Independent decoded-code checks of bounded physical ROM/RAM transactions."""

from pathlib import Path
import re
import unittest

from test_m5_straight_header import walk
import test_m5_cpld_write as write_tests
from m5_cpld_status import make_cpld_status
from check_m5_rom_capture import compare_capture


class DiagromReadTests(unittest.TestCase):
    def test_idle_boot_and_RAM_before_ROM_do_not_issue_bus_cycles(self):
        trace = []
        log, regs, _, state = walk(rom_read=True, commands="mrsh1234w", protocol_trace=trace)
        self.assertEqual(state, "waiting")
        self.assertIn("RAM REFUSED", log)
        self.assertEqual(trace, [("write",3,0)])
        write_tests.CpldWriteTests.assert_released(self, regs)

    def test_two_samples_use_expected_addresses_and_preserve_every_data_bit(self):
        addresses = list(range(0xf80000, 0xf80020, 2)) + [0xf81000,0xf90000,0xfffffe,0,2,4,6]
        memory = {a:(1 << n if n < 16 else 0x1234+n) for n,a in enumerate(addresses) if a >= 0xf80000}
        expected = [memory[a if a >= 0xf80000 else a+0xf80000] for a in addresses]
        for jit in (True, False):
            trace = []
            log, regs, _, state = walk(jit=jit, rom_read=True, commands="p", rom_words=memory,
                                       protocol_trace=trace)
            self.assertEqual(state, "waiting")
            self.assertEqual([event[1] for event in trace if event[0] == "read"], addresses * 2)
            self.assertEqual([int(v, 16) for v in re.findall(r'\[RR\] DATA=([0-9A-F]{8})', log)],
                             expected * 2)
            self.assertEqual([event for event in trace if event[:2] == ("write", 3)], [("write",3,0),("write",3,0),("write",3,2),("write",3,0)])
            self.assertFalse(any(event[0] == "ram_write" or event[:2] == ("write", 0) for event in trace))
            self.assertIn("SAMPLE COMPLETE", log)
            self.assertNotIn("ROM PASS", log)  # byte comparison is a separate host operation
            write_tests.CpldWriteTests.assert_released(self, regs)

    def test_RAM_word_byte_lanes_and_original_restoration_in_both_modes(self):
        for jit, original in ((True, 0x67ab), (False, 0x8910)):
            memory, trace = {0x40000: original}, []
            log, regs, _, state = walk(jit=jit, rom_read=True, commands="pm", ram_words=memory,
                                       protocol_trace=trace)
            self.assertEqual(state, "waiting")
            self.assertEqual(memory, {0x40000: original})
            self.assertIn("RAM BYTE UDS PASS", log)
            self.assertIn("RAM BYTE LDS PASS", log)
            self.assertIn("RAM PASS; original restored", log)
            self.assertEqual([e for e in trace if e[0] == "ram_write"], [
                ("ram_write",0x40000,4,0), ("ram_write",0x40000,4,0xffff),
                ("ram_write",0x40000,4,0xaa55), ("ram_write",0x40000,4,0x55aa),
                ("ram_write",0x40000,0x104,0xa5a5), ("ram_write",0x40001,0x104,0x5a5a),
                ("ram_write",0x40000,4,original)])
            self.assertEqual([e for e in trace if e[:2] == ("write",3)], [("write",3,0)] + [("write",3,0),("write",3,2),("write",3,0)] * 2)
            write_tests.CpldWriteTests.assert_released(self, regs)

    def test_missing_TXN_start_or_completion_halts_and_cannot_retry(self):
        for fault, stage in (("no_start", "00000201"), ("timeout", "00000204")):
            trace = []
            log, regs, _, state = walk(rom_read=True, commands="pmpp", rom_fault=fault,
                                       protocol_trace=trace)
            self.assertEqual(state, "halted")
            self.assertIn("stage=" + stage, log)
            self.assertNotIn("SAMPLE COMPLETE", log)
            self.assertNotIn("RAM BEGIN", log)
            self.assertLessEqual(len([e for e in trace if e[0] == "read"]), 1)
            write_tests.CpldWriteTests.assert_released(self, regs)

    def test_ignored_RAM_writes_or_swapped_lanes_never_claim_success(self):
        for fault in ("ignore_write", "swap_lanes", "overlay_stuck"):
            log, regs, _, state = walk(rom_read=True, commands="pm", ram_fault=fault)
            self.assertEqual(state, "halted")
            self.assertNotIn("RAM PASS;", log)
            self.assertIn("CPLD cycle/RAM may be changed", log)
            write_tests.CpldWriteTests.assert_released(self, regs)

    def test_packet_and_clock_faults_cleanup_without_release_or_RAM_write(self):
        for stage in (49, 0x214, 0x217, 0x218, 0x21b, 0x21c):
            trace = []
            log, regs, _, state = walk(rom_read=True, commands="pm", fail_stage=stage,
                                       protocol_trace=trace)
            self.assertEqual(state, "halted")
            self.assertNotIn("SAMPLE COMPLETE", log)
            self.assertNotIn("RAM BEGIN", log)
            self.assertFalse(any(e[0] == "ram_write" for e in trace))
            write_tests.CpldWriteTests.assert_released(self, regs)

    def test_earlier_installed_reset_payload_remains_byte_identical(self):
        root = Path(__file__).resolve().parents[1]
        for jit, name in ((True,"jit-input.hunk"), (False,"interpreter-input.hunk")):
            self.assertEqual(make_cpld_status(jit, amiga_reset=True),
                             (root / "build-m5/amiga-reset" / name).read_bytes())
        for flag in ("amiga_reset", "status_write", "data_turnaround", "operating_checks"):
            with self.assertRaisesRegex(ValueError, "Select one"):
                make_cpld_status(rom_read=True, **{flag:True})

    def test_compare_capture_checks_byte_order_alias_vectors_stability_and_completeness(self):
        # Host comparison consumes decoded physical words, never the source
        # image directly as its output. Include different data at sparse reads.
        rom = bytes(range(256)) * 2048
        addresses = list(range(0xf80000,0xf80020,2)) + [0xf81000,0xf90000,0xfffffe,0,2,4,6]
        text = ""
        for sample in (1,2):
            text += f"[RR] SAMPLE {sample} BEGIN\n"
            for address in addresses:
                offset = address & 0x7ffff
                value = int.from_bytes(rom[offset:offset+2],"big")
                text += f"[RR] READ={address:08X}\n[RR] DATA={value:08X}\n"
            text += f"[RR] SAMPLE {sample} END\n"
        text += "[RR] SAMPLE COMPLETE (JIT); compare ROM bytes; RESET HELD\n"
        self.assertTrue(compare_capture(text,rom)["pass"])
        swapped = bytearray(rom)
        swapped[0::2],swapped[1::2] = rom[1::2],rom[0::2]
        self.assertEqual(compare_capture(text,swapped)["runs"][0]["matching_formats"],
                         ["swapped bytes in each word"])
        self.assertFalse(compare_capture(text.replace("DATA=00000001","DATA=0000FFFF",1),rom)["pass"])
        self.assertFalse(compare_capture(text.replace("[RR] SAMPLE COMPLETE", "INCOMPLETE"),rom)["pass"])
        self.assertFalse(compare_capture(text + "[RR] SAMPLE 1 BEGIN\n",rom)["pass"])
        self.assertFalse(compare_capture(text.replace("READ=00000006", "READ=00000008"),rom)["pass"])


if __name__ == "__main__":
    unittest.main()
