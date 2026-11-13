import re
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import app as app_module


class DashboardNewestSortTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base_patch = patch.object(app_module, "BASE", Path(self.temp.name))
        self.db_patch = patch.object(
            app_module, "DB", Path(self.temp.name) / "test_jobs.db"
        )
        self.boards_patch = patch.object(
            app_module, "load_boards", return_value=[]
        )
        self.base_patch.start()
        self.db_patch.start()
        self.boards_patch.start()
        app_module.app.config.update(TESTING=True)
        app_module.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.boards_patch.stop()
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def test_newest_sort_prioritizes_posting_date_across_eligibility(self):
        now = datetime.now()
        newest_date = (now - timedelta(days=1)).isoformat(timespec="seconds")
        older_date = (now - timedelta(days=5)).isoformat(timespec="seconds")

        with app_module.db() as conn:
            conn.executemany(
                """INSERT INTO jobs
                   (title, company, location, score, decision,
                    salary_status, posted_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        "Newest Verification Role", "Recent Employer",
                        "Ann Arbor, MI", 70, "strong_match",
                        "verify", newest_date
                    ),
                    (
                        "Older Qualified Role", "Older Employer",
                        "Ann Arbor, MI", 90, "strong_match",
                        "ok", older_date
                    ),
                    (
                        "Undated Qualified Role", "Undated Employer",
                        "Ann Arbor, MI", 100, "strong_match",
                        "ok", None
                    ),
                ],
            )

        response = self.client.get(
            "/?sort=newest&lifecycle=active&page_size=10"
        )
        self.assertEqual(response.status_code, 200)

        titles = re.findall(
            r'<h3 class="job-card-title"><a href="/job/\d+">([^<]+)</a></h3>',
            response.get_data(as_text=True)
        )
        self.assertEqual(
            titles,
            [
                "Newest Verification Role",
                "Older Qualified Role",
                "Undated Qualified Role",
            ],
            "DASHBOARD_NEWEST_SORT_ORDER_INCORRECT",
        )


if __name__ == "__main__":
    unittest.main()
