import re
import unittest
from pathlib import Path


class MobileNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        css = (
            Path(__file__).resolve().parents[1]
            / "static"
            / "css"
            / "app.css"
        ).read_text(encoding="utf-8")
        match = re.search(
            r"@media\s*\(max-width:\s*560px\)\s*\{([\s\S]*?)\n\}",
            css,
        )
        if not match:
            raise AssertionError("MOBILE_NAV_MEDIA_QUERY_MISSING")
        cls.mobile_css = match.group(1)

    def test_brand_and_links_stack_on_mobile(self):
        self.assertIn(
            "flex-direction: column;",
            self.mobile_css,
            "MOBILE_NAV_STACK_MISSING",
        )

    def test_navigation_links_wrap(self):
        self.assertIn(
            "flex-wrap: wrap;",
            self.mobile_css,
            "MOBILE_NAV_LINKS_WRAP_MISSING",
        )

    def test_navigation_links_use_two_columns(self):
        self.assertIn(
            "flex: 1 1 calc(50% - 4px);",
            self.mobile_css,
            "MOBILE_NAV_TWO_COLUMN_LINKS_MISSING",
        )

    def test_navigation_links_have_touch_targets(self):
        self.assertIn(
            "min-height: 44px;",
            self.mobile_css,
            "MOBILE_NAV_TOUCH_TARGET_MISSING",
        )


if __name__ == "__main__":
    unittest.main()
