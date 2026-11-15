import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OpportunityContentTests(unittest.TestCase):
    def test_dashboard_offers_best_opportunity_and_highest_resume_fit_sorts(self):
        source = (ROOT / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn('value="opportunity"', source, "OPPORTUNITY_SORT_CONTROL_MISSING")
        self.assertIn('value="compatibility"', source, "OPPORTUNITY_SORT_CONTROL_MISSING")

    def test_dashboard_displays_resume_fit(self):
        source = (ROOT / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn("Resume fit:", source, "OPPORTUNITY_RESUME_FIT_MISSING")

    def test_dashboard_displays_opportunity_score(self):
        source = (ROOT / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn("Opportunity {{", source, "OPPORTUNITY_SCORE_DISPLAY_MISSING")

    def test_dashboard_displays_tracked_application_response_history(self):
        source = (ROOT / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn("Tracked application response history:", source, "OPPORTUNITY_RESPONSE_HISTORY_MISSING")

    def test_dashboard_separates_posted_and_refreshed_dates(self):
        source = (ROOT / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn("Original date posted:", source, "OPPORTUNITY_REFRESH_DATE_MISSING")
        self.assertIn("Employer-reported refresh/update:", source, "OPPORTUNITY_REFRESH_DATE_MISSING")
        self.assertIn("Possible repost/date change detected", source, "OPPORTUNITY_REFRESH_DATE_MISSING")

    def test_detail_page_explains_requirement_level_and_resume_evidence(self):
        source = (ROOT / "templates/detail.html").read_text(encoding="utf-8")
        self.assertIn("resume_match.requirements", source, "OPPORTUNITY_DETAIL_MATCH_MISSING")
        self.assertIn("Job evidence:", source, "OPPORTUNITY_DETAIL_MATCH_MISSING")
        self.assertIn("Resume evidence:", source, "OPPORTUNITY_DETAIL_MATCH_MISSING")

    def test_direct_employer_sources_capture_available_update_dates(self):
        source = (ROOT / "discovery.py").read_text(encoding="utf-8")
        self.assertIn('"refreshed_date": normalize_date(item.get("updated_at"))', source, "OPPORTUNITY_REFRESH_DATE_MISSING")
        self.assertIn('item.get("updatedAt")', source, "OPPORTUNITY_REFRESH_DATE_MISSING")
        self.assertIn('item.get("updatedOn") or item.get("updatedDate")', source, "OPPORTUNITY_REFRESH_DATE_MISSING")


if __name__ == "__main__":
    unittest.main()
