import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
import app as app_module


class ResumeAuditRouteTests(unittest.TestCase):
    def test_saved_resume_audit_renders_without_changing_saved_document(self):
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
                    document.add_paragraph("JANE SAMPLE | HUMAN RESOURCES")
                    document.add_paragraph("JANE SAMPLE, SHRM-CP")
                    document.add_heading("PROFESSIONAL SUMMARY", level=1)
                    document.add_paragraph("Human Resources professional.")
                    document.add_heading("PROFESSIONAL EXPERIENCE", level=1)
                    document.add_paragraph(
                        "• Processed 300 employee record changes."
                    )
                    document.add_heading("EDUCATION", level=1)
                    document.add_paragraph("B.A. Business")
                    document.add_heading("TECHNICAL SKILLS", level=1)
                    document.add_paragraph("HRIS, recruiting, and benefits.")

                    buffer = io.BytesIO()
                    document.save(buffer)
                    payload = buffer.getvalue()

                    upload = client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(payload), "Audit Test.docx")},
                        content_type="multipart/form-data",
                    )
                    self.assertEqual(upload.status_code, 302)

                    with sqlite3.connect(database) as connection:
                        row = connection.execute(
                            "SELECT id, stored_filename, sha256 FROM resumes"
                        ).fetchone()

                    resume_id, stored_name, original_hash = row
                    original_file = storage / stored_name
                    self.assertTrue(original_file.is_file())

                    response = client.get(f"/resumes?id={resume_id}")
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(b"Resume audit", response.data)
                    self.assertIn(
                        b"Verify employee-record volume metric",
                        response.data,
                    )
                    self.assertIn(
                        b"Possible repeated name or header",
                        response.data,
                    )
                    self.assertIn(b"Employee relations", response.data)

                    with sqlite3.connect(database) as connection:
                        after = connection.execute(
                            "SELECT sha256, extracted_text FROM resumes WHERE id=?",
                            (resume_id,),
                        ).fetchone()

                    self.assertEqual(after[0], original_hash)
                    self.assertIn("300 employee record changes", after[1])
                    self.assertTrue(original_file.is_file())
                    self.assertEqual(original_file.read_bytes(), payload)
            finally:
                app_module.app.config["TESTING"] = old_testing


if __name__ == "__main__":
    unittest.main(verbosity=2)
