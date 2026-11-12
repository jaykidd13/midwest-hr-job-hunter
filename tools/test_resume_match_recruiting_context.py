import unittest

from resume_job_match import compare_resume_to_job


class ResumeMatchRecruitingContextTests(unittest.TestCase):

    def test_collaboration_with_recruiting_team_is_not_recruiting_ownership(self):
        description = """
        HR Specialist responsible for employee records and onboarding.
        Partner with the recruiting team to support recruitment activities
        and coordinate hiring events.
        """
        result = compare_resume_to_job(
            "HR professional with employee records and onboarding experience.",
            description,
            "HR Specialist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertNotIn("Recruiting", names)
        self.assertIn("Employee records and HR administration", names)
        self.assertIn("Onboarding and offboarding", names)

    def test_talent_acquisition_collaboration_does_not_hide_real_duties(self):
        description = """
        Partner with Talent Acquisition to source and screen candidates,
        conduct interviews, and manage hiring requisitions.
        """
        result = compare_resume_to_job(
            "HR professional with full-cycle recruiting experience.",
            description,
            "HR Specialist",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertIn("Recruiting", names)

    def test_recruiter_title_remains_a_recruiting_requirement(self):
        result = compare_resume_to_job(
            "HR professional with candidate sourcing experience.",
            "Coordinate with managers and maintain accurate records.",
            "Talent Acquisition Partner",
        )
        names = {item["requirement"] for item in result["requirements"]}
        self.assertIn("Recruiting", names)

    def test_collaboration_filter_preserves_other_hr_evidence(self):
        description = """
        Work closely with the recruiting team on hiring events.
        Maintain employee records and process employment status changes.
        """
        result = compare_resume_to_job(
            "HR professional with employee records and personnel changes experience.",
            description,
            "HR Specialist",
        )
        records = next(
            item for item in result["requirements"]
            if item["requirement"] == "Employee records and HR administration"
        )
        self.assertTrue(records["job_evidence"])
        self.assertTrue(
            any("employee records" in item.lower()
                for item in records["job_evidence"])
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
