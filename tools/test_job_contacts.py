import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import app as app_module


class JobContactManagementTests(unittest.TestCase):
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
                   (title, company, location, score, decision, salary_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                ("HR Generalist", "Example Employer", "Michigan", 85,
                 "strong_match", "pass")
            )
            self.job_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                ("Recruiter", "Other Employer", "Michigan", 75,
                 "possible_match", "pass")
            )
            self.other_job_id = cursor.lastrowid

    def tearDown(self):
        app_module.app.config["TESTING"] = self.old_testing
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def contact_data(self, **overrides):
        values = {
            "name": "Taylor Recruiter",
            "role": "Talent Acquisition Partner",
            "email": "taylor@example.com",
            "phone": "555-0100",
            "linkedin_url": "https://www.linkedin.com/in/taylor-recruiter",
            "notes": "Prefers email. Follow up next Tuesday."
        }
        values.update(overrides)
        return values

    def add_contact(self, **overrides):
        return self.client.post(
            f"/job/{self.job_id}/contacts",
            data=self.contact_data(**overrides)
        )

    def test_contact_section_renders_empty_state_and_form(self):
        response = self.client.get(f"/job/{self.job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="job-contacts"', html)
        self.assertIn('action="/job/%s/contacts"' % self.job_id, html)
        self.assertIn("No contacts saved for this opportunity yet.", html)

    def test_contact_create_is_saved_rendered_and_added_to_timeline(self):
        response = self.add_contact()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("#job-contacts"))
        with app_module.db() as connection:
            contact = connection.execute(
                "SELECT * FROM job_contacts WHERE job_id=?", (self.job_id,)
            ).fetchone()
            event = connection.execute(
                """SELECT event_type, title FROM application_events
                   WHERE job_id=? ORDER BY id DESC LIMIT 1""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(contact["name"], "Taylor Recruiter")
        self.assertEqual(contact["email"], "taylor@example.com")
        self.assertEqual(event["event_type"], "contact_added")
        page = self.client.get(f"/job/{self.job_id}").get_data(as_text=True)
        self.assertIn("Taylor Recruiter", page)
        self.assertIn("mailto:taylor@example.com", page)
        self.assertIn("Prefers email.", page)

    def test_contact_update_changes_fields_and_records_timeline_event(self):
        self.add_contact()
        with app_module.db() as connection:
            contact_id = connection.execute(
                "SELECT id FROM job_contacts WHERE job_id=?", (self.job_id,)
            ).fetchone()["id"]
        response = self.client.post(
            f"/job/{self.job_id}/contacts/{contact_id}",
            data=self.contact_data(name="Taylor Smith", role="HR Manager")
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            contact = connection.execute(
                "SELECT name, role FROM job_contacts WHERE id=?", (contact_id,)
            ).fetchone()
            event = connection.execute(
                """SELECT event_type FROM application_events
                   WHERE job_id=? ORDER BY id DESC LIMIT 1""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(contact["name"], "Taylor Smith")
        self.assertEqual(contact["role"], "HR Manager")
        self.assertEqual(event["event_type"], "contact_updated")

    def test_contact_delete_removes_record_and_preserves_audit_event(self):
        self.add_contact()
        with app_module.db() as connection:
            contact_id = connection.execute(
                "SELECT id FROM job_contacts WHERE job_id=?", (self.job_id,)
            ).fetchone()["id"]
        response = self.client.post(
            f"/job/{self.job_id}/contacts/{contact_id}/delete"
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            remaining = connection.execute(
                "SELECT COUNT(*) AS total FROM job_contacts WHERE id=?",
                (contact_id,)
            ).fetchone()["total"]
            event = connection.execute(
                """SELECT event_type, title FROM application_events
                   WHERE job_id=? ORDER BY id DESC LIMIT 1""",
                (self.job_id,)
            ).fetchone()
        self.assertEqual(remaining, 0)
        self.assertEqual(event["event_type"], "contact_removed")
        self.assertIn("Taylor Recruiter", event["title"])

    def test_contact_validation_rejects_missing_name_bad_email_and_unsafe_url(self):
        self.assertEqual(self.add_contact(name="").status_code, 400)
        self.assertEqual(self.add_contact(email="not-an-email").status_code, 400)
        self.assertEqual(
            self.add_contact(linkedin_url="http://www.linkedin.com/in/example").status_code,
            400
        )
        self.assertEqual(
            self.add_contact(linkedin_url="https://evil.example/profile").status_code,
            400
        )
        with app_module.db() as connection:
            total = connection.execute(
                "SELECT COUNT(*) AS total FROM job_contacts"
            ).fetchone()["total"]
        self.assertEqual(total, 0)

    def test_contact_routes_reject_unknown_jobs_and_cross_job_contact_ids(self):
        self.assertEqual(
            self.client.post("/job/99999/contacts", data=self.contact_data()).status_code,
            404
        )
        self.add_contact()
        with app_module.db() as connection:
            contact_id = connection.execute(
                "SELECT id FROM job_contacts WHERE job_id=?", (self.job_id,)
            ).fetchone()["id"]
        self.assertEqual(
            self.client.post(
                f"/job/{self.other_job_id}/contacts/{contact_id}",
                data=self.contact_data()
            ).status_code,
            404
        )
        self.assertEqual(
            self.client.post(
                f"/job/{self.other_job_id}/contacts/{contact_id}/delete"
            ).status_code,
            404
        )


if __name__ == "__main__":
    unittest.main()
