import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "static" / "css" / "dashboard.css"


class DashboardSearchLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = CSS_PATH.read_text(encoding="utf-8")

    def rule(self, selector, marker):
        pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
        match = re.search(pattern, self.css)
        self.assertIsNotNone(match, marker)
        return match.group(1)

    def test_search_area_is_a_nonsticky_featured_surface(self):
        rule = self.rule(".dashboard-search-area", "DASHBOARD_SEARCH_CARD_STYLE_MISSING")
        self.assertIn("position: relative;", rule, "DASHBOARD_SEARCH_CARD_STYLE_MISSING")
        self.assertNotIn("position:sticky", rule, "DASHBOARD_SEARCH_MUST_NOT_BE_STICKY")
        self.assertIn("border-radius:", rule, "DASHBOARD_SEARCH_CARD_STYLE_MISSING")

    def test_search_input_is_the_primary_control(self):
        rule = self.rule(
            '.dashboard-search-area .search-form input[type="search"]',
            "DASHBOARD_SEARCH_INPUT_HIERARCHY_MISSING",
        )
        self.assertIn("flex: 1 1 340px;", rule, "DASHBOARD_SEARCH_INPUT_HIERARCHY_MISSING")
        self.assertIn("min-height: 52px;", rule, "DASHBOARD_SEARCH_INPUT_HIERARCHY_MISSING")

    def test_search_button_has_a_clear_action_width(self):
        rule = self.rule(
            ".dashboard-search-area .search-form button",
            "DASHBOARD_SEARCH_ACTION_WIDTH_MISSING",
        )
        self.assertIn("min-width: 112px;", rule, "DASHBOARD_SEARCH_ACTION_WIDTH_MISSING")

    def test_mobile_search_form_switches_to_grid(self):
        mobile_css = self.css.split("@media(max-width:650px)")[-1]
        self.assertIn(
            ".dashboard-search-area .search-form {",
            mobile_css,
            "DASHBOARD_SEARCH_MOBILE_LAYOUT_MISSING",
        )

    def test_mobile_secondary_controls_use_two_columns(self):
        mobile_css = self.css.split("@media(max-width:650px)")[-1]
        self.assertIn(
            "grid-template-columns: repeat(2, minmax(0, 1fr));",
            mobile_css,
            "DASHBOARD_SEARCH_MOBILE_GRID_MISSING",
        )

    def test_mobile_query_and_button_span_both_columns(self):
        mobile_css = self.css.split("@media(max-width:650px)")[-1]
        self.assertIn(
            "grid-column: 1 / -1;",
            mobile_css,
            "DASHBOARD_SEARCH_MOBILE_QUERY_FULL_WIDTH_MISSING",
        )


if __name__ == "__main__":
    unittest.main()
