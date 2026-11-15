import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MobileAppNavOuterSpacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (ROOT / "static/css/app.css").read_text(encoding="utf-8")

    def test_mobile_outer_nav_overrides_global_nav_spacing(self):
        media = re.search(r"@media\s*\(max-width:\s*560px\)\s*\{([\s\S]*?)\n\}", self.css)
        self.assertIsNotNone(media, "MOBILE_NAV_MEDIA_QUERY_MISSING")
        rule = re.search(r"\.app-nav\s*\{([^}]*)\}", media.group(1))
        self.assertIsNotNone(rule, "MOBILE_APP_NAV_OUTER_RULE_MISSING")
        declarations = rule.group(1)
        self.assertIn("display: block;", declarations, "MOBILE_APP_NAV_GLOBAL_FLEX_NOT_OVERRIDDEN")
        self.assertIn("padding: 0;", declarations, "MOBILE_APP_NAV_OUTER_PADDING_NOT_REMOVED")
        self.assertIn("margin: 0 0 12px;", declarations, "MOBILE_APP_NAV_BOTTOM_GAP_NOT_COMPACT")
        self.assertIn("color: #17243a;", declarations, "MOBILE_APP_NAV_INHERITED_WHITE_TEXT_NOT_OVERRIDDEN")


if __name__ == "__main__":
    unittest.main()
