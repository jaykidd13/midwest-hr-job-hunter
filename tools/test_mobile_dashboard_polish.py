import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MobileDashboardPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_css = (ROOT / "static/css/app.css").read_text(encoding="utf-8")
        cls.dashboard_css = (ROOT / "static/css/dashboard.css").read_text(encoding="utf-8")

    def test_mobile_app_navigation_uses_compact_inner_spacing(self):
        rules = list(re.finditer(r"\.app-nav-inner\s*\{([^}]*)\}", self.app_css))
        self.assertGreaterEqual(len(rules), 2, "APP_NAV_MOBILE_RULE_MISSING")
        mobile_rule = rules[-1].group(1)
        self.assertIn("padding: 5px 0;", mobile_rule, "APP_NAV_MOBILE_PADDING_NOT_COMPACT")
        self.assertIn("gap: 4px;", mobile_rule, "APP_NAV_MOBILE_GAP_NOT_COMPACT")

    def test_dashboard_shortcuts_meet_mobile_touch_target(self):
        rules = list(re.finditer(r"\.dashboard-quick-nav a\s*\{([^}]*)\}", self.dashboard_css))
        self.assertGreaterEqual(len(rules), 2, "DASHBOARD_QUICK_NAV_MOBILE_RULE_MISSING")
        self.assertIn("min-height: 44px;", rules[-1].group(1), "DASHBOARD_QUICK_NAV_TOUCH_TARGET_TOO_SMALL")

    def test_mobile_status_selector_rule_follows_desktop_width_rule(self):
        mobile_start = self.dashboard_css.rfind("@media(max-width:650px)")
        desktop_rule = self.dashboard_css.find("#shortlist-panel .job .inline-status-form select {")
        self.assertGreaterEqual(mobile_start, 0, "SHORTLIST_MOBILE_MEDIA_QUERY_MISSING")
        self.assertGreaterEqual(desktop_rule, 0, "SHORTLIST_DESKTOP_SELECTOR_MISSING")
        self.assertLess(desktop_rule, mobile_start, "MOBILE_STATUS_RULE_ORDER_INVALID")
        mobile = self.dashboard_css[mobile_start:]
        self.assertIn("#shortlist-panel .job .inline-status-form select", mobile, "SHORTLIST_MOBILE_SELECTOR_RULE_MISSING")
        self.assertIn("width: 100%;", mobile, "SHORTLIST_SELECTOR_NOT_FULL_WIDTH")
        self.assertIn("max-width: none;", mobile, "SHORTLIST_SELECTOR_MAX_WIDTH_NOT_CLEARED")
        self.assertIn("min-height: 44px;", mobile, "SHORTLIST_SELECTOR_TOUCH_TARGET_TOO_SMALL")


if __name__ == "__main__":
    unittest.main()
