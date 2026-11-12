import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class ResumeStorageSchemaTests(unittest.TestCase):
    def test_resume_schema_is_additive_and_initialization_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "isolated.db"

            with patch.object(app_module, "DB", path):
                app_module.init_db()

                with app_module.db() as conn:
                    tables = {
                        row["name"]
                        for row in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        )
                    }
                    self.assertIn("jobs", tables)
                    self.assertIn("resumes", tables)

                    resume_columns = {
                        row["name"]
                        for row in conn.execute("PRAGMA table_info(resumes)")
                    }
                    self.assertTrue({
                        "id", "original_filename", "stored_filename",
                        "display_name", "content_type", "file_size_bytes",
                        "sha256", "extracted_text", "parse_status",
                        "is_master", "created_at", "updated_at"
                    }.issubset(resume_columns))

                    conn.execute("""
                        INSERT INTO jobs
                            (title, company, location, url,
                             application_status, application_date,
                             follow_up_date, application_notes)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        "HR Generalist", "Test Employer", "Lansing, MI",
                        "https://example.invalid/job/1", "Applied",
                        "2026-11-01", "2026-11-15", "Existing application note"
                    ))
                    conn.execute("""
                        INSERT INTO resumes
                            (original_filename, stored_filename, is_master)
                        VALUES (?, ?, 1)
                    """, ("Master Resume.pdf", "test-master.pdf"))

                # Repeated initialization must preserve both records.
                app_module.init_db()

                with app_module.db() as conn:
                    job = conn.execute("""
                        SELECT title, company, application_status,
                               application_date, follow_up_date,
                               application_notes
                        FROM jobs WHERE company=?
                    """, ("Test Employer",)).fetchone()

                    self.assertIsNotNone(job)
                    self.assertEqual(job["title"], "HR Generalist")
                    self.assertEqual(job["application_status"], "Applied")
                    self.assertEqual(job["application_date"], "2026-11-01")
                    self.assertEqual(job["follow_up_date"], "2026-11-15")
                    self.assertEqual(job["application_notes"], "Existing application note")

                    resume_count = conn.execute(
                        "SELECT COUNT(*) FROM resumes"
                    ).fetchone()[0]
                    self.assertEqual(resume_count, 1)

                    # The partial unique index must reject a second master.
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute("""
                            INSERT INTO resumes
                                (original_filename, stored_filename, is_master)
                            VALUES (?, ?, 1)
                        """, ("Second Resume.pdf", "second.pdf"))

    def test_resume_schema_does_not_use_production_database(self):
        self.assertNotEqual(
            app_module.RESUME_STORAGE,
            app_module.DB
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
