import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MobileNavigationSingleRowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (ROOT / "static/css/app.css").read_text(encoding="utf-8")
        cls.media_queries = re.findall(
            r"@media\s*\(max-width:\s*560px\)\s*\{([\s\S]*?)\n\}",
            cls.css,
        )

    def test_final_mobile_override_keeps_navigation_on_one_scrollable_row(self):
        self.assertGreaterEqual(
            len(self.media_queries),
            2,
            "MOBILE_NAV_SINGLE_ROW_OVERRIDE_MISSING",
        )
        final_rules = self.media_queries[-1]
        links = re.search(r"\.app-nav-links\s*\{([^}]*)\}", final_rules)
        self.assertIsNotNone(links, "MOBILE_NAV_SINGLE_ROW_LINKS_RULE_MISSING")
        for declaration in (
            "flex-wrap: nowrap;",
            "overflow-x: auto;",
            "overscroll-behavior-x: contain;",
        ):
            self.assertIn(
                declaration,
                links.group(1),
                "MOBILE_NAV_SINGLE_ROW_SCROLL_MISSING",
            )

        anchors = re.search(r"\.app-nav-links a\s*\{([^}]*)\}", final_rules)
        self.assertIsNotNone(anchors, "MOBILE_NAV_SINGLE_ROW_ANCHOR_RULE_MISSING")
        self.assertIn("flex: 0 0 auto;", anchors.group(1))
        self.assertIn("min-height: 44px;", anchors.group(1))
        self.assertIn("white-space: nowrap;", anchors.group(1))


if __name__ == "__main__":
    unittest.main()
