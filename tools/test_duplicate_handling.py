import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class DuplicateHandlingTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "jobs.db"
        self.db_patch = patch.object(app_module, "DB", self.db_path)
        self.db_patch.start()
        app_module.init_db()

    def tearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    def make_job(self, url):
        return {
            "title": "HR Manager",
            "company": "Duplicate Test Company",
            "location": "Lansing, Michigan",
            "salary": "$90,000",
            "employment_type": "Full-time",
            "source": "Duplicate Test",
            "url": url,
            "description": (
                "Human resources manager responsible for employee "
                "relations, recruiting, benefits, compliance and "
                "HR operations."
            ),
        }

    def count_jobs(self):
        with app_module.db() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM jobs"
            ).fetchone()[0]

    def test_url_tracking_parameters_do_not_create_duplicates(self):
        first = app_module.save_job(self.make_job(
            "https://jobs.example.com/job/123"
        ))
        second = app_module.save_job(self.make_job(
            "https://jobs.example.com/job/123?gh_src=abc&utm_source=linkedin"
        ))

        self.assertEqual(first, "saved")
        self.assertEqual(second, "duplicate")
        self.assertEqual(self.count_jobs(), 1)

    def test_distinct_requisition_ids_remain_separate_jobs(self):
        first = app_module.save_job(self.make_job(
            "https://jobs.example.com/job?gh_jid=100"
        ))
        second = app_module.save_job(self.make_job(
            "https://jobs.example.com/job?gh_jid=200"
        ))

        self.assertEqual(first, "saved")
        self.assertEqual(second, "saved")
        self.assertEqual(self.count_jobs(), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
