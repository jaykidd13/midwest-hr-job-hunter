import unittest

from resume_job_match import compare_resume_to_job


RESUME = """
PROFESSIONAL SUMMARY
Human Resources professional with manufacturing experience.
Employee relations, investigations, full-cycle recruiting,
compensation analysis, HRIS administration, and compliance.

PROFESSIONAL EXPERIENCE
HR Generalist, Avalon Housing
Manage recruiting, candidate workflows, onboarding, and personnel changes.
Coordinate FMLA requests, ADA interactive process, and return-to-work.
Maintain weekly timecard audits and payroll continuity.
Process wage updates, benefit deductions, and employment status changes.

HR Generalist, TAC Manufacturing
Led full-cycle recruiting at an approximately 800-associate Tier 1 automotive facility.
Completed 75+ hires and reduced time to hire from 37.6 to 9.9 days.
Conducted employee-relations work and workplace investigations involving
harassment and misconduct.
Supported ADP-to-Paycor HRIS migration.
Analyzed merit and promotion decisions for 676 employees.
Prepared wage recommendations and built Excel dashboards for headcount and turnover.
Revised handbook policies and coached managers on progressive discipline.

HR Manager, Boling Janitorial Services
Established onboarding, performance improvement plans, workplace investigations,
and employment documentation.
Managed Michigan employment compliance and unemployment claims.
"""


class ResumeJobMatchTests(unittest.TestCase):
    def test_identifies_supported_and_partial_evidence(self):
        job = """
        HR Generalist responsibilities include employee relations,
        workplace investigations, recruiting, onboarding, HRIS administration,
        payroll processing, benefits enrollment, and OSHA recordkeeping.
        """
        result = compare_resume_to_job(RESUME, job, "HR Generalist")
        items = {x["requirement"]: x for x in result["requirements"]}

        self.assertEqual(items["Employee relations"]["status"], "supported")
        self.assertEqual(items["Recruiting"]["status"], "supported")
        self.assertEqual(items["Onboarding and offboarding"]["status"], "supported")
        self.assertEqual(items["HRIS and HR technology"]["status"], "supported")
        self.assertEqual(items["Payroll administration"]["status"], "partially_supported")
        self.assertEqual(items["Workforce safety and OSHA"]["status"], "not_evidenced")

        payroll = items["Payroll administration"]
        self.assertTrue(payroll["resume_evidence"])
        self.assertTrue(payroll["job_evidence"])

    def test_identifies_munson_style_hr_specialist_requirements(self):
        job = """
        HR Specialist. Verify employment eligibility, issue employee IDs,
        conduct background checks, process job transfers and position changes,
        maintain accurate employee records, coordinate contractor onboarding,
        and support regulatory compliance.
        """
        result = compare_resume_to_job(RESUME, job, "HR Specialist")
        items = {x["requirement"]: x["status"] for x in result["requirements"]}

        self.assertEqual(items["Employee records and HR administration"], "supported")
        self.assertEqual(items["Onboarding and offboarding"], "supported")
        self.assertEqual(items["Employment compliance"], "supported")

    def test_rejects_non_hr_role_for_comparison(self):
        result = compare_resume_to_job(
            RESUME,
            "Operate forklifts, rotate warehouse inventory, and load trailers.",
            "Warehouse Operator",
        )
        self.assertEqual(result["status"], "not_hr_role")
        self.assertEqual(result["requirements"], [])

    def test_missing_resume_and_job_description_are_actionable(self):
        self.assertEqual(
            compare_resume_to_job("", "HR Specialist")["status"],
            "needs_attention",
        )
        self.assertEqual(
            compare_resume_to_job(RESUME, "")["status"],
            "needs_attention",
        )

    def test_unmentioned_requirements_are_not_invented(self):
        result = compare_resume_to_job(
            RESUME,
            "HR Specialist responsible for employee relations.",
            "HR Specialist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertIn("Employee relations", names)
        self.assertNotIn("Payroll administration", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
