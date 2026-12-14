import html
import re
import tempfile
import unittest
from datetime import date, timedelta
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

    def test_dashboard_filters_are_progressively_disclosed_and_search_stays_primary(self):
        response = self.client.get("/?queue=all")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('<details class="dashboard-filter-panel">', page)
        self.assertIn("<strong>More filters</strong>", page)
        self.assertIn('class="dashboard-search-area"', page)
        self.assertIn('type="search" name="q"', page)
        self.assertIn('<div class="shortlist-heading">', page)
        self.assertIn('<div class="job-list">', page)
        self.assertIn('class="job-card-main"', page)
        self.assertIn('class="job-card-compensation"', page)
        self.assertIn('class="job-card-eligibility"', page)
        self.assertIn('class="job-card-stage"', page)
        self.assertIn('Via Employer site', page)
        self.assertIn('Open original posting', page)
        self.assertIn('class="job-save-form"', page)
        self.assertIn('role="tablist"', page)
        self.assertIn('role="tab"', page)
        self.assertIn('aria-controls="follow-up"', page)
        self.assertIn('role="tabpanel"', page)
        self.assertIn("link.setAttribute('aria-selected', String(active))", page)
        self.assertIn("event.key === 'ArrowRight'", page)
        self.assertIn("event.key === 'Home'", page)

    def test_dashboard_compares_interview_scorecards_by_role(self):
        with app_module.db() as connection:
            first_job = connection.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]
            second_job = connection.execute(
                "SELECT id FROM jobs WHERE title='Recruiter'"
            ).fetchone()["id"]
            event_ids = []
            for job_id, title in (
                (first_job, "First completed interview"),
                (first_job, "Second completed interview"),
                (second_job, "Recruiter interview"),
            ):
                cursor = connection.execute(
                    """INSERT INTO application_events
                       (job_id, event_type, title, event_date, event_status)
                       VALUES (?, 'interview', ?, ?, 'completed')""",
                    (job_id, title, date.today().isoformat()),
                )
                event_ids.append(cursor.lastrowid)
            connection.executemany(
                """INSERT INTO interview_debriefs
                   (job_id, event_id, overall_impression,
                    role_fit_score, manager_fit_score, culture_fit_score,
                    compensation_fit_score, growth_fit_score)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (first_job, event_ids[0], "Good", 5, 4, 3, 2, 1),
                    (first_job, event_ids[1], "Strong", 4, 4, 4, 4, 4),
                    (second_job, event_ids[2], "Excellent", 5, None, None, None, None),
                ],
            )

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        recruiter_position = page.index("Recruiter</a>", page.index("scorecard-comparison-panel"))
        generalist_position = page.index("HR Generalist</a>", page.index("scorecard-comparison-panel"))
        self.assertLess(recruiter_position, generalist_position)
        self.assertIn("5.0/5", page[page.index("scorecard-comparison-panel"):])
        self.assertIn("3.5/5", page[page.index("scorecard-comparison-panel"):])
        self.assertIn("4.5/5", page[page.index("scorecard-comparison-panel"):])
        self.assertIn("2 debriefs", page[page.index("scorecard-comparison-panel"):])
        self.assertIn("Not rated", page[page.index("scorecard-comparison-panel"):])

    def test_dashboard_scorecard_comparison_has_clear_empty_state(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Interview scorecard comparison", page)
        self.assertIn("No completed interview scorecards have ratings yet.", page)

    def test_job_search_performance_metrics_use_submitted_applications_and_non_cancelled_interviews(self):
        today = date.today()
        applications = [
            ("Applied one", "Metrics Employer A", "Applied", (today - timedelta(days=10)).isoformat()),
            ("Interviewing two", "Metrics Employer B", "Interviewing", (today - timedelta(days=5)).isoformat()),
            ("Applied three", "Metrics Employer C", "Applied", (today - timedelta(days=8)).isoformat()),
            ("Offer four", "Metrics Employer D", "Offer", (today - timedelta(days=20)).isoformat()),
        ]
        with app_module.db() as connection:
            job_ids = []
            for title, company, status, application_date in applications:
                cursor = connection.execute(
                    """INSERT INTO jobs
                       (title, company, location, score, decision, salary_status,
                        application_status, application_date)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        title, company, "Michigan", 75, "strong_match", "pass",
                        status, application_date
                    )
                )
                job_ids.append(cursor.lastrowid)
            connection.executemany(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, ?, ?, ?, ?)""",
                [
                    (job_ids[0], "interview", "Cancelled early interview",
                     (today - timedelta(days=7)).isoformat(), "cancelled"),
                    (job_ids[0], "interview", "First completed interview",
                     (today - timedelta(days=4)).isoformat(), "completed"),
                    (job_ids[1], "phone_screen", "Upcoming phone screen",
                     (today + timedelta(days=2)).isoformat(), "scheduled"),
                    (job_ids[2], "interview", "Before application interview",
                     (today - timedelta(days=9)).isoformat(), "completed"),
                    (job_ids[3], "interview", "Offer interview",
                     (today - timedelta(days=10)).isoformat(), "completed"),
                ]
            )

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        # The fixture already contains two dated applications, bringing the total to six.
        self.assertIn("6</strong><span>Applications sent", page)
        self.assertIn("3</strong><span>Reached interview", page)
        self.assertIn("50.0%</strong><span>Interview rate", page)
        self.assertIn("1</strong><span>Offers received", page)
        self.assertIn("7.7</strong><span>Days to first interview", page)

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

    def test_tracked_stage_pagination_preserves_queue_and_inactive_history(self):
        with app_module.db() as connection:
            connection.executemany(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    application_status, is_active, posted_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        f"Inactive Applied Role {index:02d}",
                        f"Former Employer {index:02d}", "Michigan",
                        80, "strong_match", "ok", "Applied", 0,
                        date.today().isoformat(),
                    )
                    for index in range(11)
                ],
            )

        first = self.client.get(
            "/?queue=tracked&application=Applied&page_size=10"
        )
        self.assertEqual(first.status_code, 200)
        page = first.get_data(as_text=True)
        match = re.search(r'<a href="([^"]*)">Next →</a>', page)
        self.assertIsNotNone(match)
        next_url = html.unescape(match.group(1))
        self.assertIn("queue=tracked", next_url)
        self.assertIn("application=Applied", next_url)

        second = self.client.get(next_url)
        self.assertEqual(second.status_code, 200)
        second_page = second.get_data(as_text=True)
        self.assertIn("Inactive Applied Role", second_page)
        self.assertIn("In application pipeline", second_page)

    def test_clear_search_preserves_tracked_queue_and_inactive_stage_history(self):
        with app_module.db() as connection:
            connection.execute(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    application_status, is_active, posted_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "Inactive Tracked Clear Search Role",
                    "Former Employer Clear Search", "Michigan",
                    80, "strong_match", "ok", "Applied", 0,
                    date.today().isoformat(),
                ),
            )

        response = self.client.get(
            "/?queue=tracked&application=Applied&q=NoMatchingSearchTerm"
        )
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        match = re.search(r'<a href="([^"]*)">Clear search</a>', page)
        self.assertIsNotNone(match)
        clear_url = html.unescape(match.group(1))
        self.assertIn("queue=tracked", clear_url)
        self.assertIn("application=Applied", clear_url)
        self.assertNotIn("q=", clear_url)

        cleared = self.client.get(clear_url)
        self.assertEqual(cleared.status_code, 200)
        self.assertIn(
            "Inactive Tracked Clear Search Role",
            cleared.get_data(as_text=True),
        )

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

    def test_follow_up_queue_groups_dates_and_excludes_closed_applications(self):
        today = date.today()
        with app_module.db() as conn:
            conn.execute(
                "UPDATE jobs SET follow_up_date=? WHERE title='HR Generalist'",
                ((today - timedelta(days=2)).isoformat(),),
            )
            conn.execute(
                "UPDATE jobs SET follow_up_date=? WHERE title='Recruiter'",
                (today.isoformat(),),
            )
            conn.execute(
                """UPDATE jobs SET follow_up_date=?, application_status='Rejected'
                   WHERE title='HR Coordinator'""",
                ((today + timedelta(days=2)).isoformat(),),
            )

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        queue = page.split('<details class="followup-panel" open>', 1)[1].split("</details>", 1)[0]
        self.assertIn("Overdue (1)", queue)
        self.assertIn("Due today (1)", queue)
        self.assertIn("Upcoming (0)", queue)
        self.assertIn("HR Generalist", queue)
        self.assertIn("Recruiter", queue)
        self.assertNotIn("HR Coordinator", queue)
        self.assertEqual(queue.count('class="follow-up-action-form"'), 4)

    def test_follow_up_complete_clears_date_without_changing_application_stage(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]

        response = self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "complete"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/#follow-up")

        with app_module.db() as conn:
            row = conn.execute(
                "SELECT follow_up_date, application_status FROM jobs WHERE id=?",
                (job_id,),
            ).fetchone()
        self.assertEqual(row["follow_up_date"], "")
        self.assertEqual(row["application_status"], "Applied")

    def test_follow_up_snooze_moves_date_seven_days_from_today(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]

        response = self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "snooze_7"}
        )
        self.assertEqual(response.status_code, 302)

        with app_module.db() as conn:
            row = conn.execute(
                "SELECT follow_up_date FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
        self.assertEqual(
            row["follow_up_date"],
            (date.today() + timedelta(days=7)).isoformat(),
        )

    def test_follow_up_history_records_completion_and_snooze_atomically(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]

        completed = self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "complete"}
        )
        self.assertEqual(completed.status_code, 302)

        with app_module.db() as conn:
            conn.execute(
                "UPDATE jobs SET follow_up_date=? WHERE id=?",
                (date.today().isoformat(), job_id),
            )

        snoozed = self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "snooze_7"}
        )
        self.assertEqual(snoozed.status_code, 302)

        with app_module.db() as conn:
            events = conn.execute(
                """SELECT action, previous_due_date, new_due_date
                   FROM follow_up_history WHERE job_id=?
                   ORDER BY id""",
                (job_id,),
            ).fetchall()
            job = conn.execute(
                "SELECT follow_up_date FROM jobs WHERE id=?", (job_id,)
            ).fetchone()

        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["action"], "completed")
        self.assertEqual(events[0]["previous_due_date"], "2026-11-20")
        self.assertIsNone(events[0]["new_due_date"])
        self.assertEqual(events[1]["action"], "snoozed")
        self.assertEqual(
            events[1]["previous_due_date"], date.today().isoformat()
        )
        self.assertEqual(
            events[1]["new_due_date"],
            (date.today() + timedelta(days=7)).isoformat(),
        )
        self.assertEqual(
            job["follow_up_date"],
            (date.today() + timedelta(days=7)).isoformat(),
        )

    def test_follow_up_history_is_visible_after_completion(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]

        self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "complete"}
        )
        response = self.client.get("/#follow-up")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        history = page.split('<section class="followup-history"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Recent follow-up activity", history)
        self.assertIn("Completed", history)
        self.assertIn("HR Generalist", history)
        self.assertIn("2026-11-20", history)

    def test_follow_up_actions_require_an_existing_scheduled_date(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='Recruiter'"
            ).fetchone()["id"]

        response = self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "complete"}
        )
        self.assertEqual(response.status_code, 409)
        with app_module.db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM follow_up_history WHERE job_id=?",
                (job_id,),
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_follow_up_rejects_unknown_action(self):
        with app_module.db() as conn:
            job_id = conn.execute(
                "SELECT id FROM jobs WHERE title='HR Generalist'"
            ).fetchone()["id"]

        response = self.client.post(
            f"/job/{job_id}/follow-up", data={"action": "delete"}
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
