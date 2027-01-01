import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import app as app_module


class ApplicationTimelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.base_patch = patch.object(app_module, "BASE", self.root)
        self.db_patch = patch.object(app_module, "DB", self.root / "test.db")
        self.base_patch.start()
        self.db_patch.start()
        app_module.init_db()
        self.old_testing = app_module.app.config.get("TESTING")
        app_module.app.config.update(TESTING=True)
        self.client = app_module.app.test_client()
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    application_status, follow_up_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Example Employer", "Michigan",
                    85, "strong_match", "pass", "Interested",
                    date.today().isoformat()
                )
            )
            self.job_id = cursor.lastrowid

    def _create_interview_event(self, event_date, event_status):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Test interview', ?, ?)""",
                (self.job_id, event_date, event_status)
            )
            return cursor.lastrowid

    def _create_timeline_event(self, event_type, title, event_date):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date)
                   VALUES (?, ?, ?, ?)""",
                (self.job_id, event_type, title, event_date)
            )
            return cursor.lastrowid

    def tearDown(self):
        app_module.app.config["TESTING"] = self.old_testing
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def test_detail_page_renders_timeline_form_and_empty_state(self):
        response = self.client.get(f"/job/{self.job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="application-timeline"', html)
        self.assertIn('action="/job/%s/timeline"' % self.job_id, html)
        self.assertIn("Phone screen", html)
        self.assertIn("Interview", html)
        self.assertIn("Application activity will appear here", html)

    def test_manual_interview_event_is_saved_and_rendered(self):
        response = self.client.post(
            f"/job/{self.job_id}/timeline",
            data={
                "event_type": "interview",
                "event_date": "2026-11-18",
                "title": "First-round interview",
                "notes": "Meeting with the HR Director. Discuss recruiting needs."
            }
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("#application-timeline"))

        with app_module.db() as connection:
            event = connection.execute(
                "SELECT * FROM application_events WHERE job_id=?",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_type"], "interview")
        self.assertEqual(event["event_date"], "2026-11-18")
        self.assertEqual(event["title"], "First-round interview")

        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn("First-round interview", page)
        self.assertIn("Meeting with the HR Director.", page)

    def test_interview_preparation_saves_notes_and_checklist(self):
        event_date = (date.today() + timedelta(days=3)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Hiring manager interview', ?, 'scheduled')""",
                (self.job_id, event_date)
            )
            event_id = cursor.lastrowid
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/prep",
            data={
                "company_research": "Expanding its Michigan operations.",
                "talking_points": "Built recruiting processes at TAC.",
                "star_examples": "Reduced time-to-hire from 37.6 to 9.9 days.",
                "questions_to_ask": "What are the first 90-day priorities?",
                "compensation_notes": "Target range discussed during screening.",
                "completed_tasks": ["company_research", "star_examples", "questions"]
            }
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            prep = connection.execute(
                "SELECT * FROM interview_preparations WHERE event_id=?",
                (event_id,)
            ).fetchone()
        self.assertEqual(prep["company_research"], "Expanding its Michigan operations.")
        self.assertEqual(prep["talking_points"], "Built recruiting processes at TAC.")
        self.assertEqual(
            json.loads(prep["completed_tasks"]),
            ["company_research", "questions", "star_examples"]
        )
        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn("Expanding its Michigan operations.", page)
        self.assertIn("Prepare relevant examples and accomplishments", page)

    def test_interview_preparation_updates_existing_record_without_duplicates(self):
        event_date = (date.today() + timedelta(days=3)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'phone_screen', 'Recruiter screen', ?, 'scheduled')""",
                (self.job_id, event_date)
            )
            event_id = cursor.lastrowid
        url = f"/job/{self.job_id}/timeline/{event_id}/prep"
        self.client.post(url, data={"company_research": "First version"})
        self.client.post(url, data={"company_research": "Updated version"})
        with app_module.db() as connection:
            rows = connection.execute(
                "SELECT company_research FROM interview_preparations WHERE event_id=?",
                (event_id,)
            ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company_research"], "Updated version")

    def test_interview_preparation_rejects_invalid_checklist_and_closed_or_wrong_events(self):
        event_date = (date.today() + timedelta(days=3)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Scheduled interview', ?, 'scheduled')""",
                (self.job_id, event_date)
            )
            scheduled_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Completed interview', ?, 'completed')""",
                (self.job_id, event_date)
            )
            completed_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date)
                   VALUES (?, 'note', 'General note', ?)""",
                (self.job_id, event_date)
            )
            note_id = cursor.lastrowid
        url = f"/job/{self.job_id}/timeline/{scheduled_id}/prep"
        self.assertEqual(self.client.post(
            url, data={"company_research": "x" * 5001}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            url, data={"completed_tasks": ["not-a-checklist-item"]}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{completed_id}/prep",
            data={"company_research": "No longer editable"}
        ).status_code, 409)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{note_id}/prep",
            data={"company_research": "Not an interview"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/99999/prep",
            data={"company_research": "Missing event"}
        ).status_code, 404)
        with app_module.db() as connection:
            total = connection.execute(
                "SELECT COUNT(*) AS total FROM interview_preparations"
            ).fetchone()["total"]
        self.assertEqual(total, 0)

    def test_scheduled_interview_can_be_rescheduled_and_old_values_are_audited(self):
        old_date = (date.today() + timedelta(days=2)).isoformat()
        new_date = (date.today() + timedelta(days=5)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                "INSERT INTO job_contacts (job_id, name, role) VALUES (?, ?, ?)",
                (self.job_id, "Avery Recruiter", "Talent Acquisition")
            )
            contact_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_time,
                    event_format, event_location, contact_id, event_status)
                   VALUES (?, 'interview', 'Panel interview', ?, '10:00',
                           'Video', 'Teams', ?, 'scheduled')""",
                (self.job_id, old_date, contact_id)
            )
            event_id = cursor.lastrowid
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/schedule",
            data={
                "event_date": new_date, "event_time": "15:30",
                "event_format": "In person", "event_location": "Main office",
                "contact_id": str(contact_id)
            }
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith(f"#timeline-event-{event_id}"))
        with app_module.db() as connection:
            event = connection.execute(
                "SELECT * FROM application_events WHERE id=?", (event_id,)
            ).fetchone()
            audit = connection.execute(
                """SELECT event_type, previous_value, new_value
                   FROM application_events WHERE job_id=? AND event_type='interview_rescheduled'""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_date"], new_date)
        self.assertEqual(event["event_time"], "15:30")
        self.assertEqual(event["event_format"], "In person")
        self.assertEqual(event["event_location"], "Main office")
        self.assertEqual(event["contact_id"], contact_id)
        self.assertEqual(json.loads(audit["previous_value"])["date"], old_date)
        self.assertEqual(json.loads(audit["new_value"])["date"], new_date)
        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn(new_date, page)
        self.assertIn("Main office", page)

    def test_reschedule_rejects_invalid_past_foreign_contact_and_closed_events(self):
        future = (date.today() + timedelta(days=2)).isoformat()
        past = (date.today() - timedelta(days=1)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                "INSERT INTO jobs (title, company) VALUES (?, ?)",
                ("Different Job", "Different Company")
            )
            other_job_id = cursor.lastrowid
            cursor = connection.execute(
                "INSERT INTO job_contacts (job_id, name) VALUES (?, ?)",
                (other_job_id, "Foreign Contact")
            )
            foreign_contact_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Upcoming interview', ?, 'scheduled')""",
                (self.job_id, future)
            )
            event_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Completed interview', ?, 'completed')""",
                (self.job_id, future)
            )
            completed_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date)
                   VALUES (?, 'note', 'General note', ?)""",
                (self.job_id, future)
            )
            note_id = cursor.lastrowid
        valid = {"event_date": future, "event_time": "11:00"}
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/schedule",
            data={**valid, "event_date": past}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/schedule",
            data={**valid, "event_time": "28:99"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/schedule",
            data={**valid, "contact_id": str(foreign_contact_id)}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{completed_id}/schedule",
            data=valid
        ).status_code, 409)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{note_id}/schedule",
            data=valid
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/99999/timeline/{event_id}/schedule",
            data=valid
        ).status_code, 404)

    def test_recruiter_contact_timeline_entry_can_link_saved_contact(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                "INSERT INTO job_contacts (job_id, name, role) VALUES (?, ?, ?)",
                (self.job_id, "Casey Recruiter", "Talent Acquisition")
            )
            contact_id = cursor.lastrowid
        response = self.client.post(
            f"/job/{self.job_id}/timeline",
            data={
                "event_type": "recruiter_contact",
                "event_date": date.today().isoformat(),
                "contact_id": str(contact_id),
                "title": "Recruiter follow-up call",
                "notes": "Discussed interview timeline and next steps."
            }
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            event = connection.execute(
                """SELECT event_type, contact_id FROM application_events
                   WHERE job_id=? AND title='Recruiter follow-up call'""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_type"], "recruiter_contact")
        self.assertEqual(event["contact_id"], contact_id)
        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn("With Casey Recruiter", page)
        self.assertIn("Discussed interview timeline and next steps.", page)

    def test_contact_link_on_general_note_is_rejected_and_requires_a_date(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                "INSERT INTO job_contacts (job_id, name) VALUES (?, ?)",
                (self.job_id, "Jordan Recruiter")
            )
            contact_id = cursor.lastrowid
        base = {
            "event_type": "note", "title": "General note",
            "contact_id": str(contact_id)
        }
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={**base, "event_date": date.today().isoformat()}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={**base, "event_date": ""}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={
                "event_type": "recruiter_contact",
                "title": "Call without date",
                "contact_id": str(contact_id)
            }
        ).status_code, 400)
        with app_module.db() as connection:
            total = connection.execute(
                "SELECT COUNT(*) AS total FROM application_events WHERE job_id=?",
                (self.job_id,)
            ).fetchone()["total"]
        self.assertEqual(total, 0)

    def test_interview_creation_defaults_to_scheduled_status(self):
        self.client.post(
            f"/job/{self.job_id}/timeline",
            data={
                "event_type": "interview",
                "event_date": (date.today() + timedelta(days=2)).isoformat(),
                "title": "Upcoming interview"
            }
        )
        with app_module.db() as connection:
            event = connection.execute(
                "SELECT event_status FROM application_events WHERE job_id=?",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_status"], "scheduled")

    def test_completed_interview_debrief_saves_and_updates_without_duplicates(self):
        event_id = self._create_interview_event(
            event_date=date.today().isoformat(), event_status="completed"
        )
        payload = {
            "overall_impression": "positive",
            "went_well": "Clear discussion of employee relations experience.",
            "concerns": "Need clarity on team size.",
            "next_steps": "Recruiter will follow up next Tuesday.",
            "role_fit_score": "4",
            "manager_fit_score": "3",
            "culture_fit_score": "5",
            "compensation_fit_score": "2",
            "growth_fit_score": "4"
        }
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/debrief", data=payload
        )
        self.assertEqual(response.status_code, 302)
        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn("Interview debrief", page)
        self.assertIn(payload["went_well"], page)
        self.assertIn(payload["concerns"], page)
        self.assertIn(payload["next_steps"], page)
        self.assertIn('value="positive" selected', page)

        updated = {**payload, "overall_impression": "mixed", "next_steps": "Second round expected."}
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/debrief", data=updated
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            rows = connection.execute(
                "SELECT * FROM interview_debriefs WHERE event_id=?", (event_id,)
            ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["overall_impression"], "mixed")
        self.assertEqual(rows[0]["next_steps"], "Second round expected.")
        self.assertEqual(rows[0]["role_fit_score"], 4)
        self.assertEqual(rows[0]["manager_fit_score"], 3)
        self.assertEqual(rows[0]["culture_fit_score"], 5)

    def test_existing_interview_debrief_table_gets_scorecard_columns(self):
        legacy_db = self.root / "legacy_debrief.db"
        with patch.object(app_module, "DB", legacy_db):
            with app_module.db() as connection:
                connection.execute(
                    """CREATE TABLE interview_debriefs (
                       id INTEGER PRIMARY KEY AUTOINCREMENT,
                       job_id INTEGER NOT NULL,
                       event_id INTEGER NOT NULL UNIQUE,
                       overall_impression TEXT NOT NULL,
                       went_well TEXT, concerns TEXT, next_steps TEXT,
                       updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )"""
                )
            app_module.init_db()
            with app_module.db() as connection:
                columns = {
                    row["name"] for row in connection.execute(
                        "PRAGMA table_info(interview_debriefs)"
                    )
                }
        self.assertTrue({
            "role_fit_score", "manager_fit_score", "culture_fit_score",
            "compensation_fit_score", "growth_fit_score"
        }.issubset(columns))

    def test_interview_debrief_schedules_follow_up_and_records_timeline_change(self):
        event_id = self._create_interview_event(
            event_date=date.today().isoformat(), event_status="completed"
        )
        reminder = (date.today() + timedelta(days=4)).isoformat()
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/debrief",
            data={"overall_impression": "positive", "follow_up_date": reminder}
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            job = connection.execute(
                "SELECT follow_up_date FROM jobs WHERE id=?", (self.job_id,)
            ).fetchone()
            events = connection.execute(
                """SELECT event_type, previous_value, new_value
                   FROM application_events
                   WHERE job_id=? AND event_type='follow_up_date_changed'""",
                (self.job_id,)
            ).fetchall()
        self.assertEqual(job["follow_up_date"], reminder)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["previous_value"], date.today().isoformat())
        self.assertEqual(events[0]["new_value"], reminder)
        dashboard = self.client.get("/?queue=all").get_data(as_text=True)
        self.assertIn("Example Employer", dashboard)
        self.assertIn(reminder, dashboard)

    def test_interview_debrief_follow_up_date_rejects_past_and_invalid_and_blank_preserves_existing(self):
        event_id = self._create_interview_event(
            event_date=date.today().isoformat(), event_status="completed"
        )
        existing = (date.today() + timedelta(days=6)).isoformat()
        with app_module.db() as connection:
            connection.execute(
                "UPDATE jobs SET follow_up_date=? WHERE id=?",
                (existing, self.job_id)
            )
        base = {"overall_impression": "mixed"}
        for invalid in ("not-a-date", (date.today() - timedelta(days=1)).isoformat()):
            response = self.client.post(
                f"/job/{self.job_id}/timeline/{event_id}/debrief",
                data={**base, "follow_up_date": invalid}
            )
            self.assertEqual(response.status_code, 400)
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/debrief", data=base
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            job = connection.execute(
                "SELECT follow_up_date FROM jobs WHERE id=?", (self.job_id,)
            ).fetchone()
            events = connection.execute(
                """SELECT COUNT(*) FROM application_events
                   WHERE job_id=? AND event_type='follow_up_date_changed'""",
                (self.job_id,)
            ).fetchone()[0]
        self.assertEqual(job["follow_up_date"], existing)
        self.assertEqual(events, 0)

    def test_interview_debrief_rejects_scheduled_cancelled_wrong_event_and_invalid_data(self):
        scheduled_id = self._create_interview_event(
            event_date=(date.today() + timedelta(days=1)).isoformat(),
            event_status="scheduled"
        )
        cancelled_id = self._create_interview_event(
            event_date=date.today().isoformat(), event_status="cancelled"
        )
        other_id = self._create_timeline_event(
            event_type="recruiter_contact", title="Recruiter call",
            event_date=date.today().isoformat()
        )
        completed_id = self._create_interview_event(
            event_date=date.today().isoformat(), event_status="completed"
        )
        payload = {"overall_impression": "positive"}
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{scheduled_id}/debrief", data=payload
        ).status_code, 409)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{cancelled_id}/debrief", data=payload
        ).status_code, 409)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{other_id}/debrief", data=payload
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{completed_id}/debrief",
            data={"overall_impression": "invented"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{completed_id}/debrief",
            data={**payload, "role_fit_score": "6"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{completed_id}/debrief",
            data={**payload, "manager_fit_score": "excellent"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{completed_id}/debrief",
            data={**payload, "went_well": "x" * 5001}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id + 999}/timeline/{completed_id}/debrief",
            data=payload
        ).status_code, 404)
        with app_module.db() as connection:
            count = connection.execute("SELECT COUNT(*) FROM interview_debriefs").fetchone()[0]
        self.assertEqual(count, 0)

    def test_interview_can_be_marked_completed_and_removed_from_agenda(self):
        event_date = (date.today() + timedelta(days=2)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Final interview', ?, 'scheduled')""",
                (self.job_id, event_date)
            )
            event_id = cursor.lastrowid
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/status",
            data={"status": "completed"}
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            event = connection.execute(
                "SELECT event_status FROM application_events WHERE id=?",
                (event_id,)
            ).fetchone()
            audit = connection.execute(
                """SELECT event_type, previous_value, new_value
                   FROM application_events WHERE job_id=? ORDER BY id DESC LIMIT 1""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_status"], "completed")
        self.assertEqual(audit["event_type"], "interview_status")
        self.assertEqual(audit["previous_value"], "scheduled")
        self.assertEqual(audit["new_value"], "completed")
        self.assertNotIn("Final interview", self.client.get("/").get_data(as_text=True))

    def test_interview_can_be_cancelled_and_removed_from_agenda(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'phone_screen', 'Recruiter screen', ?, 'scheduled')""",
                (self.job_id, (date.today() + timedelta(days=3)).isoformat())
            )
            event_id = cursor.lastrowid
        response = self.client.post(
            f"/job/{self.job_id}/timeline/{event_id}/status",
            data={"status": "cancelled"}
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            event = connection.execute(
                "SELECT event_status FROM application_events WHERE id=?",
                (event_id,)
            ).fetchone()
        self.assertEqual(event["event_status"], "cancelled")
        self.assertNotIn("Recruiter screen", self.client.get("/").get_data(as_text=True))

    def test_interview_status_rejects_invalid_actions_wrong_event_types_and_repeat_updates(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Scheduled interview', ?, 'scheduled')""",
                (self.job_id, (date.today() + timedelta(days=1)).isoformat())
            )
            interview_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date)
                   VALUES (?, 'note', 'General note', ?)""",
                (self.job_id, date.today().isoformat())
            )
            note_id = cursor.lastrowid
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{interview_id}/status",
            data={"status": "unknown"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{note_id}/status",
            data={"status": "completed"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/99999/status",
            data={"status": "completed"}
        ).status_code, 404)
        self.assertEqual(self.client.post(
            f"/job/99999/timeline/{interview_id}/status",
            data={"status": "completed"}
        ).status_code, 404)
        self.client.post(
            f"/job/{self.job_id}/timeline/{interview_id}/status",
            data={"status": "completed"}
        )
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline/{interview_id}/status",
            data={"status": "cancelled"}
        ).status_code, 409)

    def test_existing_application_events_table_gets_interview_columns(self):
        legacy_path = self.root / "legacy.db"
        connection = sqlite3.connect(legacy_path)
        connection.execute(
            """CREATE TABLE application_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                title TEXT NOT NULL,
                notes TEXT,
                event_date TEXT,
                previous_value TEXT,
                new_value TEXT,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.commit()
        connection.close()
        with patch.object(app_module, "DB", legacy_path):
            app_module.init_db()
        connection = sqlite3.connect(legacy_path)
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(application_events)")
        }
        connection.close()
        self.assertTrue({
            "event_time", "event_location", "event_format", "contact_id",
            "event_status"
        }.issubset(columns))

    def test_interview_logistics_and_linked_contact_are_saved_and_rendered(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO job_contacts (job_id, name, role, email)
                   VALUES (?, ?, ?, ?)""",
                (self.job_id, "Morgan Recruiter", "Talent Acquisition", "morgan@example.com")
            )
            contact_id = cursor.lastrowid
        response = self.client.post(
            f"/job/{self.job_id}/timeline",
            data={
                "event_type": "interview",
                "event_date": "2026-11-20",
                "event_time": "14:30",
                "event_format": "Video",
                "event_location": "Microsoft Teams",
                "contact_id": str(contact_id),
                "title": "Second-round interview",
                "notes": "Meet with the HR Director."
            }
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            event = connection.execute(
                "SELECT * FROM application_events WHERE job_id=?",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_time"], "14:30")
        self.assertEqual(event["event_format"], "Video")
        self.assertEqual(event["event_location"], "Microsoft Teams")
        self.assertEqual(event["contact_id"], contact_id)
        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn("14:30", page)
        self.assertIn("Microsoft Teams", page)
        self.assertIn("Morgan Recruiter", page)

    def test_interview_logistics_require_valid_date_time_and_same_job_contact(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                "INSERT INTO jobs (title, company) VALUES (?, ?)",
                ("Other Role", "Other Company")
            )
            other_job_id = cursor.lastrowid
            cursor = connection.execute(
                "INSERT INTO job_contacts (job_id, name) VALUES (?, ?)",
                (other_job_id, "Unrelated Contact")
            )
            foreign_contact_id = cursor.lastrowid
        base = {
            "event_type": "interview", "title": "Interview",
            "event_date": "2026-11-20"
        }
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={**base, "event_time": "25:90"}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={**base, "event_time": "14:30", "event_date": ""}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={**base, "contact_id": str(foreign_contact_id)}
        ).status_code, 400)
        self.assertEqual(self.client.post(
            f"/job/{self.job_id}/timeline",
            data={**base, "event_location": "x" * 241}
        ).status_code, 400)
        with app_module.db() as connection:
            total = connection.execute(
                "SELECT COUNT(*) AS total FROM application_events WHERE job_id=?",
                (self.job_id,)
            ).fetchone()["total"]
        self.assertEqual(total, 0)

    def test_application_stage_change_is_recorded_only_when_changed(self):
        for _ in range(2):
            response = self.client.post(
                f"/job/{self.job_id}/application",
                data={
                    "application_status": "Applied",
                    "application_date": "2026-11-13",
                    "follow_up_date": "",
                    "application_notes": ""
                }
            )
            self.assertEqual(response.status_code, 302)

        with app_module.db() as connection:
            events = connection.execute(
                """SELECT event_type, previous_value, new_value
                   FROM application_events WHERE job_id=?
                   ORDER BY id""",
                (self.job_id,)
            ).fetchall()
        status_events = [event for event in events if event["event_type"] == "status_changed"]
        application_date_events = [
            event for event in events if event["event_type"] == "application_date_changed"
        ]
        self.assertEqual(len(status_events), 1)
        self.assertEqual(status_events[0]["previous_value"], "Interested")
        self.assertEqual(status_events[0]["new_value"], "Applied")
        self.assertEqual(len(application_date_events), 1)

    def test_previously_recorded_follow_up_history_appears_in_timeline(self):
        with app_module.db() as connection:
            connection.execute(
                """INSERT INTO follow_up_history
                   (job_id, job_title, company, action,
                    previous_due_date, new_due_date)
                   VALUES (?, ?, ?, 'completed', ?, NULL)""",
                (
                    self.job_id, "HR Generalist", "Example Employer",
                    date.today().isoformat()
                )
            )

        response = self.client.get(f"/job/{self.job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Follow-up completed", html)
        self.assertIn("Reminder cleared.", html)

    def test_follow_up_completion_also_enters_application_timeline(self):
        response = self.client.post(
            f"/job/{self.job_id}/follow-up",
            data={"action": "complete"}
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            event = connection.execute(
                """SELECT event_type, previous_value, new_value
                   FROM application_events WHERE job_id=?""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(event["event_type"], "follow_up_completed")
        self.assertEqual(event["previous_value"], date.today().isoformat())
        self.assertIsNone(event["new_value"])

    def test_timeline_rejects_invalid_or_incomplete_entries(self):
        invalid_type = self.client.post(
            f"/job/{self.job_id}/timeline",
            data={"event_type": "made_up", "title": "Test"}
        )
        missing_title = self.client.post(
            f"/job/{self.job_id}/timeline",
            data={"event_type": "note", "title": ""}
        )
        invalid_date = self.client.post(
            f"/job/{self.job_id}/timeline",
            data={"event_type": "note", "title": "Test", "event_date": "not-a-date"}
        )
        self.assertEqual(invalid_type.status_code, 400)
        self.assertEqual(missing_title.status_code, 400)
        self.assertEqual(invalid_date.status_code, 400)

        with app_module.db() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM application_events WHERE job_id=?",
                (self.job_id,)
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_missing_job_timeline_submission_returns_404(self):
        response = self.client.post(
            "/job/999999/timeline",
            data={"event_type": "note", "title": "Test"}
        )
        self.assertEqual(response.status_code, 404)

    def test_dashboard_interview_agenda_shows_saved_preparation_progress(self):
        event_date = (date.today() + timedelta(days=2)).isoformat()
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'interview', 'Prepared interview', ?, 'scheduled')""",
                (self.job_id, event_date)
            )
            event_id = cursor.lastrowid
            connection.execute(
                """INSERT INTO interview_preparations
                   (job_id, event_id, company_research, completed_tasks)
                   VALUES (?, ?, ?, ?)""",
                (
                    self.job_id, event_id, "Research completed",
                    json.dumps(["company_research", "questions"])
                )
            )
            connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date, event_status)
                   VALUES (?, 'phone_screen', 'Unprepared phone screen', ?, 'scheduled')""",
                (self.job_id, event_date)
            )
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("2/6 complete", html)
        self.assertIn("0/6 complete", html)
        self.assertIn('aria-valuenow="2"', html)
        self.assertIn('aria-valuenow="0"', html)

    def test_dashboard_interview_agenda_shows_only_upcoming_active_interviews(self):
        today = date.today()
        tomorrow = (today + timedelta(days=1)).isoformat()
        later = (today + __import__("datetime").timedelta(days=4)).isoformat()
        yesterday = (today - __import__("datetime").timedelta(days=1)).isoformat()

        with app_module.db() as connection:
            cursor = connection.execute(
                "INSERT INTO job_contacts (job_id, name, role) VALUES (?, ?, ?)",
                (self.job_id, "Jordan Recruiter", "Talent Acquisition")
            )
            contact_id = cursor.lastrowid
            connection.executemany(
                """INSERT INTO application_events
                   (job_id, event_type, title, notes, event_date,
                    event_time, event_location, event_format, contact_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (self.job_id, "interview", "Final interview", "Meet the VP.",
                     later, "15:00", "Main office", "In person", contact_id),
                    (self.job_id, "phone_screen", "Recruiter phone screen", "",
                     tomorrow, "09:30", "Phone", "Phone", None),
                    (self.job_id, "interview", "Past interview", "",
                     yesterday, None, None, None, None),
                    (self.job_id, "note", "Future note", "", later,
                     None, None, None, None),
                ]
            )
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    application_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                ("HR Assistant", "Rejected Employer", "Michigan",
                 70, "review", "pass", "Rejected")
            )
            rejected_job_id = cursor.lastrowid
            connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, event_date)
                   VALUES (?, 'interview', 'Rejected role interview', ?)""",
                (rejected_job_id, later)
            )

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Upcoming interviews", html)
        self.assertIn("Recruiter phone screen", html)
        self.assertIn("Final interview", html)
        self.assertNotIn("Past interview", html)
        self.assertNotIn("Future note", html)
        self.assertNotIn("Rejected role interview", html)
        self.assertLess(
            html.index("Recruiter phone screen"),
            html.index("Final interview")
        )
        self.assertIn("2 scheduled", html)
        self.assertIn("15:00", html)
        self.assertIn("In person", html)
        self.assertIn("Main office", html)
        self.assertIn("Jordan Recruiter", html)
        self.assertIn("09:30", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
