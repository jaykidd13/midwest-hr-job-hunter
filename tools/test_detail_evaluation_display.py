import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class DetailEvaluationDisplayTests(unittest.TestCase):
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

    def tearDown(self):
        app_module.app.config["TESTING"] = self.old_testing
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def test_evaluation_reasons_and_gaps_render_as_readable_lists(self):
        reasons = ["Salary requirement is within target."]
        gaps = ["Six years of experience requires individual review."]
        with sqlite3.connect(app_module.DB) as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                (title, company, location, reasons, gaps, description,
                 score, decision, salary_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Test Employer", "Michigan",
                    json.dumps(reasons), json.dumps(gaps),
                    "Test job description.", 85, "strong_match", "pass"
                )
            )
            job_id = cursor.lastrowid

        response = self.client.get(f"/job/{job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        self.assertIn("Salary requirement is within target.", html)
        self.assertIn(
            "Six years of experience requires individual review.", html
        )
        self.assertGreaterEqual(html.count("<li"), 2)
        self.assertNotIn('["Salary requirement', html)



    def test_master_resume_is_compared_with_job_requirements(self):
        resume_text = (
            "Human Resources professional with employee relations, "
            "workplace investigations, full-cycle recruiting, and onboarding experience."
        )
        description = (
            "HR Generalist responsible for employee relations, investigations, "
            "recruiting, onboarding, benefits administration, and OSHA compliance."
        )
        with sqlite3.connect(app_module.DB) as connection:
            connection.execute(
                """INSERT INTO resumes
                   (original_filename, stored_filename, display_name,
                    extracted_text, parse_status, is_master)
                   VALUES (?, ?, ?, ?, 'parsed', 1)""",
                ("Master.docx", "master.docx", "Current Resume", resume_text)
            )
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, description, score,
                    decision, salary_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Test Employer", "Michigan",
                    description, 85, "strong_match", "pass"
                )
            )
            job_id = cursor.lastrowid

        response = self.client.get(f"/job/{job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        self.assertIn("Resume fit review", html)
        self.assertIn("Current Resume", html)
        self.assertIn("Employee relations", html)
        self.assertIn("Supported", html)
        self.assertIn("Not evidenced", html)
        self.assertIn(
            "Missing resume evidence does not prove you lack the experience.",
            html,
        )

    def test_resume_fit_review_prompts_for_master_resume_when_none_selected(self):
        with sqlite3.connect(app_module.DB) as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, description, score,
                    decision, salary_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Specialist", "Test Employer", "Michigan",
                    "Employee relations and recruiting.", 80,
                    "strong_match", "pass"
                )
            )
            job_id = cursor.lastrowid

        response = self.client.get(f"/job/{job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("No master resume is selected.", html)
        self.assertIn('href="/resumes"', html)

    def test_description_is_collapsed_by_default_and_preserved(self):
        description = (
            "First description paragraph.\n"
            "Second description paragraph."
        )
        with sqlite3.connect(app_module.DB) as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                (title, company, location, description, score,
                 decision, salary_status)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Specialist", "Test Employer", "Michigan",
                    description, 85, "strong_match", "pass"
                )
            )
            job_id = cursor.lastrowid

        response = self.client.get(f"/job/{job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        marker = '<details class="description-details">'
        self.assertIn(marker, html)
        start = html.index(marker)
        end = html.index("</details>", start)
        details = html[start:end]

        self.assertIn(
            "<summary>Show full job description</summary>", details
        )
        self.assertIn(
            "<pre>First description paragraph.\n"
            "Second description paragraph.</pre>",
            details
        )
        self.assertNotIn("<details open", details)

    def test_job_header_highlights_score_decision_and_key_facts(self):
        with sqlite3.connect(app_module.DB) as connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                (title, company, location, salary, employment_type,
                 score, decision, salary_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Test Employer", "Michigan",
                    "$78,000 to $88,000", "Full-time",
                    85, "strong_match", "pass"
                )
            )
            job_id = cursor.lastrowid

        response = self.client.get(f"/job/{job_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        self.assertIn('class="detail-hero"', html)
        self.assertIn('class="detail-score"', html)
        self.assertIn("85", html)
        self.assertIn("Strong Match", html)
        self.assertIn('class="detail-facts"', html)
        self.assertIn("$78,000 to $88,000", html)
        self.assertIn("Full-time", html)
        self.assertIn(f'action="/job/{job_id}/application"', html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
