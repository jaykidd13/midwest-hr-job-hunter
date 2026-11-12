
import unittest

from discovery import is_relevant_job
from qualification import evaluate_job


HR_DESCRIPTION = """
The HR Manager leads human resources operations, employee relations,
recruiting, onboarding, benefits administration, employee engagement,
performance management, compliance, and manager support.
The position advises managers, handles employee concerns,
coordinates hiring, and administers HR policies.
"""


class RemainingTargetRoleTests(unittest.TestCase):

    def test_hr_manager_survives_discovery(self):
        self.assertTrue(is_relevant_job({
            "title": "HR Manager",
            "description": HR_DESCRIPTION,
        }))

    def test_hr_manager_is_not_rejected_by_qualification(self):
        result = evaluate_job({
            "title": "HR Manager",
            "description": HR_DESCRIPTION,
            "salary": "$90,000",
            "employment_type": "Full-time",
        })
        self.assertNotEqual(result.decision, "reject", result)

    def test_sales_recruiter_survives_discovery(self):
        self.assertTrue(is_relevant_job({
            "title": "Sales Recruiter",
            "description": "Recruiting, candidate sourcing and interviewing.",
        }))

    def test_standalone_payroll_specialist_is_rejected(self):
        result = evaluate_job({
            "title": "Payroll Specialist",
            "description": (
                "Process payroll, deductions, garnishments, tax withholding "
                "and payroll reports."
            ),
            "salary": "$90,000",
            "employment_type": "Full-time",
        })
        self.assertEqual(result.decision, "reject", result)


if __name__ == "__main__":
    unittest.main()
