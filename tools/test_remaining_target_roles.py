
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

    def test_standalone_non_hr_admin_and_operations_roles_are_rejected(self):
        examples = (
            ("Benefits Administrator", "Manage enrollment and benefit plan records."),
            ("Retirement Plan Administrator", "Administer 401(k) plans and fiduciary records."),
            ("Pension Analyst", "Analyze pension funding and plan administration."),
            ("Financial Analyst", "Prepare forecasts, budgets and financial reports."),
            ("Warehouse Supervisor", "Lead warehouse inventory and shipping operations."),
        )
        for title, description in examples:
            with self.subTest(title=title):
                result = evaluate_job({
                    "title": title,
                    "description": description + " HR, onboarding and recruiting are mentioned as partner teams.",
                    "salary": "$90,000",
                    "employment_type": "Full-time",
                })
                self.assertEqual(result.decision, "reject", (title, result))
                self.assertTrue(any("outside the target" in reason or "outside the target HR" in reason
                                    for reason in result.reasons), result)

    def test_hris_specialist_with_real_systems_duties_is_qualified(self):
        result = evaluate_job({
            "title": "HRIS Senior Specialist",
            "description": (
                "Own HRIS implementation and configuration, maintain employee data integrity, "
                "and deliver HR reporting for workforce decisions."
            ),
            "salary": "$90,000",
            "employment_type": "Full-time",
        })
        self.assertNotEqual(result.decision, "reject", result)
        self.assertTrue(any("HRIS role with" in reason for reason in result.reasons), result)

    def test_hris_title_alone_does_not_promote_generic_it_helpdesk_work(self):
        result = evaluate_job({
            "title": "HRIS Support Analyst",
            "description": (
                "Resolve password resets, troubleshoot laptops, manage network tickets, "
                "and provide general IT help-desk support."
            ),
            "salary": "$90,000",
            "employment_type": "Full-time",
        })
        self.assertEqual(result.decision, "review", result)
        self.assertLess(result.score, 58, result)
        self.assertFalse(any("HRIS role with" in reason for reason in result.reasons), result)

    def test_hr_benefits_specialist_remains_reviewable(self):
        result = evaluate_job({
            "title": "HR Benefits Specialist",
            "description": "Supports employee benefits, onboarding, leave administration and employee relations.",
            "salary": "Not disclosed",
            "employment_type": "Full-time",
        })
        self.assertNotEqual(result.decision, "reject", result)


if __name__ == "__main__":
    unittest.main()
