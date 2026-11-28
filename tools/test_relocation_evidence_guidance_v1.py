import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class RelocationEvidenceGuidanceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "jobs.db"
        self.db_override = patch.object(app, "DB", self.db_path)
        self.db_override.start()
        app.init_db()
        with app.db() as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, salary, employment_type, source,
                    url, description, score, decision, salary_status, reasons, gaps)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Example Employer", "Austin, TX", "",
                    "Full-time", "Test", "https://employer.example/jobs/1",
                    "Human resources generalist role.", 75, "qualified",
                    "verify", "[]", "[]",
                ),
            )
            self.job_id = cursor.lastrowid
        self.client = app.app.test_client()

    def tearDown(self):
        self.db_override.stop()
        self.temp_dir.cleanup()

    def test_detail_page_explains_confidence_gate(self):
        response = self.client.get(f"/job/{self.job_id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"medium or high confidence",
            response.data,
            "REGRESSION:relocation-evidence-guidance",
        )
        self.assertIn(
            b"Low or unknown confidence remains on hold.",
            response.data,
            "REGRESSION:relocation-evidence-guidance",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
