import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
import discovery


class PostingTimeIntelligenceTests(unittest.TestCase):
    def test_iso_timestamp_preserves_time_and_offset(self):
        value = "2026-12-14T08:15:30-05:00"
        self.assertEqual(
            discovery.normalize_timestamp(value),
            value,
        )

    def test_epoch_milliseconds_are_normalized_to_utc(self):
        self.assertEqual(
            discovery.normalize_timestamp(1797253200000, milliseconds=True),
            "2026-12-14T13:00:00+00:00",
        )

    def test_date_only_and_relative_labels_are_not_claimed_as_precise(self):
        self.assertEqual(discovery.normalize_timestamp("2026-12-14"), "")
        self.assertEqual(discovery.normalize_timestamp("2 days ago"), "")

    def test_invalid_or_timezone_naive_timestamp_is_unverified(self):
        self.assertEqual(discovery.normalize_timestamp("not-a-date"), "")
        self.assertEqual(discovery.normalize_timestamp("2026-12-14T08:15:30"), "")

    def test_exact_publication_timestamp_drives_hour_level_age(self):
        now = datetime(2026, 12, 14, 14, 0, tzinfo=timezone.utc)
        self.assertEqual(
            app.posting_age_minutes("2026-12-14T08:00:00-05:00", now),
            60,
        )

    def test_fast_track_requires_fresh_strong_actionable_job_and_https_link(self):
        job = {
            "posting_age_minutes": 60,
            "posted_at": "2026-12-14T13:00:00+00:00",
            "is_active": 1,
            "queue": "actionable",
            "decision": "strong_match",
            "url": "https://careers.example.com/jobs/hr-generalist",
        }
        with patch.object(app, "posting_age_minutes", return_value=60):
            self.assertTrue(app.is_fast_track_job(job))
            self.assertFalse(app.is_fast_track_job({
                **job, "posted_at": "", "posted_date": "2026-12-14"
            }))

            for changes in (
                {"is_active": 0},
                {"queue": "review"},
                {"decision": "review"},
                {"url": "http://careers.example.com/jobs/hr-generalist"},
                {"url": "javascript:alert(1)"},
                {"url": "https://"},
                {"url": "https://user:pass@careers.example.com/jobs/1"},
            ):
                with self.subTest(changes=changes):
                    self.assertFalse(app.is_fast_track_job({**job, **changes}))

        with patch.object(app, "posting_age_minutes", return_value=1441):
            self.assertFalse(app.is_fast_track_job(job))
        with patch.object(app, "posting_age_minutes", return_value=None):
            self.assertFalse(app.is_fast_track_job(job))

    def test_fast_track_includes_exact_24_hour_boundary(self):
        job = {
            "posted_at": "2026-12-13T13:00:00+00:00",
            "is_active": 1,
            "queue": "actionable",
            "decision": "qualified",
            "url": "https://careers.example.com/jobs/hr-generalist",
        }
        with patch.object(app, "posting_age_minutes", return_value=1440):
            self.assertTrue(app.is_fast_track_job(job))

    def test_partial_rescans_fill_blank_timestamps_without_erasing_known_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "jobs.db"
            with patch.object(app, "DB", db_path):
                app.init_db()
                base_job = {
                    "title": "HR Specialist",
                    "company": "Timestamp Update Employer",
                    "location": "Lansing, MI",
                    "salary": "$82,000",
                    "description": "Human resources specialist role.",
                    "url": "https://careers.example.com/jobs/hr-specialist",
                    "source": "Test fixture",
                    "source_type": "Direct employer API",
                    "posted_date": "2026-12-14",
                }
                self.assertEqual(app.save_job(base_job), "saved")
                exact_posted = "2026-12-14T08:00:00-05:00"
                first_seen = "2026-12-14T14:00:00+00:00"
                app.save_job({
                    **base_job,
                    "posted_at": exact_posted,
                    "_discovered_at": first_seen,
                })
                app.save_job(base_job)
                with app.db() as connection:
                    row = connection.execute(
                        "SELECT posted_at, discovered_at FROM jobs WHERE company=?",
                        ("Timestamp Update Employer",),
                    ).fetchone()
                self.assertEqual(row["posted_at"], exact_posted)
                self.assertEqual(row["discovered_at"], first_seen)


    def test_job_schema_adds_timestamp_columns_and_save_persists_them(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "jobs.db"
            with patch.object(app, "DB", db_path):
                app.init_db()
                outcome = app.save_job({
                    "title": "HR Generalist",
                    "company": "Timestamp Test Employer",
                    "location": "Lansing, MI",
                    "salary": "$80,000",
                    "description": "Human resources generalist role.",
                    "url": "https://careers.example.com/jobs/hr-generalist",
                    "source": "Test fixture",
                    "source_type": "Direct employer API",
                    "posted_date": "2026-12-14",
                    "posted_at": "2026-12-14T08:00:00-05:00",
                    "_discovered_at": "2026-12-14T14:00:00+00:00",
                })
                self.assertEqual(outcome, "saved")
                with app.db() as connection:
                    row = connection.execute(
                        "SELECT posted_date, posted_at, discovered_at FROM jobs "
                        "WHERE company=?",
                        ("Timestamp Test Employer",),
                    ).fetchone()
                self.assertEqual(row["posted_date"], "2026-12-14")
                self.assertEqual(row["posted_at"], "2026-12-14T08:00:00-05:00")
                self.assertEqual(row["discovered_at"], "2026-12-14T14:00:00+00:00")


if __name__ == "__main__":
    unittest.main(verbosity=2)
