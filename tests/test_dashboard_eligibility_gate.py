"""
Acceptance tests for the Actionable Now / Needs Verification / Saved dashboard gate.
FAILING-FIRST. See Baseline v1.0 §6.3-6.5 and issue #80.
"""

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


class DashboardEligibilityGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name
        self._seed_schema()

    def tearDown(self):
        try:
            os.unlink(self.db_path)
        except FileNotFoundError:
            pass

    def _seed_schema(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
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
            );
        """)
        conn.commit()
        conn.close()

    def _insert(self, **kwargs):
        defaults = dict(
            id=None, title="HR Generalist", employer="Acme Corp",
            salary_min=75000, salary_max=85000,
            salary_classification="confirmed", salary_source="posting",
            posting_date="2026-11-20", last_verified="2026-11-25",
            lifecycle_state="active",
        )
        defaults.update(kwargs)
        cols = ",".join(defaults.keys())
        ph = ",".join("?" * len(defaults))
        conn = sqlite3.connect(self.db_path)
        conn.execute(f"INSERT INTO jobs ({cols}) VALUES ({ph})", list(defaults.values()))
        conn.commit()
        conn.close()

    def _call_gate(self):
        from app import dashboard_gate
        return dashboard_gate(self.db_path)

    def test_actionable_now_excludes_rejected(self):
        self._insert(lifecycle_state="rejected")
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))

    def test_actionable_now_excludes_stale(self):
        self._insert(last_verified="2026-10-01", posting_date="2026-10-01")
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))

    def test_actionable_now_excludes_below_threshold_confirmed(self):
        self._insert(salary_classification="confirmed",
                     salary_min=60000, salary_max=65000)
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))

    def test_unknown_salary_goes_to_verification_not_actionable(self):
        self._insert(salary_classification="unknown",
                     salary_source=None, salary_min=None, salary_max=None)
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))
        self.assertEqual(1, len(r["verification"]))

    def test_inferred_salary_above_threshold_goes_to_verification(self):
        self._insert(salary_classification="confirmed",
                     salary_source="inferred",
                     salary_min=80000, salary_max=90000)
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))
        self.assertEqual(1, len(r["verification"]))

    def test_salary_overlap_is_not_confirmed(self):
        self._insert(salary_classification="overlap",
                     salary_min=65000, salary_max=95000)
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))

    def test_saved_jobs_are_preserved_not_deleted(self):
        self._insert(lifecycle_state="saved",
                     salary_min=80000, salary_max=90000)
        r = self._call_gate()
        self.assertEqual(1, len(r["saved"]))
        self.assertEqual(0, len(r["actionable"]))

    def test_counts_reconcile_to_filtered_length(self):
        self._insert(title="A", salary_min=80000, salary_max=90000)
        self._insert(title="B", salary_classification="unknown",
                     salary_min=None, salary_max=None)
        self._insert(title="C", lifecycle_state="rejected")
        r = self._call_gate()
        self.assertEqual(len(r["actionable"]), r["counts"]["actionable"])
        self.assertEqual(len(r["verification"]), r["counts"]["verification"])
        self.assertEqual(len(r["saved"]), r["counts"]["saved"])

    def test_high_score_does_not_override_failed_hard_requirement(self):
        self._insert(salary_min=50000, salary_max=55000,
                     salary_classification="confirmed", salary_source="posting")
        r = self._call_gate()
        self.assertEqual(0, len(r["actionable"]))


if __name__ == "__main__":
    unittest.main()
