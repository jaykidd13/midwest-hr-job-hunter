import unittest

from resume_job_match import compare_resume_to_job


class ResumeMatchPrecisionTests(unittest.TestCase):
    def test_generic_candidate_reference_does_not_prove_recruiting(self):
        result = compare_resume_to_job(
            "Handled candidate workflows and general office administration.",
            "Recruiter responsible for full-cycle recruiting and hiring.",
            "Recruiter",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Recruiting"
        )
        self.assertEqual(item["status"], "partially_supported")

    def test_generic_compliance_reference_does_not_prove_employment_compliance(self):
        result = compare_resume_to_job(
            "Supported general compliance and routine office administration.",
            "HR Specialist responsible for employment compliance and I-9 verification.",
            "HR Specialist",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Employment compliance"
        )
        self.assertEqual(item["status"], "not_evidenced")

    def test_generic_built_reference_does_not_prove_policy_development(self):
        result = compare_resume_to_job(
            "Built weekly schedules and maintained office files.",
            "HR Generalist responsible for policy development.",
            "HR Generalist",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Policies and process improvement"
        )
        self.assertEqual(item["status"], "not_evidenced")

    def test_generic_training_reference_does_not_prove_training_delivery(self):
        result = compare_resume_to_job(
            "Attended annual training and completed assigned tasks.",
            "HR Specialist responsible for employee training programs.",
            "HR Specialist",
        )
        item = next(
            x for x in result["requirements"]
            if x["requirement"] == "Training and employee development"
        )
        self.assertEqual(item["status"], "not_evidenced")


if __name__ == "__main__":
    unittest.main(verbosity=2)
