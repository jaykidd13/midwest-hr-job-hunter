import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class RelocationEvidenceQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_override = patch.object(
            app, "DB", Path(self.temp_dir.name) / "jobs.db"
        )
        self.db_override.start()
        app.init_db()
        self.client = app.app.test_client()
        self.add_job(
            "Unknown Austin HR",
            relocation_status="unknown",
            relocation_scope="unknown",
            relocation_evidence_confidence="unknown",
        )
        self.add_job(
            "Employer Policy Austin HR",
            relocation_status="context_only",
            relocation_scope="employer_policy",
            relocation_evidence_url="https://employer.example/relocation",
            relocation_evidence_confidence="medium",
        )
        self.add_job(
            "Low Confidence Austin HR",
            relocation_status="confirmed",
            relocation_scope="job_specific",
            relocation_evidence_url="https://employer.example/jobs/low",
            relocation_evidence_confidence="low",
        )
        self.add_job(
            "Confirmed Austin HR",
            relocation_status="confirmed",
            relocation_scope="job_specific",
            relocation_evidence_url="https://employer.example/jobs/high",
            relocation_evidence_confidence="high",
        )
        self.add_job(
            "Denied Austin HR",
            relocation_status="denied",
            relocation_scope="job_specific",
            relocation_evidence_url="https://employer.example/jobs/no",
            relocation_evidence_confidence="high",
        )
        self.add_job(
            "Unknown Ann Arbor HR",
            location="Ann Arbor, MI",
            relocation_status="unknown",
            relocation_scope="unknown",
            relocation_evidence_confidence="unknown",
        )
        self.add_job(
            "Rejected Austin HR",
            decision="reject",
            relocation_status="unknown",
            relocation_scope="unknown",
            relocation_evidence_confidence="unknown",
        )

    def tearDown(self):
        self.db_override.stop()
        self.temp_dir.cleanup()

    def add_job(
        self, title, location="Austin, TX", decision="qualified", score=82,
        relocation_status="unknown", relocation_scope="unknown",
        relocation_evidence_url=None, relocation_evidence_confidence="unknown",
    ):
        with app.db() as connection:
            connection.execute(
                """INSERT INTO jobs
                   (title, company, location, salary, description, score,
                    decision, salary_status, reasons, gaps, relocation_status,
                    relocation_scope, relocation_evidence_url,
                    relocation_evidence_confidence)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    title, "Example Employer", location, "$80,000",
                    "Human resources generalist role.", score, decision,
                    "meets_minimum", "[]", "[]", relocation_status,
                    relocation_scope, relocation_evidence_url,
                    relocation_evidence_confidence,
                ),
            )

    def test_queue_only_shows_jobs_that_need_relocation_evidence(self):
        response = self.client.get("/relocation-evidence")
        self.assertEqual(
            response.status_code, 200,
            "REGRESSION:relocation-evidence-queue",
        )
        self.assertIn(b"Unknown Austin HR", response.data)
        self.assertIn(b"Employer Policy Austin HR", response.data)
        self.assertIn(b"Low Confidence Austin HR", response.data)
        self.assertNotIn(b"Confirmed Austin HR", response.data)
        self.assertNotIn(b"Denied Austin HR", response.data)
        self.assertNotIn(b"Unknown Ann Arbor HR", response.data)
        self.assertNotIn(b"Rejected Austin HR", response.data)

    def test_queue_search_filters_by_title_employer_or_location(self):
        response = self.client.get("/relocation-evidence?q=Employer%20Policy")
        self.assertEqual(
            response.status_code, 200,
            "REGRESSION:relocation-evidence-queue",
        )
        self.assertIn(b"Employer Policy Austin HR", response.data)
        self.assertNotIn(b"Unknown Austin HR", response.data)

    def test_queue_links_directly_to_job_evidence_form(self):
        response = self.client.get("/relocation-evidence")
        self.assertIn(
            b"/job/",
            response.data,
            "REGRESSION:relocation-evidence-queue",
        )
        self.assertIn(
            b"Review relocation evidence for this job",
            response.data,
            "REGRESSION:relocation-evidence-queue",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
