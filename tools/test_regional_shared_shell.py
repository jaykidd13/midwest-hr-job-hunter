import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / "templates" / "regional_employers.html").read_text(encoding="utf-8")


class RegionalEmployerSharedShellTests(unittest.TestCase):
    def test_batch_tools_use_shared_panel(self):
        self.assertIn(
            '<section id="regional-batch-verify" class="panel">',
            TEMPLATE,
            "REGIONAL_BATCH_TOOLS_SHARED_PANEL_MISSING",
        )

    def test_batch_tools_are_inside_main(self):
        self.assertLess(
            TEMPLATE.index("<main>"),
            TEMPLATE.index('id="regional-batch-verify"'),
            "REGIONAL_BATCH_TOOLS_OUTSIDE_MAIN_MISSING",
        )


if __name__ == "__main__":
    unittest.main()
