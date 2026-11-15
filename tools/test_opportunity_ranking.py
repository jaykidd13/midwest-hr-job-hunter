import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import app

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)


class OpportunityScoringTests(unittest.TestCase):
    def helper(self, name, marker):
        self.assertTrue(hasattr(app, name), marker)
        return getattr(app, name)

    def test_required_gap_is_weighted_more_than_preferred_gap(self):
        score_match = self.helper("score_resume_match", "OPPORTUNITY_MATCH_SCORING_MISSING")
        result = score_match({
            "requirements": [
                {"requirement": "ER", "status": "supported",
                 "job_evidence": ["Employee relations experience is required."]},
                {"requirement": "HRIS", "status": "not_evidenced",
                 "job_evidence": ["Workday experience is preferred."]},
            ]
        })
        self.assertEqual(result["score"], 80)
        self.assertEqual(result["requirements"][0]["level"], "required")
        self.assertEqual(result["requirements"][1]["level"], "preferred")

    def test_no_recognized_requirements_produces_no_fake_score(self):
        score_match = self.helper("score_resume_match", "OPPORTUNITY_MATCH_SCORING_MISSING")
        self.assertIsNone(score_match({"requirements": []})["score"])

    def test_response_rate_requires_two_matured_applications(self):
        history_fn = self.helper("employer_response_history", "OPPORTUNITY_RESPONSE_HISTORY_MISSING")
        history = history_fn([
            {"company": "Example Co", "application_status": "Rejected",
             "application_date": "2026-10-01"},
            {"company": "example co", "application_status": "Applied",
             "application_date": "2026-10-01"},
            {"company": "Example Co", "application_status": "Applied",
             "application_date": "2026-11-01"},
        ], now=NOW)
        self.assertEqual(history["example co"]["rate"], 50)
        self.assertEqual(history["example co"]["sample_size"], 2)

    def test_single_application_is_insufficient_to_estimate_response_rate(self):
        history_fn = self.helper("employer_response_history", "OPPORTUNITY_RESPONSE_HISTORY_MISSING")
        history = history_fn([
            {"company": "Example Co", "application_status": "Rejected",
             "application_date": "2026-10-01"},
        ], now=NOW)
        self.assertIsNone(history["example co"]["rate"])
        self.assertEqual(history["example co"]["sample_size"], 1)

    def test_opportunity_score_weights_fit_and_freshness(self):
        score_fn = self.helper("calculate_opportunity_score", "OPPORTUNITY_COMPOSITE_SCORE_MISSING")
        self.assertEqual(score_fn(90, 80, 100, 50), 85)

    def test_missing_response_history_is_redistributed_not_assumed_zero(self):
        score_fn = self.helper("calculate_opportunity_score", "OPPORTUNITY_COMPOSITE_SCORE_MISSING")
        self.assertEqual(score_fn(90, 80, 100, None), 89)


class OpportunityRankingIntegrationTests(unittest.TestCase):
    def test_dashboard_computes_resume_fit_and_response_history(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("compare_resume_to_job", source, "OPPORTUNITY_RESUME_INTEGRATION_MISSING")
        self.assertIn("response_history_by_company", source, "OPPORTUNITY_RESPONSE_HISTORY_MISSING")
        self.assertIn("opportunity_score", source, "OPPORTUNITY_RANKING_MISSING")

    def test_default_ranking_uses_opportunity_score_before_location(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("sort_order == 'opportunity'", source, "OPPORTUNITY_RANKING_MISSING")
        self.assertIn("'compatibility', 'opportunity', 'location'", source, "OPPORTUNITY_RANKING_MISSING")

    def test_detail_route_passes_resume_evidence_to_template(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("resume_match=resume_match", source, "OPPORTUNITY_DETAIL_MATCH_MISSING")


if __name__ == "__main__":
    unittest.main()
