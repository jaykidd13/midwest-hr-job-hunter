"""Required HR experience rule (audit Finding 2). PROPOSED, not yet installed.

Owner decision, 2026-11-08:
  * minimum required HR experience below 6 years  -> eligible
  * minimum required HR experience of exactly 6   -> review
  * minimum required HR experience of 7 or more   -> reject
  * a range is judged by its LOWER endpoint ("5 to 7" means 5 meets it)
  * preferred experience alone never triggers the rule

Where it goes: tools/test_required_experience_rule.py

Relationship to tools/test_qualification_experience_ranges.py:
  * test_preferred_seven_years_does_not_trigger_experience_rule is still
    correct and is NOT duplicated here (this file uses different guard phrasings).
  * test_range_ending_at_seven_triggers_hard_rejection,
    test_range_ending_at_eight_triggers_hard_rejection and
    test_range_ending_at_six_triggers_review assert the OLD upper-endpoint
    rule. They contradict the decision above and must be deleted or updated
    in the same change that fixes the production code.

Tests marked "[fails today]" in their docstring describe a verified defect and
are expected to fail until the production code is fixed. Tests marked
"[guard]" pass today and must keep passing.
"""
import re
import unittest

from qualification import evaluate_job

ELIGIBLE = ("strong_match", "qualified")

# A posting that scores well with no experience sentence, so any change in the
# decision is caused by the experience sentence under test.
BASE_DESCRIPTION = (
    "Full-cycle HR responsibilities: onboarding, employee relations, "
    "workplace investigations, corrective action, benefits administration, "
    "FMLA and ADA leave administration, HRIS, performance management, "
    "manager coaching, compliance, manufacturing environment, SHRM-CP. "
)


class ExperienceRuleCase(unittest.TestCase):
    def evaluate(self, sentence):
        return evaluate_job({
            "title": "HR Business Partner",
            "salary": "$95,000",
            "employment_type": "Full-time",
            "description": BASE_DESCRIPTION + sentence,
        })

    @staticmethod
    def experience_gaps(result):
        return [g for g in result.missing_or_unclear
                if "years of HR experience" in g]

    def assert_eligible(self, sentence):
        result = self.evaluate(sentence)
        self.assertIn(result.decision, ELIGIBLE, sentence)
        self.assertEqual(self.experience_gaps(result), [], sentence)

    def assert_review_at_six(self, sentence):
        result = self.evaluate(sentence)
        self.assertEqual(result.decision, "review", sentence)
        gaps = self.experience_gaps(result)
        self.assertEqual(len(gaps), 1, sentence)
        self.assertRegex(gaps[0], r"requires 6 years", sentence)

    def assert_rejected(self, sentence, minimum):
        result = self.evaluate(sentence)
        self.assertEqual(result.decision, "reject", sentence)
        gaps = self.experience_gaps(result)
        self.assertTrue(
            any(re.search(r"requires %d\+ years" % minimum, g) for g in gaps),
            "%s -> %r" % (sentence, gaps),
        )


class BaselineSanityTests(ExperienceRuleCase):
    def test_strong_posting_with_no_experience_sentence_is_eligible(self):
        """[guard] Proves failures below are caused by the experience sentence."""
        self.assert_eligible("")


class RangeUsesLowerEndpointTests(ExperienceRuleCase):
    SHAPES = (
        "Requires {r} years of HR experience.",
        "Requires {r} years of experience in human resources.",
        "HR experience of {r} years is required.",
        "HR experience: {r} years.",
    )

    def each_shape(self, rng):
        for shape in self.SHAPES:
            yield shape.format(r=rng)

    def test_range_with_lower_endpoint_below_six_is_eligible_even_when_upper_is_seven_or_more(self):
        """[fails today] 5 to 7, 5 to 6, 3 to 5 and 5 to 10 are all eligible."""
        for rng in ("5 to 7", "5 to 6", "3 to 5", "5 to 10", "4-8", "5 - 7",
                    "5\u20137"):
            for sentence in self.each_shape(rng):
                with self.subTest(sentence=sentence):
                    self.assert_eligible(sentence)

    def test_range_with_lower_endpoint_of_six_is_flagged_for_review(self):
        """[fails today] 6 to 8 and 6 to 7 need individual review."""
        for rng in ("6 to 8", "6-8", "6 to 7", "6\u20139"):
            for sentence in self.each_shape(rng):
                with self.subTest(sentence=sentence):
                    self.assert_review_at_six(sentence)

    def test_range_with_lower_endpoint_of_seven_or_more_is_rejected(self):
        """[fails today] 7 to 10 requires at least 7, so it is rejected."""
        for rng, minimum in (("7 to 10", 7), ("7-8", 7), ("8 to 12", 8),
                             ("10 to 15", 10)):
            for sentence in self.each_shape(rng):
                with self.subTest(sentence=sentence):
                    self.assert_rejected(sentence, minimum)

    def test_review_and_rejection_messages_name_the_lower_endpoint_only(self):
        """[fails today] The explanation must not claim the upper endpoint."""
        review = self.evaluate("Requires 6 to 8 years of HR experience.")
        text = " ".join(review.missing_or_unclear)
        self.assertIn("6 years", text)
        self.assertNotIn("8+", text)
        reject = self.evaluate("Requires 7 to 10 years of HR experience.")
        text = " ".join(reject.missing_or_unclear)
        self.assertIn("7+ years", text)
        self.assertNotIn("10+", text)

    def test_range_with_open_ended_upper_endpoint_uses_the_lower_endpoint(self):
        """[fails today] '5 to 7+ years' still means 5 meets the minimum."""
        self.assert_eligible("Requires 5 to 7+ years of HR experience.")
        self.assert_review_at_six("Requires 6 to 8+ years of HR experience.")

    def test_spelled_out_ranges_use_the_lower_endpoint(self):
        """[fails today] five to seven eligible, six to eight review, seven to ten reject."""
        self.assert_eligible("Requires five to seven years of HR experience.")
        self.assert_review_at_six("Requires six to eight years of HR experience.")
        self.assert_rejected(
            "Requires seven to ten years of HR experience.", 7)


class SingleNumberRequirementTests(ExperienceRuleCase):
    def test_below_six_years_is_eligible(self):
        """[guard] 3, 4 and 5 required years (with or without a plus) are eligible."""
        for sentence in ("Requires 3 years of HR experience.",
                         "Requires 4+ years of HR experience.",
                         "Requires 5 years of progressive HR experience.",
                         "5+ years of HR experience required."):
            with self.subTest(sentence=sentence):
                self.assert_eligible(sentence)

    def test_exactly_six_years_is_review(self):
        """[guard] Six required years is flagged, not rejected."""
        for sentence in ("Requires 6 years of HR experience.",
                         "6+ years of HR experience required."):
            with self.subTest(sentence=sentence):
                self.assert_review_at_six(sentence)

    def test_seven_or_more_years_in_standard_wording_is_rejected(self):
        """[guard] The wording the current patterns already recognize."""
        self.assert_rejected("Requires 7 years of HR experience.", 7)
        self.assert_rejected("8+ years of HR experience required.", 8)
        self.assert_rejected("At least 7 years of progressive HR experience.", 7)


class WordingThatSlipsThroughTests(ExperienceRuleCase):
    """Each phrase means 7 or more required years and must be rejected."""

    def test_seven_or_more_years_wording_is_rejected(self):
        """[fails today] 'N or more years'."""
        self.assert_rejected("Requires 7 or more years of HR experience.", 7)

    def test_spelled_out_seven_years_is_rejected(self):
        """[fails today] Numbers written as words."""
        self.assert_rejected(
            "Seven years of human resources experience required.", 7)

    def test_related_hr_experience_wording_is_rejected(self):
        """[fails today] 'of related HR experience'."""
        self.assert_rejected("8+ years of related HR experience required.", 8)

    def test_years_of_experience_leading_hr_teams_is_rejected(self):
        """[fails today] Leadership phrasing for senior roles."""
        self.assert_rejected("10+ years of experience leading HR teams.", 10)

    def test_minimum_years_of_experience_in_an_hr_role_is_rejected(self):
        """[fails today] 'in an HR role' (article between 'in' and 'HR')."""
        self.assert_rejected("Minimum 8 years of experience in an HR role.", 8)

    def test_years_of_experience_as_an_hr_generalist_is_rejected(self):
        """[fails today] 'as an HR generalist'."""
        self.assert_rejected(
            "8 years of experience as an HR generalist required.", 8)

    def test_required_years_survive_a_preferred_certification_in_the_same_sentence(self):
        """[fails today] 'preferred' modifies the certification, not the years."""
        self.assert_rejected(
            "Bachelor's degree and 8 years of HR experience required, "
            "SHRM-CP preferred.", 8)

    def test_required_years_survive_an_ideally_clause_about_industry(self):
        """[fails today] 'ideally in manufacturing' modifies the industry."""
        self.assert_rejected(
            "7+ years of HR experience required, ideally in manufacturing.", 7)

    def test_required_years_survive_a_parenthetical_a_plus_note(self):
        """[fails today] '(SHRM-SCP a plus)' modifies the certification."""
        self.assert_rejected(
            "8+ years of HR experience required (SHRM-SCP a plus).", 8)

    def test_required_years_survive_a_bonus_mention_in_a_separate_clause(self):
        """[fails today] 'bonus' currently counts as a preferred-experience word."""
        self.assert_rejected(
            "Requires 8 years of HR experience, plus an annual bonus.", 8)


class PreferredExperienceGuardTests(ExperienceRuleCase):
    """Preferred experience alone must never trigger the rule."""

    def test_preferred_years_alone_do_not_trigger_the_rule(self):
        """[guard] Different phrasings from the existing preferred-years test."""
        for sentence in ("Preferred: 10 years of human resources experience.",
                         "Ideally 9 years of HR experience.",
                         "8 years of HR experience is a plus.",
                         "Preferably 7+ years of HR experience.",
                         "Desired: 8 years of HR experience.",
                         "8+ years of HR experience is nice to have."):
            with self.subTest(sentence=sentence):
                self.assert_eligible(sentence)

    def test_preferred_range_alone_does_not_trigger_the_rule(self):
        """[guard] A preferred range is ignored as a whole."""
        self.assert_eligible("Preferred: 7 to 10 years of HR experience.")
        self.assert_eligible("6 to 8 years of HR experience is preferred.")

    def test_low_required_minimum_with_higher_preferred_years_is_eligible(self):
        """[guard] Required 3, preferred 8 -> the requirement is 3."""
        self.assert_eligible(
            "3 years of HR experience required; 8 years preferred.")
        self.assert_eligible(
            "Requires 4 years of HR experience. 10+ years preferred.")

    def test_required_certification_with_preferred_years_in_one_sentence_is_eligible(self):
        """[guard] 'preferred' here modifies the years, so they are ignored."""
        self.assert_eligible(
            "SHRM-CP required, 8 years of HR experience preferred.")

    def test_experience_outside_hr_is_not_counted(self):
        """[guard] Only HR experience triggers the rule."""
        self.assert_eligible("10 years of management experience.")
        self.assert_eligible(
            "8 years of operations experience. Familiarity with HR policies.")


if __name__ == "__main__":
    unittest.main()
