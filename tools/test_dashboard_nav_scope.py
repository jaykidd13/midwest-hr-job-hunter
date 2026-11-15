import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardNavScopeTests(unittest.TestCase):
    def test_global_navigation_rules_are_scoped_to_app_navigation(self):
        css = (ROOT / "static/css/app.css").read_text(encoding="utf-8")
        dashboard_css = (ROOT / "static/css/dashboard.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"(?m)^nav\s*\{", "DASHBOARD_NAV_SCOPE_MISSING")
        self.assertNotRegex(css, r"(?m)^nav a\s*\{", "DASHBOARD_NAV_SCOPE_MISSING")
        self.assertNotRegex(css, r"(?m)^nav a:hover,\s*nav a:focus\s*\{", "DASHBOARD_NAV_SCOPE_MISSING")
        self.assertRegex(css, r"(?m)^\.app-nav\s*\{", "DASHBOARD_NAV_SCOPE_MISSING")
        self.assertRegex(css, r"(?m)^\.app-nav a\s*\{", "DASHBOARD_NAV_SCOPE_MISSING")
        self.assertIn(".dashboard-quick-nav {", dashboard_css, "DASHBOARD_NAV_SCOPE_MISSING")


if __name__ == "__main__":
    unittest.main()
