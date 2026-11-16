import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app


class PostingAgeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)

    def test_relative_posting_dates_are_parsed(self):
        self.assertEqual(app.posting_age_minutes("just posted", self.now), 0)
        self.assertEqual(app.posting_age_minutes("2 hours ago", self.now), 120)
        self.assertEqual(app.posting_age_minutes("yesterday", self.now), 1440)
        self.assertEqual(app.posting_age_minutes("2+ weeks ago", self.now), 20160)

    def test_iso_dates_preserve_timezone_offsets(self):
        self.assertEqual(
            app.posting_age_minutes("2026-11-15T12:00:00Z", self.now),
            1440,
        )
        self.assertEqual(
            app.posting_age_minutes("2026-11-16T13:00:00+01:00", self.now),
            0,
        )

    def test_naive_calendar_dates_use_the_supplied_clock_timezone(self):
        self.assertEqual(
            app.posting_age_minutes("2026-11-16", self.now),
            720,
        )
        self.assertEqual(
            app.posting_age_minutes("11/15/2026", self.now),
            2160,
        )

    def test_future_posting_within_one_day_is_clamped_to_zero(self):
        self.assertEqual(
            app.posting_age_minutes("2026-11-17T12:00:00Z", self.now),
            0,
        )

    def test_posting_more_than_one_day_in_the_future_is_unverified(self):
        self.assertIsNone(
            app.posting_age_minutes("2026-11-17T12:01:00Z", self.now)
        )

    def test_missing_and_unparseable_dates_are_unverified(self):
        self.assertIsNone(app.posting_age_minutes("", self.now))
        self.assertIsNone(app.posting_age_minutes(None, self.now))
        self.assertIsNone(app.posting_age_minutes("not a posting date", self.now))


if __name__ == "__main__":
    unittest.main(verbosity=2)
