import unittest
from qualification import evaluate_job


class HRExperienceRangeTests(unittest.TestCase):
    def evaluate_description(self, description):
        return evaluate_job({
            "title": "Human Resources Manager",
            "salary": "$90,000",
            "description": description,
        })

    def experience_messages(self, result):
        return [
            item for item in result.missing_or_unclear
            if "years of HR experience" in item
        ]

    def test_range_5_to_7_uses_lower_endpoint(self):
        result = self.evaluate_description(
            "Requires 5-7 years of HR experience."
        )
        self.assertEqual(self.experience_messages(result), [])

    def test_range_6_to_8_triggers_review_at_six(self):
        result = self.evaluate_description(
            "Requires 6-8 years of human resources experience."
        )
        self.assertEqual(
            self.experience_messages(result),
            ["Posting requires 6 years of HR experience. "
             "Flagged for individual review."]
        )

    def test_range_5_to_6_does_not_trigger_review(self):
        result = self.evaluate_description(
            "Requires 5-6 years of HR experience."
        )
        self.assertEqual(self.experience_messages(result), [])

    def test_preferred_seven_years_does_not_trigger_experience_rule(self):
        result = self.evaluate_description(
            "7 years of HR experience preferred."
        )
        self.assertEqual(self.experience_messages(result), [])


if __name__ == "__main__":
    unittest.main()
