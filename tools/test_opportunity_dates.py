import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import app

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)


class OpportunityDateTests(unittest.TestCase):
    def helper(self, name):
        self.assertTrue(
            hasattr(app, name),
            "OPPORTUNITY_DATE_ENGINE_MISSING",
        )
        return getattr(app, name)

    def test_refresh_date_controls_freshness(self):
        assess = self.helper("freshness_assessment")
        result = assess("2026-10-01", "2026-11-12", now=NOW)
        self.assertEqual(result["basis"], "refreshed")
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["label"], "Updated 2 days ago")

    def test_future_date_is_unknown_not_fresh(self):
        assess = self.helper("freshness_assessment")
        result = assess("2026-12-20", None, now=NOW)
        self.assertEqual(result["basis"], "unknown")
        self.assertEqual(result["confidence"], "unknown")

    def test_repost_does_not_reset_original_post_date(self):
        merge = self.helper("merge_posting_dates")
        result = merge("2026-10-01", "2026-11-12", now=NOW)
        self.assertEqual(result["posted_date"], "2026-10-01")
        self.assertTrue(result["repost_detected"])

    def test_earlier_source_date_corrects_original_date(self):
        merge = self.helper("merge_posting_dates")
        result = merge("2026-11-05", "2026-10-20", now=NOW)
        self.assertEqual(result["posted_date"], "2026-10-20")
        self.assertFalse(result["repost_detected"])

    def test_date_storage_columns_are_migrated(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("('refreshed_date', 'TEXT')", source, "OPPORTUNITY_DATE_STORAGE_MISSING")
        self.assertIn("('repost_detected', 'INTEGER NOT NULL DEFAULT 0')", source, "OPPORTUNITY_DATE_STORAGE_MISSING")

    def test_duplicate_updates_preserve_posted_and_refresh_dates_separately(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("merge_posting_dates(", source, "OPPORTUNITY_DATE_STORAGE_MISSING")
        self.assertIn("refreshed_date=?", source, "OPPORTUNITY_DATE_STORAGE_MISSING")


if __name__ == "__main__":
    unittest.main()
