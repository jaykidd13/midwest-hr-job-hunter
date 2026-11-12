import unittest

from resume_job_match import compare_resume_to_job, _is_hr_role


RESUME = "Human Resources professional with employee relations experience."


class ResumeMatchClassificationTests(unittest.TestCase):
    def test_hourly_wage_abbreviations_are_not_hr_job_signals(self):
        description = """
        Warehouse Operator responsible for loading trailers and rotating inventory.
        Pay is $25/hr for 40 hrs per week. Overtime is paid per hr.
        """
        self.assertFalse(_is_hr_role("Warehouse Operator", description))

    def test_incidental_talent_acquisition_and_boilerplate_are_not_enough(self):
        description = """
        Operate warehouse equipment and maintain inventory.
        Coordinate with Talent Acquisition during hiring events.
        We are an equal opportunity employer. Reasonable accommodations may be made.
        """
        result = compare_resume_to_job(
            RESUME, description, "Warehouse Operator"
        )
        self.assertEqual(result["status"], "not_hr_role")
        self.assertEqual(result["requirements"], [])

    def test_explicit_hr_and_recruiting_titles_are_recognized(self):
        titles = (
            "HR Specialist",
            "HR Service Delivery Partner",
            "People Operations Generalist",
            "Recruiter",
            "Employee Relations Manager",
        )
        for title in titles:
            with self.subTest(title=title):
                self.assertTrue(_is_hr_role(title, "General job description."))

    def test_multiple_substantive_hr_responsibilities_are_recognized(self):
        description = """
        Manage employee records and personnel administration.
        Coordinate benefits enrollment and leave administration.
        """
        self.assertTrue(_is_hr_role("People Coordinator", description))

    def test_one_hr_responsibility_in_generic_job_is_not_enough(self):
        description = """
        Work with the Talent Acquisition department on occasional hiring events.
        """
        self.assertFalse(_is_hr_role("Operations Coordinator", description))

    def test_hourly_abbreviation_does_not_override_real_hr_title(self):
        description = """
        Pay is $25/hr. Coordinate employee relations and workplace investigations.
        """
        self.assertTrue(_is_hr_role("HR Generalist", description))


if __name__ == "__main__":
    unittest.main(verbosity=2)
