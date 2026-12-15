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

    def test_bare_401k_is_not_misread_as_401_thousand_salary(self):
        self.assertEqual(salary_check("401K")[0], "verify")
        self.assertEqual(salary_check("401(k) match")[0], "verify")
        self.assertEqual(salary_check("$401K")[0], "reject")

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



    def test_contract_duration_does_not_use_hr_experience_years(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "HR Generalist",
            "employment_type": "Contract",
            "salary": "$30 per hour",
            "description": (
                "Requires 5 years of HR experience. "
                "This is a 12-month contract with 40 hours per week."
            ),
        })
        self.assertEqual(result["contract_duration_weeks"], 52.0)
        self.assertEqual(result["weekly_hours"], 40.0)
        self.assertEqual(result["contract_total_min"], 62400.0)
        self.assertEqual(result["annualized_min"], 62400.0)

    def test_vendor_contract_responsibility_does_not_create_contract_estimates(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "HR Manager",
            "employment_type": "Full-time",
            "salary": "$90,000",
            "description": (
                "Manage vendor contracts and procurement relationships. "
                "Requires 5 years of HR experience."
            ),
        })
        self.assertEqual(result, {})

    def test_explicit_contract_duration_is_recognized(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "HR Analyst",
            "employment_type": "Contract",
            "salary": "$35 per hour",
            "description": "12-month contract, 40 hours per week.",
        })
        self.assertEqual(result["contract_duration_weeks"], 52.0)
        self.assertEqual(result["contract_total_min"], 72800.0)


class HourlyScheduleSafetyTests(unittest.TestCase):
    def test_hourly_salary_without_weekly_hours_requires_verification(self):
        self.assertEqual(
            salary_check("$34 per hour", "Full-time")[0],
            "verify"
        )

    def test_hourly_salary_with_explicit_37_5_hours_uses_scheduled_hours(self):
        status, reason = salary_check(
            "$36 per hour", "Full-time", "37.5 hours per week"
        )
        self.assertEqual(status, "pass")
        self.assertIn("37.5 hours per week", reason)

    def test_hourly_salary_with_explicit_30_hours_does_not_assume_full_time(self):
        status, _ = salary_check(
            "$40 per hour", "Part-time", "30 hours per week"
        )
        self.assertEqual(status, "reject")


class BonusExclusionSafetyTests(unittest.TestCase):
    def test_sign_on_bonus_is_not_counted_as_base_salary(self):
        self.assertEqual(
            salary_check("$70k-$90k plus $5k sign-on bonus")[0],
            "pass"
        )

    def test_percentage_annual_bonus_is_not_counted_as_base_salary(self):
        self.assertEqual(
            salary_check("$70k-$90k plus 10% annual bonus")[0],
            "pass"
        )

    def test_commission_amount_is_not_counted_as_base_salary(self):
        self.assertEqual(
            salary_check("$70k-$90k + $5k commission")[0],
            "pass"
        )

    def test_contract_estimates_exclude_sign_on_bonus(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "Contract HR Generalist",
            "employment_type": "Contract",
            "salary": "$70k-$90k plus $5k sign-on bonus",
            "contract_duration": "12 months",
        })
        self.assertEqual(result["annualized_min"], 70000.0)
        self.assertEqual(result["annualized_max"], 90000.0)


class ReversedSalaryRangeSafetyTests(unittest.TestCase):
    def test_reversed_salary_range_requires_verification(self):
        self.assertEqual(salary_check("$90,000-$70,000")[0], "verify")
        self.assertEqual(salary_check("90k to 70k")[0], "verify")

    def test_reversed_contract_salary_range_has_no_estimate(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "Contract HR Generalist",
            "employment_type": "Contract",
            "salary": "$90,000-$70,000",
            "contract_duration": "12 months",
        })
        self.assertEqual(result, {})


class StructuredWeeklyHoursQualificationTests(unittest.TestCase):
    def test_structured_weekly_hours_qualify_hourly_compensation(self):
        result = evaluate_job({
            "title": "HR Generalist",
            "employment_type": "Full-time",
            "salary": "$36 per hour",
            "weekly_hours": 37.5,
            "description": "Supports recruiting, employee relations and HR operations.",
        })
        self.assertEqual(result.salary_status, "pass")

    def test_structured_part_time_hours_are_used_for_hourly_compensation(self):
        result = evaluate_job({
            "title": "HR Generalist",
            "employment_type": "Part-time",
            "salary": "$40 per hour",
            "weekly_hours": 30,
            "description": "Supports recruiting and employee relations.",
        })
        self.assertEqual(result.salary_status, "reject")

    def test_unparseable_structured_hours_do_not_invent_a_schedule(self):
        result = evaluate_job({
            "title": "HR Generalist",
            "employment_type": "Full-time",
            "salary": "$36 per hour",
            "weekly_hours": "schedule varies",
            "description": "Supports recruiting and employee relations.",
        })
        self.assertEqual(result.salary_status, "verify")


class ContractHourlyScheduleSafetyTests(unittest.TestCase):
    def test_contract_hourly_estimate_is_not_annualized_without_hours(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "HR Generalist",
            "employment_type": "Contract",
            "salary": "$34 per hour",
            "description": "12-month contract.",
        })
        self.assertEqual(result, {})

    def test_contract_hourly_estimate_uses_explicit_hours(self):
        from app import contract_estimates

        result = contract_estimates({
            "title": "HR Generalist",
            "employment_type": "Contract",
            "salary": "$34 per hour",
            "weekly_hours": 37.5,
            "description": "12-month contract.",
        })
        self.assertEqual(result["weekly_hours"], 37.5)
        self.assertEqual(result["annualized_min"], 66300.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
