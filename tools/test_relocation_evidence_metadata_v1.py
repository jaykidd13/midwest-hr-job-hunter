import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as application


class RelocationEvidenceMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "jobs.db"
        self.db_override = patch.object(application, "DB", self.db_path)
        self.db_override.start()
        with sqlite3.connect(self.db_path) as connection:
            connection.execute("""
                CREATE TABLE jobs (
                    id INTEGER PRIMARY KEY,
                    relocation_status TEXT,
                    relocation_scope TEXT,
                    relocation_evidence_url TEXT,
                    relocation_notes TEXT,
                    relocation_checked_at TEXT,
                    relocation_evidence_quote TEXT,
                    relocation_evidence_confidence TEXT,
                    relocation_evidence_published_at TEXT,
                    visa_sponsorship_status TEXT,
                    visa_sponsorship_scope TEXT,
                    visa_evidence_url TEXT,
                    visa_notes TEXT,
                    visa_checked_at TEXT,
                    visa_evidence_quote TEXT,
                    visa_evidence_confidence TEXT,
                    visa_evidence_published_at TEXT
                )
            """)
            connection.execute("INSERT INTO jobs (id) VALUES (1)")
        self.client = application.app.test_client()

    def tearDown(self):
        self.db_override.stop()
        self.temp_dir.cleanup()

    def submit(self, **overrides):
        data = {
            "evidence_type": "relocation",
            "status": "confirmed",
            "scope": "job_specific",
            "evidence_url": "https://employer.example/careers/hr-generalist",
            "evidence_quote": "Relocation assistance is available for this position.",
            "evidence_confidence": "high",
            "evidence_published_at": "2026-11-15",
            "notes": "Posting-specific relocation language.",
            "checked_at": "2026-11-22",
        }
        data.update(overrides)
        return self.client.post("/job/1/location-evidence", data=data)

    def row(self):
        with sqlite3.connect(self.db_path) as connection:
            connection.row_factory = sqlite3.Row
            return connection.execute("SELECT * FROM jobs WHERE id=1").fetchone()

    def test_posting_specific_confirmation_persists_structured_metadata(self):
        response = self.submit()
        self.assertEqual(response.status_code, 302)
        row = self.row()
        self.assertEqual(
            row["relocation_evidence_quote"],
            "Relocation assistance is available for this position.",
            "REGRESSION:relocation-evidence-metadata",
        )
        self.assertEqual(row["relocation_evidence_confidence"], "high")
        self.assertEqual(row["relocation_evidence_published_at"], "2026-11-15")
        self.assertTrue(application.support_confirmed(
            row["relocation_status"],
            row["relocation_evidence_url"],
            row["relocation_scope"],
        ))

    def test_employer_policy_cannot_be_saved_as_posting_confirmation(self):
        response = self.submit(scope="employer_policy")
        self.assertEqual(
            response.status_code, 400,
            "REGRESSION:relocation-evidence-metadata",
        )

    def test_employer_policy_context_is_recorded_without_confirming_the_job(self):
        response = self.submit(
            status="context_only",
            scope="employer_policy",
            evidence_confidence="medium",
            evidence_quote="Eligible employees may be considered for relocation support.",
        )
        self.assertEqual(
            response.status_code, 302,
            "REGRESSION:relocation-evidence-metadata",
        )
        row = self.row()
        self.assertEqual(row["relocation_status"], "context_only")
        self.assertEqual(row["relocation_scope"], "employer_policy")
        self.assertFalse(application.support_confirmed(
            row["relocation_status"],
            row["relocation_evidence_url"],
            row["relocation_scope"],
        ))

    def test_evidence_confidence_must_use_a_supported_level(self):
        response = self.submit(evidence_confidence="certain")
        self.assertEqual(
            response.status_code, 400,
            "REGRESSION:relocation-evidence-metadata",
        )

    def test_publication_date_must_be_a_real_iso_date(self):
        response = self.submit(evidence_published_at="2026-02-30")
        self.assertEqual(
            response.status_code, 400,
            "REGRESSION:relocation-evidence-metadata",
        )

    def test_init_db_adds_structured_evidence_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            isolated_db = Path(directory) / "migration.db"
            with patch.object(application, "DB", isolated_db):
                application.init_db()
                with sqlite3.connect(isolated_db) as connection:
                    columns = {
                        row[1] for row in connection.execute("PRAGMA table_info(jobs)")
                    }
        required = {
            "relocation_evidence_quote",
            "relocation_evidence_confidence",
            "relocation_evidence_published_at",
            "visa_evidence_quote",
            "visa_evidence_confidence",
            "visa_evidence_published_at",
        }
        self.assertTrue(
            required.issubset(columns),
            "REGRESSION:relocation-evidence-metadata",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
