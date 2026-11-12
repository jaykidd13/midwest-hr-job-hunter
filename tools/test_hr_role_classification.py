import unittest
from resume_job_match import _is_hr_role


class HRRoleClassificationTests(unittest.TestCase):
    def test_benefits_specialist_is_hr_role(self):
        self.assertTrue(_is_hr_role("Benefits Specialist", ""))

    def test_compensation_analyst_is_hr_role(self):
        self.assertTrue(_is_hr_role("Compensation Analyst", ""))

    def test_hris_administrator_is_hr_role(self):
        self.assertTrue(_is_hr_role("HRIS Administrator", ""))

    def test_standalone_payroll_specialist_is_not_hr_role(self):
        self.assertFalse(_is_hr_role("Payroll Specialist", ""))

    def test_total_rewards_manager_is_hr_role(self):
        self.assertTrue(_is_hr_role("Total Rewards Manager", ""))


if __name__ == "__main__":
    unittest.main()
