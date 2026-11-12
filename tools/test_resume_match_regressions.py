import unittest

from resume_job_match import compare_resume_to_job, _looks_truncated


class ResumeMatchRegressionTests(unittest.TestCase):

    def test_collaboration_with_talent_acquisition_is_not_recruiting(self):
        description = """
        You'll work closely with Talent Acquisition, Security, Employee Health,
        managers, and HR Business Partners to maintain compliance with
        regulatory requirements while delivering an exceptional employee experience.
        Verify employment eligibility, conduct background checks,
        process job transfers, and maintain accurate employee records.
        """
        result = compare_resume_to_job(
            "Human Resources professional with full-cycle recruiting experience.",
            description,
            "HR Specialist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertNotIn("Recruiting", names)
        self.assertIn("Employee records and HR administration", names)

    def test_actual_recruiting_duties_are_not_filtered(self):
        description = """
        Partner with Talent Acquisition to source and screen candidates,
        conduct interviews, and manage hiring requisitions.
        """
        result = compare_resume_to_job(
            "Human Resources professional with full-cycle recruiting experience.",
            description,
            "HR Specialist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertIn("Recruiting", names)

    def test_visibly_truncated_hr_description_needs_attention(self):
        description = (
            "Become part of our team as an HR Service Delivery Partner. "
            "Serve as a central escalation point for HR service issues. "
            "Collaborate with HR leaders to resolve concerns and prevent "
            "recurrence. SUMMARY Accessible to associates, managers and "
            "executive leaders for managing response and resolution of "
            "Human Resources service issues occurring at the market l"
        )
        result = compare_resume_to_job(
            "Human Resources professional with employee relations experience.",
            description,
            "HR Service Delivery Partner",
        )
        self.assertEqual(result["status"], "needs_attention")
        self.assertIn("truncated", result["reason"].lower())
        self.assertEqual(result["requirements"], [])

    def test_short_complete_description_is_not_flagged(self):
        result = compare_resume_to_job(
            "Human Resources professional with onboarding experience.",
            "HR Specialist supports employee records and onboarding.",
            "HR Specialist",
        )
        self.assertNotEqual(result["status"], "needs_attention")

    def test_normal_complete_long_description_is_not_flagged(self):
        description = (
            "HR Specialist responsibilities include employee records, "
            "onboarding, and employment compliance. " * 8
        )
        self.assertFalse(_looks_truncated(description))

    def test_short_incomplete_description_is_not_automatically_flagged(self):
        self.assertFalse(_looks_truncated("HR Specialist supports employees."))


    def test_generic_hiring_and_fair_chance_boilerplate_are_not_recruiting(self):
        description = """
        We're hiring a People Operations Generalist to run day-to-day operations.
        Maintain employee records, process payroll, and support benefits enrollment.
        We will consider qualified applicants under the Fair Chance Initiative for Hiring Ordinance.
        """
        result = compare_resume_to_job(
            "Human Resources professional with full-cycle recruiting experience.",
            description,
            "People Operations Generalist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertNotIn("Recruiting", names)

    def test_actual_recruiting_responsibilities_are_recognized(self):
        description = """
        Source candidates, screen applicants, conduct interviews, and manage hiring requisitions.
        """
        result = compare_resume_to_job(
            "Human Resources professional with full-cycle recruiting experience.",
            description,
            "HR Generalist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertIn("Recruiting", names)

    def test_benefit_deductions_and_cobra_are_partial_not_full_administration(self):
        description = """
        Support benefits enrollment and changes, and answer everyday employee questions.
        """
        resume = """
        Processed benefit deductions and coordinated COBRA notifications.
        """
        result = compare_resume_to_job(resume, description, "HR Specialist")
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Benefits administration"
        )
        self.assertEqual(item["status"], "partially_supported")

    def test_explicit_benefits_enrollment_experience_is_supported(self):
        result = compare_resume_to_job(
            "Administered benefits enrollment and employee benefit changes.",
            "HR Specialist responsible for benefits enrollment.",
            "HR Specialist",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Benefits administration"
        )
        self.assertEqual(item["status"], "supported")

    def test_fleet_records_do_not_establish_osha_experience(self):
        result = compare_resume_to_job(
            "Reviewed fleet driver records and maintained employee files.",
            "Support site safety, maintain OSHA recordkeeping, and help with incident reporting.",
            "People Operations Generalist",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Workforce safety and OSHA"
        )
        self.assertEqual(item["status"], "not_evidenced")

    def test_explicit_osha_and_safety_experience_is_supported(self):
        result = compare_resume_to_job(
            "Maintained OSHA 300 logs and coordinated workplace incident reporting and safety training.",
            "HR Generalist responsible for OSHA recordkeeping and incident reporting.",
            "HR Generalist",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Workforce safety and OSHA"
        )
        self.assertEqual(item["status"], "supported")

    def test_osha_recordkeeping_does_not_create_employee_records_evidence(self):
        result = compare_resume_to_job(
            "Human Resources professional with employee records experience.",
            "Keep OSHA recordkeeping current.",
            "HR Specialist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertNotIn("Employee records and HR administration", names)
        self.assertIn("Workforce safety and OSHA", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
