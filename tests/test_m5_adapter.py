"""Check adapter topology and standard BCM-to-header numbering."""

import csv
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class M5AdapterTests(unittest.TestCase):
    def setUp(self):
        with (ROOT / "docs/platforms/bananapi_m5_pistorm2k_signals.csv").open(newline="") as stream:
            self.rows = list(csv.DictReader(stream))

    def test_each_signal_has_a_unique_contact_on_each_board(self):
        for field in ("signal", "pistorm_physical", "m5_physical", "m5_gpio"):
            values = [row[field] for row in self.rows]
            self.assertEqual(len(values), len(set(values)), field)
        for row in self.rows:
            self.assertNotIn(int(row["m5_physical"]), (1, 2, 4, 17))
            self.assertNotIn(int(row["pistorm_physical"]), (1, 2, 4, 17))

    def test_classic_bcm_numbers_resolve_to_the_expected_header_contacts(self):
        # GPIO0..27 -> physical header contacts, independent of M5 mapping.
        bcm_contacts = (27, 28, 3, 5, 7, 29, 31, 26, 24, 21, 19, 23,
                        32, 33, 8, 10, 36, 11, 12, 35, 38, 40, 15, 16, 18, 22, 37, 13)
        for row in self.rows:
            if row["pistorm_bcm"]:
                self.assertEqual(bcm_contacts[int(row["pistorm_bcm"])], int(row["pistorm_physical"]))

    def test_data_bank_is_contiguous_and_clock_is_separate_from_first_probe(self):
        rows = {row["signal"]: row for row in self.rows}
        for bit in range(16):
            self.assertEqual(rows["SD" + str(bit)]["m5_gpio"], "X" + str(bit))
            self.assertEqual(rows["SD" + str(bit)]["stage"], "later_bus")
        self.assertEqual(rows["CPLD_CLK"]["stage"], "leave_open")
        self.assertEqual((rows["TMS_GPIO24"]["m5_physical"], rows["TMS_GPIO24"]["pistorm_physical"]), ("12", "18"))


if __name__ == "__main__":
    unittest.main()
