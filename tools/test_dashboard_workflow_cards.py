import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "static" / "css" / "dashboard.css"


class DashboardWorkflowCardsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = CSS_PATH.read_text(encoding="utf-8")

    def test_workflow_shortcuts_are_compact_pills(self):
        self.assertIn(
            ".dashboard-quick-nav a {\n  display: inline-flex;\n  align-items: center;\n  min-height: 40px;",
            self.css,
            "DASHBOARD_QUICK_LINKS_COMPACT_MISSING",
        )
        self.assertIn("border-radius: 999px;", self.css,
                      "DASHBOARD_QUICK_LINKS_COMPACT_MISSING")

    def test_workflow_shortcuts_have_four_link_layout_on_mobile(self):
        self.assertIn(
            ".dashboard-quick-nav {\n    display: grid;\n    grid-template-columns: repeat(2, minmax(0, 1fr));",
            self.css,
            "DASHBOARD_QUICK_LINKS_MOBILE_LAYOUT_MISSING",
        )

    def test_filter_groups_have_clear_hierarchy(self):
        self.assertIn(
            "#shortlist-panel > .filters b {\n  flex: 0 0 auto;",
            self.css,
            "DASHBOARD_FILTER_GROUP_HIERARCHY_MISSING",
        )

    def test_job_cards_have_a_distinct_visual_edge(self):
        self.assertIn(
            "#shortlist-panel .job {\n  padding: 18px 20px;\n  border-left: 3px solid var(--primary);",
            self.css,
            "DASHBOARD_JOB_CARD_HIERARCHY_MISSING",
        )

    def test_job_titles_are_visually_prominent(self):
        self.assertIn(
            "#shortlist-panel .job .top > div:first-child > b {\n  display: block;\n  margin-bottom: 4px;\n  font-size: 17px;",
            self.css,
            "DASHBOARD_JOB_TITLE_HIERARCHY_MISSING",
        )

    def test_application_status_control_has_touch_target(self):
        self.assertIn(
            "#shortlist-panel .job .inline-status-form select {\n  min-height: 40px;\n  max-width: 220px;",
            self.css,
            "DASHBOARD_JOB_STATUS_TOUCH_TARGET_MISSING",
        )

    def test_mobile_job_status_control_expands_to_full_width(self):
        self.assertIn(
            "#shortlist-panel .job .inline-status-form select {\n    max-width: none;\n    width: 100%;\n    min-height: 44px;",
            self.css,
            "DASHBOARD_JOB_STATUS_MOBILE_LAYOUT_MISSING",
        )


if __name__ == "__main__":
    unittest.main()
