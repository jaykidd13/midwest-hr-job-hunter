import html
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class DashboardWorkflowFilterTests(unittest.TestCase):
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

        with app_module.db() as conn:
            conn.executemany(
                """INSERT INTO jobs
                   (title, company, location, salary, employment_type,
                    source, url, description, score, decision, salary_status,
                    reasons, gaps, application_status, application_date,
                    follow_up_date, is_saved, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        "HR Generalist", "Acme Manufacturing", "Ann Arbor, MI",
                        "$75,000-$85,000", "Full-time", "Employer site",
                        "https://example.com/acme-hr", "Employee relations",
                        88, "strong_match", "ok", "[]", "[]", "Applied",
                        "2026-11-01", "2026-11-20", 1, 1
                    ),
                    (
                        "Recruiter", "Acme Services", "Lansing, MI",
                        "$70,000-$78,000", "Full-time", "Employer site",
                        "https://example.com/acme-recruiter", "Talent acquisition",
                        80, "strong_match", "ok", "[]", "[]", "Interested",
                        "", "", 1, 1
                    ),
                    (
                        "HR Coordinator", "Other Employer", "Detroit, MI",
                        "$60,000-$65,000", "Full-time", "Employer site",
                        "https://example.com/other-hr", "HR administration",
                        72, "review", "verify", "[]", "[]", "Applied",
                        "2026-11-02", "", 0, 1
                    ),
                ],
            )

    def tearDown(self):
        self.boards_patch.stop()
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def test_application_stage_filter_combines_with_search_and_saved_filter(self):
        response = self.client.get(
            "/?application=Applied&q=Acme&saved=1&lifecycle=active&page_size=10"
        )
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)

        self.assertIn("HR Generalist", page)
        self.assertNotIn("Recruiter</a>", page)
        self.assertNotIn("HR Coordinator", page)
        self.assertIn('name="application" onchange="this.form.submit()"', page)
        self.assertIn('<option value="Applied" selected>', page)
        self.assertIn("Applied 2026-11-01", page)
        self.assertIn("Follow-up 2026-11-20", page)

    def test_filter_links_preserve_active_search_and_pagination_settings(self):
        response = self.client.get(
            "/?decision=strong_match&saved=1&lifecycle=active&q=Acme&page_size=10"
        )
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        match = re.search(
            r'<a href="([^"]*decision=strong_match[^"]*)">Strong Match</a>',
            page,
        )
        self.assertIsNotNone(match)
        href = html.unescape(match.group(1))
        self.assertIn("saved=1", href)
        self.assertIn("lifecycle=active", href)
        self.assertIn("page_size=10", href)
        self.assertIn("q=Acme", href)

    def test_application_sort_groups_jobs_in_pipeline_order(self):
        with app_module.db() as conn:
            conn.executemany(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    application_status, posted_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    ("Offer Role", "Employer A", "Ann Arbor, MI", 95,
                     "strong_match", "ok", "Offer", "2026-11-10"),
                    ("Applied Role", "Employer B", "Ann Arbor, MI", 95,
                     "strong_match", "ok", "Applied", "2026-11-10"),
                    ("Interested Role", "Employer C", "Ann Arbor, MI", 95,
                     "strong_match", "ok", "Interested", "2026-11-10"),
                    ("Interview Role", "Employer D", "Ann Arbor, MI", 95,
                     "strong_match", "ok", "Interviewing", "2026-11-10"),
                ],
            )

        response = self.client.get(
            "/?sort=application&lifecycle=active&page_size=10"
        )
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        titles = re.findall(
            r'<h3 class="job-card-title"><a href="/job/\d+">([^<]+)</a></h3>',
            page,
        )
        positions = {title: titles.index(title) for title in (
            "Interested Role", "Applied Role", "Interview Role", "Offer Role"
        )}
        self.assertLess(positions["Interested Role"], positions["Applied Role"])
        self.assertLess(positions["Applied Role"], positions["Interview Role"])
        self.assertLess(positions["Interview Role"], positions["Offer Role"])
        self.assertIn('<option value="application" selected>', page)

    def test_ajax_status_update_preserves_saved_application_dates(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]

        response = self.client.post(
            f"/job/{job_id}/application",
            data={"application_status": "Interviewing"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])

        with app_module.db() as conn:
            row = conn.execute(
                "SELECT application_status, application_date, follow_up_date "
                "FROM jobs WHERE id=?",
                (job_id,),
            ).fetchone()

        self.assertEqual(row["application_status"], "Interviewing")
        self.assertEqual(row["application_date"], "2026-11-01")
        self.assertEqual(row["follow_up_date"], "2026-11-20")


if __name__ == "__main__":
    unittest.main()
