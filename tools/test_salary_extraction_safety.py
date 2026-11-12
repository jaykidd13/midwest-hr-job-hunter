import unittest

from qualification import (
    extract_description_salary,
    evaluate_job,
    salary_check,
)


class SalaryExtractionSafetyTests(unittest.TestCase):

    def test_401k_benefit_is_not_extracted_as_salary(self):
        description = (
            "Competitive salary and benefits, including a 401(k) match."
        )
        self.assertEqual(extract_description_salary(description), "")

    def test_experience_requirement_is_not_extracted_as_salary(self):
        description = "Salary: DOE; must have 5 years of HR experience."
        self.assertEqual(extract_description_salary(description), "")

    def test_explicit_salary_and_abbreviated_range_still_extract(self):
        self.assertEqual(
            extract_description_salary("Base salary: $85,000 annually."),
            "$85,000"
        )
        self.assertEqual(
            extract_description_salary("Salary range: 70-80k annually."),
            "$70-$80k"
        )
        self.assertEqual(
            salary_check("$85,000")[0],
            "pass"
        )

    def test_missing_salary_routes_hr_role_to_verification(self):
        job = {
            "title": "HR Manager",
            "employment_type": "Full-time",
            "salary": "",
            "description": (
                "Competitive salary and benefits, including a 401(k) match. "
                "Requires 5 years of HR experience. Responsible for employee "
                "relations, recruiting, onboarding, leave administration, "
                "benefits, compliance and manager support."
            ),
        }
        result = evaluate_job(job)
        self.assertEqual(result.salary_status, "verify")
        self.assertEqual(result.decision, "salary_verification")


if __name__ == "__main__":
    unittest.main(verbosity=2)
