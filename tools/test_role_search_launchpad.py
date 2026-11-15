import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RoleSearchLaunchpadTests(unittest.TestCase):
    def test_launchpad_has_priority_region_and_recency_controls(self):
        template = (ROOT / "templates" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'id="launchpad-region"',
            template,
            "ROLE_LAUNCHPAD_REGION_SELECTOR_MISSING",
        )
        self.assertIn('id="launchpad-recency"', template)
        self.assertIn('data-base-query="{{r[2]|e}}"', template)
        self.assertIn('"metro_lansing"', template)
        self.assertIn('"north_central_indiana"', template)
        self.assertIn('"us_remote"', template)
        self.assertIn('qdr:w', template)
        self.assertIn('qdr:m', template)
        self.assertIn("hrjhLaunchpadRegion", template)

    def test_dashboard_timestamps_use_eastern_local_and_relative_formatting(self):
        template = (ROOT / "templates" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'time.local-timestamp',
            template,
            "DASHBOARD_TIMESTAMP_FORMATTING_MISSING",
        )
        self.assertIn('datetime="{{j.added_at}}"', template)
        self.assertIn('datetime="{{board.last_checked}}"', template)
        self.assertIn('timeZone: "America/Detroit"', template)
        self.assertIn("Intl.RelativeTimeFormat", template)


if __name__ == "__main__":
    unittest.main()
