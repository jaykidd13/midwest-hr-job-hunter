import sqlite3
import unittest

from job_lifecycle import reconcile_successful_board_scan


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE jobs (
            id INTEGER PRIMARY KEY, canonical_url TEXT, application_status TEXT,
            missing_scan_count INTEGER DEFAULT 0, is_active INTEGER DEFAULT 1,
            discovery_platform TEXT, discovery_token TEXT, last_seen_at TEXT
        )""")
        self.db.executemany("""INSERT INTO jobs
            (id, canonical_url, application_status, discovery_platform, discovery_token)
            VALUES (?, ?, ?, 'greenhouse', 'acme')""", [
            (1, "https://jobs.example/a", "Interested"),
            (2, "https://jobs.example/b", "Interested"),
            (3, "https://jobs.example/c", "Applied"),
        ])

    def tearDown(self):
        self.db.close()

    def scan(self, urls, stamp):
        return reconcile_successful_board_scan(
            self.db, "greenhouse", "acme", urls, stamp
        )

    def test_present_resets_missing_counter_and_refreshes_timestamp(self):
        self.db.execute("UPDATE jobs SET missing_scan_count=1 WHERE id=1")
        result = self.scan({"https://jobs.example/a"}, "2026-12-14T12:00:00Z")
        row = self.db.execute("SELECT * FROM jobs WHERE id=1").fetchone()
        self.assertEqual(row["missing_scan_count"], 0)
        self.assertEqual(row["last_seen_at"], "2026-12-14T12:00:00Z")
        self.assertEqual(result["present"], 1)

    def test_two_successful_absences_required_for_inactivation(self):
        self.scan({"https://jobs.example/a"}, "scan-1")
        row = self.db.execute("SELECT missing_scan_count, is_active FROM jobs WHERE id=2").fetchone()
        self.assertEqual(tuple(row), (1, 1))
        result = self.scan({"https://jobs.example/a"}, "scan-2")
        row = self.db.execute("SELECT missing_scan_count, is_active FROM jobs WHERE id=2").fetchone()
        self.assertEqual(tuple(row), (2, 0))
        self.assertEqual(result["newly_inactive"], 1)

    def test_application_pipeline_records_are_preserved(self):
        result = self.scan(set(), "scan-1")
        row = self.db.execute("SELECT missing_scan_count, is_active FROM jobs WHERE id=3").fetchone()
        self.assertEqual(tuple(row), (0, 1))
        self.assertEqual(result["tracked_preserved"], 1)

    def test_other_board_is_not_modified(self):
        self.db.execute("""INSERT INTO jobs
            (id, canonical_url, discovery_platform, discovery_token)
            VALUES (4, 'https://jobs.example/other', 'lever', 'other')""")
        self.scan(set(), "scan-1")
        row = self.db.execute("SELECT missing_scan_count FROM jobs WHERE id=4").fetchone()
        self.assertEqual(row["missing_scan_count"], 0)

    def test_scan_identity_is_required(self):
        with self.assertRaises(ValueError):
            reconcile_successful_board_scan(self.db, "", "acme", set(), "scan-1")


if __name__ == "__main__":
    unittest.main()
