import unittest
from qualification import salary_check, _salary_numbers


class AbbreviatedSalaryRangeTests(unittest.TestCase):
    def test_second_endpoint_k_scales_first_endpoint(self):
        self.assertEqual(_salary_numbers("140-160k"), [140000, 160000])
        self.assertEqual(salary_check("140-160k")[0], "pass")

    def test_first_endpoint_k_scales_second_endpoint(self):
        self.assertEqual(_salary_numbers("140k-160"), [140000, 160000])
        self.assertEqual(salary_check("140k-160")[0], "pass")

    def test_dollar_sign_range_with_abbreviated_k(self):
        self.assertEqual(_salary_numbers("$70-$80k"), [70000, 80000])
        self.assertEqual(salary_check("$70-$80k")[0], "pass")

    def test_starting_salary_above_ceiling_still_rejects(self):
        self.assertEqual(salary_check("150k-170k")[0], "reject")

    def test_range_below_floor_still_rejects(self):
        self.assertEqual(salary_check("50k-60k")[0], "reject")


if __name__ == "__main__":
    unittest.main()
