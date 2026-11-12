import unittest

from qualification import salary_check


class SalaryStartingPointBoundaryTests(unittest.TestCase):

    def test_lower_endpoint_139999_passes(self):
        status, _ = salary_check("$139,999 - $160,000", "full-time")
        self.assertEqual(status, "pass")

    def test_lower_endpoint_140000_passes(self):
        status, _ = salary_check("$140,000 - $160,000", "full-time")
        self.assertEqual(status, "pass")

    def test_lower_endpoint_140001_is_rejected(self):
        status, _ = salary_check("$140,001 - $170,000", "full-time")
        self.assertEqual(status, "reject")

    def test_65000_to_80000_is_review_overlap(self):
        status, _ = salary_check("$65,000 - $80,000", "full-time")
        self.assertEqual(status, "overlap")


if __name__ == "__main__":
    unittest.main()
