import unittest
from qualification import evaluate_job


class HRISTitleClassificationTests(unittest.TestCase):
    def test_hris_senior_specialist_with_hr_systems_duties_is_qualified(self):
        result = evaluate_job({
            "title": "HRIS Senior Specialist",
            "salary": "$92,800-$127,600",
            "description": (
                "Administer and configure HRIS platforms and workflows. "
                "Lead system implementation, integrations, data integrity, "
                "HR reporting, employee records, onboarding, benefits "
                "administration, and support HR operations. Partner with "
                "Human Resources leaders and vendors to improve system "
                "performance and compliance."
            ),
        })
        self.assertTrue(any("HRIS and HR technology role" in r for r in result.reasons))
        self.assertGreaterEqual(result.score, 58)
        self.assertIn(result.decision, ("qualified", "strong_match", "review"))

    def test_hris_analyst_title_is_recognized(self):
        result = evaluate_job({
            "title": "Senior HRIS Analyst",
            "salary": "$95,000",
            "description": (
                "Support HRIS configuration, data integrity, reporting, "
                "employee lifecycle workflows, and HR system implementation."
            ),
        })
        self.assertTrue(any("HRIS and HR technology role" in r for r in result.reasons))

    def test_generic_it_systems_specialist_is_not_promoted_by_incidental_hris(self):
        result = evaluate_job({
            "title": "IT Systems Specialist",
            "salary": "$95,000",
            "description": (
                "Manage servers, endpoint support, networking, and security. "
                "Occasionally coordinate access to the HRIS platform."
            ),
        })
        self.assertLess(result.score, 58)
        self.assertEqual(result.decision, "reject")

    def test_standalone_payroll_specialist_remains_excluded(self):
        result = evaluate_job({
            "title": "HRIS Payroll Specialist",
            "salary": "$90,000",
            "description": (
                "Process payroll, reconcile payroll accounts, and maintain "
                "payroll records. Limited HR systems responsibilities."
            ),
        })
        self.assertEqual(result.decision, "reject")


if __name__ == "__main__":
    unittest.main()
