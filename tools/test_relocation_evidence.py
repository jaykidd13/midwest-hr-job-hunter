import tempfile
import unittest
from pathlib import Path

import app


class RelocationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db = app.DB
        app.DB = Path(self.temp_dir.name) / "isolated-test.db"
        app.init_db()
        self.client = app.app.test_client()
        with app.db() as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, description, score, decision,
                    salary_status, reasons, gaps, application_status,
                    application_notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Example Employer", "Austin, TX",
                    "Human resources generalist role", 75, "qualified",
                    "meets_minimum", "[]", "[]", "Interested",
                    "Preserve these application notes",
                ),
            )
            self.job_id = cursor.lastrowid

    def tearDown(self):
        app.DB = self.original_db
        self.temp_dir.cleanup()

    def priority(self, **overrides):
        job = {
            "location": "Austin, TX",
            "work_location": "",
            "relocation_status": "unknown",
            "relocation_scope": "unknown",
            "relocation_evidence_url": "",
            "visa_sponsorship_status": "unknown",
            "visa_sponsorship_scope": "unknown",
            "visa_evidence_url": "",
        }
        job.update(overrides)
        return app.location_priority(job)

    def test_unknown_relocation_is_verification_hold_not_denial(self):
        rank, label = self.priority()
        self.assertEqual(rank, 13)
        self.assertIn("Hold:", label)
        self.assertNotIn("Exclude:", label)

    def test_job_specific_confirmed_relocation_qualifies(self):
        rank, label = self.priority(
            relocation_status="confirmed",
            relocation_scope="job_specific",
            relocation_evidence_url="https://employer.example/jobs/123",
        )
        self.assertEqual(rank, 11)
        self.assertIn("job-specific", label)

    def test_job_specific_explicit_relocation_denial_is_distinguished(self):
        rank, label = self.priority(
            relocation_status="denied",
            relocation_scope="job_specific",
            relocation_evidence_url="https://employer.example/jobs/123",
        )
        self.assertEqual(rank, 13)
        self.assertIn("explicitly denied", label)

    def test_employer_policy_does_not_confirm_a_specific_job(self):
        rank, label = self.priority(
            relocation_status="confirmed",
            relocation_scope="employer_policy",
            relocation_evidence_url="https://employer.example/careers/relocation",
        )
        self.assertEqual(rank, 13)
        self.assertIn("Hold:", label)

    def test_missing_or_invalid_source_cannot_confirm_relocation(self):
        for source in ("", "http://employer.example/jobs/123", "not a URL"):
            with self.subTest(source=source):
                rank, label = self.priority(
                    relocation_status="confirmed",
                    relocation_scope="job_specific",
                    relocation_evidence_url=source,
                )
                self.assertEqual(rank, 13)
                self.assertIn("Hold:", label)

    def test_legacy_affirmative_fields_without_scope_and_source_are_unknown(self):
        rank, label = self.priority(
            relocation_status="yes",
            relocation_evidence="Relocation may be available",
        )
        self.assertEqual(rank, 13)
        self.assertIn("Hold:", label)

    def test_international_sponsorship_requires_job_specific_confirmation(self):
        rank, label = self.priority(
            location="Toronto, Canada",
            visa_sponsorship_status="confirmed",
            visa_sponsorship_scope="job_specific",
            visa_evidence_url="https://employer.example/jobs/456",
        )
        self.assertEqual(rank, 12)
        self.assertIn("job-specific", label)

    def test_international_employer_policy_does_not_confirm_posting(self):
        rank, label = self.priority(
            location="Toronto, Canada",
            visa_sponsorship_status="confirmed",
            visa_sponsorship_scope="employer_policy",
            visa_evidence_url="https://employer.example/careers",
        )
        self.assertEqual(rank, 13)
        self.assertIn("Hold:", label)

    def test_international_explicit_job_specific_denial_is_distinguished(self):
        rank, label = self.priority(
            location="Toronto, Canada",
            visa_sponsorship_status="denied",
            visa_sponsorship_scope="job_specific",
            visa_evidence_url="https://employer.example/jobs/456",
        )
        self.assertEqual(rank, 13)
        self.assertIn("explicitly denied", label)

    def test_save_requires_https_source_for_confirmed_evidence(self):
        response = self.client.post(
            f"/job/{self.job_id}/location-evidence",
            data={
                "evidence_type": "relocation",
                "status": "confirmed",
                "scope": "job_specific",
                "evidence_url": "http://employer.example/jobs/123",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_save_updates_only_selected_evidence_and_preserves_application(self):
        response = self.client.post(
            f"/job/{self.job_id}/location-evidence",
            data={
                "evidence_type": "relocation",
                "status": "confirmed",
                "scope": "job_specific",
                "evidence_url": "https://employer.example/jobs/123",
                "notes": "Posting explicitly offers relocation.",
                "checked_at": "2026-11-22",
            },
        )
        self.assertEqual(response.status_code, 302)
        with app.db() as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE id=?", (self.job_id,)
            ).fetchone()
        self.assertEqual(row["relocation_status"], "confirmed")
        self.assertEqual(row["relocation_scope"], "job_specific")
        self.assertEqual(
            row["relocation_evidence_url"],
            "https://employer.example/jobs/123",
        )
        self.assertEqual(row["relocation_checked_at"], "2026-11-22")
        self.assertEqual(row["application_status"], "Interested")
        self.assertEqual(
            row["application_notes"], "Preserve these application notes"
        )
        self.assertEqual(row["visa_sponsorship_status"], None)

    def test_unknown_status_can_be_saved_without_a_source(self):
        response = self.client.post(
            f"/job/{self.job_id}/location-evidence",
            data={
                "evidence_type": "relocation",
                "status": "unknown",
                "scope": "unknown",
            },
        )
        self.assertEqual(response.status_code, 302)
        with app.db() as connection:
            row = connection.execute(
                "SELECT relocation_status, relocation_scope, relocation_evidence_url "
                "FROM jobs WHERE id=?", (self.job_id,)
            ).fetchone()
        self.assertEqual(row["relocation_status"], "unknown")
        self.assertEqual(row["relocation_scope"], "unknown")
        self.assertIsNone(row["relocation_evidence_url"])

    def test_detail_page_displays_evidence_workflow(self):
        response = self.client.get(f"/job/{self.job_id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Relocation and work-authorization evidence", response.data)
        self.assertIn(b"Unknown / needs verification", response.data)

    def test_additive_migration_preserves_existing_job(self):
        app.init_db()
        with app.db() as connection:
            row = connection.execute(
                "SELECT title, application_notes FROM jobs WHERE id=?",
                (self.job_id,),
            ).fetchone()
            columns = {
                item["name"] for item in connection.execute(
                    "PRAGMA table_info(jobs)"
                ).fetchall()
            }
        self.assertEqual(row["title"], "HR Generalist")
        self.assertEqual(
            row["application_notes"], "Preserve these application notes"
        )
        self.assertTrue({
            "relocation_scope", "relocation_evidence_url",
            "relocation_notes", "relocation_checked_at",
            "visa_sponsorship_scope", "visa_evidence_url",
            "visa_notes", "visa_checked_at",
        }.issubset(columns))


if __name__ == "__main__":
    unittest.main(verbosity=2)
