import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
import app as app_module


class ResumeUploadBehaviorTests(unittest.TestCase):
    def test_upload_preview_master_delete_and_invalid_type(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "isolated.db"
            storage = root / "private_resumes"

            old_testing = app_module.app.config.get("TESTING")
            app_module.app.config["TESTING"] = True

            try:
                with patch.object(app_module, "DB", database), \
                     patch.object(app_module, "RESUME_STORAGE", storage):

                    app_module.init_db()
                    client = app_module.app.test_client()

                    document = Document()
                    document.add_heading("Human Resources", level=1)
                    document.add_paragraph(
                        "Employee relations, recruiting, benefits administration."
                    )
                    buffer = io.BytesIO()
                    document.save(buffer)
                    payload = buffer.getvalue()

                    response = client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(payload), "HR Resume.docx")},
                        content_type="multipart/form-data",
                        follow_redirects=True,
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(b"Employee relations", response.data)

                    with sqlite3.connect(database) as connection:
                        row = connection.execute("""
                            SELECT id, stored_filename, extracted_text,
                                   parse_status, is_master, sha256
                            FROM resumes
                        """).fetchone()

                    self.assertIsNotNone(row)
                    resume_id, stored, extracted, status, master, digest = row
                    self.assertIn("Employee relations", extracted)
                    self.assertEqual(status, "parsed")
                    self.assertEqual(master, 1)
                    self.assertEqual(len(digest), 64)

                    private_file = storage / stored
                    self.assertTrue(private_file.is_file())
                    self.assertEqual(private_file.read_bytes(), payload)

                    invalid = client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(b"not a document"), "bad.exe")},
                        content_type="multipart/form-data",
                        follow_redirects=True,
                    )
                    self.assertEqual(invalid.status_code, 200)
                    self.assertIn(b"Unsupported file type", invalid.data)

                    second = Document()
                    second.add_paragraph("Second resume")
                    second_buffer = io.BytesIO()
                    second.save(second_buffer)

                    client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(second_buffer.getvalue()), "Second.docx")},
                        content_type="multipart/form-data",
                    )

                    with sqlite3.connect(database) as connection:
                        masters = connection.execute(
                            "SELECT COUNT(*) FROM resumes WHERE is_master=1"
                        ).fetchone()[0]
                        second_id = connection.execute(
                            "SELECT id FROM resumes WHERE original_filename='Second.docx'"
                        ).fetchone()[0]

                    self.assertEqual(masters, 1)

                    changed = client.post(
                        f"/resumes/{second_id}/master",
                        follow_redirects=True,
                    )
                    self.assertEqual(changed.status_code, 200)

                    with sqlite3.connect(database) as connection:
                        master_id = connection.execute(
                            "SELECT id FROM resumes WHERE is_master=1"
                        ).fetchone()[0]

                    self.assertEqual(master_id, second_id)

                    deleted = client.post(
                        f"/resumes/{resume_id}/delete",
                        follow_redirects=True,
                    )
                    self.assertEqual(deleted.status_code, 200)
                    self.assertFalse(private_file.exists())

                    with sqlite3.connect(database) as connection:
                        remaining = connection.execute(
                            "SELECT COUNT(*) FROM resumes"
                        ).fetchone()[0]

                    self.assertEqual(remaining, 1)
                    self.assertFalse((root / "jobs.db").exists())
            finally:
                app_module.app.config["TESTING"] = old_testing


if __name__ == "__main__":
    unittest.main(verbosity=2)
