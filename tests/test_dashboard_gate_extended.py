"""Additional boundary and data-integrity coverage for dashboard_gate."""

import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import app


class DashboardGateBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp.name) / "gate.db")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE jobs (
                    id INTEGER PRIMARY KEY,
                    title TEXT,
                    employer TEXT,
                    salary_min INTEGER,
                    salary_max INTEGER,
                    salary_classification TEXT,
                    salary_source TEXT,
                    posting_date TEXT,
                    last_verified TEXT,
                    lifecycle_state TEXT
                )
            """)

    def tearDown(self):
        self.temp.cleanup()

    def add_job(self, **overrides):
        row = {
            "title": "HR Generalist",
            "employer": "Example Employer",
            "salary_min": 75000,
            "salary_max": 85000,
            "salary_classification": "confirmed",
            "salary_source": "posting",
            "posting_date": date.today().isoformat(),
            "last_verified": date.today().isoformat(),
            "lifecycle_state": "active",
        }
        row.update(overrides)
        columns = ", ".join(row)
        placeholders = ", ".join("?" for _ in row)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                f"INSERT INTO jobs ({columns}) VALUES ({placeholders})",
                tuple(row.values()),
            )

    def test_freshness_boundary_is_45_days_inclusive(self):
        self.add_job(
            title="Day 45",
            posting_date=(date.today() - timedelta(days=45)).isoformat(),
            last_verified=(date.today() - timedelta(days=45)).isoformat(),
        )
        self.add_job(
            title="Day 46",
            posting_date=(date.today() - timedelta(days=46)).isoformat(),
            last_verified=(date.today() - timedelta(days=46)).isoformat(),
        )
        result = app.dashboard_gate(self.db_path)
        self.assertEqual(["Day 45"], [job["title"] for job in result["actionable"]])

    def test_missing_or_unreadable_dates_go_to_verification(self):
        self.add_job(title="Missing posting date", posting_date=None)
        self.add_job(title="Unreadable verification", last_verified="not-a-date")
        result = app.dashboard_gate(self.db_path)
        self.assertEqual(2, len(result["verification"]))
        self.assertEqual([], result["actionable"])

    def test_inactive_expired_and_reject_states_are_not_actionable(self):
        self.add_job(title="Inactive", lifecycle_state="inactive")
        self.add_job(title="Expired", lifecycle_state="expired")
        self.add_job(title="Reject alias", lifecycle_state="reject")
        result = app.dashboard_gate(self.db_path)
        self.assertEqual([], result["actionable"])

    def test_salary_overlap_is_verification_and_below_floor_is_excluded(self):
        self.add_job(
            title="Overlap", salary_min=65000, salary_max=95000,
            salary_classification="overlap",
        )
        self.add_job(
            title="Below floor", salary_min=60000, salary_max=65000,
        )
        result = app.dashboard_gate(self.db_path)
        self.assertEqual(["Overlap"], [job["title"] for job in result["verification"]])
        self.assertEqual([], result["actionable"])

    def test_saved_record_remains_saved_even_when_stale(self):
        self.add_job(
            title="Saved stale",
            lifecycle_state="saved",
            posting_date=(date.today() - timedelta(days=90)).isoformat(),
            last_verified=(date.today() - timedelta(days=90)).isoformat(),
        )
        result = app.dashboard_gate(self.db_path)
        self.assertEqual(["Saved stale"], [job["title"] for job in result["saved"]])
        self.assertEqual([], result["actionable"])

    def test_gate_is_read_only(self):
        self.add_job()
        with sqlite3.connect(self.db_path) as conn:
            before = conn.execute("SELECT * FROM jobs").fetchall()
        app.dashboard_gate(self.db_path)
        with sqlite3.connect(self.db_path) as conn:
            after = conn.execute("SELECT * FROM jobs").fetchall()
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
