import unittest

from job_deduplication import (
    descriptions_match,
    is_reposted_job,
    normalize_company_name,
    normalize_job_location,
    normalize_job_title,
)


BASE_DESCRIPTION = (
    "The Human Resources Generalist supports employee relations, workplace "
    "investigations, recruiting, onboarding, benefits administration, "
    "performance management, policy interpretation, training, compliance, "
    "employee records, and manager coaching across the manufacturing facility."
)


class JobDeduplicationTests(unittest.TestCase):
    def setUp(self):
        self.existing = {
            "id": 41,
            "company": "Example Manufacturing, Inc.",
            "title": "Human Resources Generalist",
            "location": "Lansing, MI",
            "description": BASE_DESCRIPTION,
        }
        self.incoming = {
            "company": "EXAMPLE MANUFACTURING",
            "title": "HR Generalist",
            "location": "Lansing, Michigan",
            "description": BASE_DESCRIPTION,
            "url": "https://jobs.example.test/posting/REQ-NEW-2048",
        }

    def test_company_title_and_location_variants_normalize(self):
        self.assertEqual(
            normalize_company_name("Example Manufacturing, Inc."),
            normalize_company_name("EXAMPLE MANUFACTURING"),
        )
        self.assertEqual(
            normalize_job_title("Human Resources Generalist"),
            normalize_job_title("HR Generalist"),
        )
        self.assertEqual(
            normalize_job_location("Lansing, MI"),
            normalize_job_location("Lansing, Michigan"),
        )

    def test_new_requisition_url_with_same_listing_is_detected(self):
        self.assertTrue(is_reposted_job(self.incoming, [self.existing]))

    def test_different_employer_is_not_a_duplicate(self):
        incoming = dict(self.incoming, company="Different Manufacturing")
        self.assertFalse(is_reposted_job(incoming, [self.existing]))

    def test_different_location_is_not_a_duplicate(self):
        incoming = dict(self.incoming, location="Grand Rapids, Michigan")
        self.assertFalse(is_reposted_job(incoming, [self.existing]))

    def test_different_title_is_not_a_duplicate(self):
        incoming = dict(self.incoming, title="Senior HR Manager")
        self.assertFalse(is_reposted_job(incoming, [self.existing]))

    def test_materially_different_description_is_not_a_duplicate(self):
        incoming = dict(
            self.incoming,
            description=(
                "Lead compensation strategy, executive benefits, payroll "
                "controls, financial reporting, and annual incentive design "
                "for a national corporate headquarters."
            ),
        )
        self.assertFalse(is_reposted_job(incoming, [self.existing]))

    def test_short_generic_descriptions_never_trigger_a_match(self):
        self.assertFalse(descriptions_match("HR role, apply today", "HR role, apply today"))

    def test_save_job_repost_does_not_change_application_tracking(self):
        import app as app_module
        import sqlite3
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(app_module, "BASE", root), patch.object(
                app_module, "DB", root / "jobs.db"
            ):
                app_module.init_db()
                with app_module.db() as connection:
                    connection.execute(
                        """INSERT INTO jobs
                           (title, company, location, salary, description,
                            url, canonical_url, application_status,
                            application_notes, follow_up_date)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            self.existing["title"], self.existing["company"],
                            self.existing["location"], "$80,000",
                            self.existing["description"],
                            "https://jobs.example.test/posting/REQ-OLD",
                            "https://jobs.example.test/posting/REQ-OLD",
                            "Interviewing", "Recruiter called; prepare examples.",
                            "2026-11-20",
                        ),
                    )

                incoming = dict(self.incoming)
                incoming.update({
                    "salary": "$80,000",
                    "employment_type": "Full-time",
                    "source": "CSV import",
                    "url": "https://jobs.example.test/posting/REQ-NEW",
                })
                self.assertEqual(app_module.save_job(incoming), "duplicate")

                with sqlite3.connect(app_module.DB) as connection:
                    row = connection.execute(
                        """SELECT application_status, application_notes,
                                  follow_up_date
                           FROM jobs"""
                    ).fetchone()
                self.assertEqual(
                    row,
                    (
                        "Interviewing",
                        "Recruiter called; prepare examples.",
                        "2026-11-20",
                    ),
                )

    def test_missing_identity_fields_never_trigger_a_match(self):
        incoming = dict(self.incoming, location="")
        self.assertFalse(is_reposted_job(incoming, [self.existing]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
