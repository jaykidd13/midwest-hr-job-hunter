import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class GeminiEvidenceReviewTests(unittest.TestCase):
    def test_gemini_evidence_review_is_private_verifiable_and_non_destructive(self):
        self.assertTrue(
            callable(getattr(app_module, "request_gemini_job_evidence", None))
            and "analyze_job_with_gemini" in app_module.app.view_functions,
            "GEMINI_EVIDENCE_REVIEW_MISSING",
        )

        analysis = {
            "role_summary": "An HR Generalist supporting employee relations and recruiting.",
            "hr_responsibilities": ["Manage employee relations and recruiting."],
            "experience_requirements": ["Three years of HR experience."],
            "compensation": {
                "status": "explicit",
                "quote": "Salary range: $75,000 to $90,000.",
                "interpretation": "The listing states a salary range.",
            },
            "relocation": {
                "status": "explicit_no",
                "quote": "No relocation assistance is available.",
                "interpretation": "The posting explicitly excludes relocation assistance.",
            },
            "visa_sponsorship": {
                "status": "explicit_no",
                "quote": "We do not provide visa sponsorship.",
                "interpretation": "The posting explicitly denies sponsorship.",
            },
            "work_arrangement": {
                "status": "onsite",
                "quote": "This is an onsite role.",
                "interpretation": "The listing specifies onsite work.",
            },
            "cautions": ["Confirm the reporting structure."],
        }
        api_payload = {"output_text": json.dumps(analysis)}
        description = (
            "The HR Generalist will manage employee relations and recruiting. "
            "Salary range: $75,000 to $90,000. This is an onsite role. "
            "No relocation assistance is available. "
            "We do not provide visa sponsorship."
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_db = Path(temp_dir) / "gemini_test.db"
            with patch.object(app_module, "DB", temp_db):
                old_testing = app_module.app.config.get("TESTING", False)
                app_module.app.config.update(TESTING=True)
                try:
                    app_module.init_db()
                    with app_module.db() as conn:
                        cursor = conn.execute(
                            """INSERT INTO jobs
                               (title, company, location, salary, employment_type,
                                source, url, description, score, decision,
                                salary_status, reasons, gaps, application_notes)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                "HR Generalist", "Acme Manufacturing", "Ann Arbor, MI",
                                "$75,000 to $90,000", "Full Time", "Test",
                                "https://example.com/job/1", description, 82,
                                "Strong Match", "employer_confirmed", "[]", "[]",
                                "PRIVATE APPLICATION NOTE MUST NEVER LEAVE THE DEVICE",
                            ),
                        )
                        job_id = cursor.lastrowid

                    client = app_module.app.test_client()
                    with patch.dict(os.environ, {
                        "GEMINI_API_KEY": "test-key",
                        "GEMINI_MODEL": "gemini-test-model",
                    }), patch.object(
                        app_module,
                        "urlopen",
                        return_value=io.BytesIO(
                            json.dumps(api_payload).encode("utf-8")
                        ),
                    ) as api_call:
                        response = client.post(
                            f"/job/{job_id}/analyze-gemini"
                        )

                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(api_call.call_count, 1)
                    request_object = api_call.call_args.args[0]
                    request_body = json.loads(request_object.data.decode("utf-8"))
                    self.assertEqual(request_object.full_url,
                                     "https://generativelanguage.googleapis.com/v1beta/interactions")
                    self.assertEqual(request_object.get_header("X-goog-api-key"), "test-key")
                    self.assertFalse(request_body["store"])
                    self.assertEqual(request_body["model"], "gemini-test-model")
                    self.assertIn("response_format", request_body)
                    self.assertNotIn(
                        "PRIVATE APPLICATION NOTE",
                        request_body["input"],
                        "GEMINI_PRIVATE_NOTES_SENT",
                    )

                    with app_module.db() as conn:
                        saved = conn.execute(
                            "SELECT model, source_sha256, result_json FROM job_ai_reviews WHERE job_id=?",
                            (job_id,),
                        ).fetchone()
                        unchanged = conn.execute(
                            "SELECT score, decision, salary_status, application_notes FROM jobs WHERE id=?",
                            (job_id,),
                        ).fetchone()
                    self.assertIsNotNone(saved)
                    self.assertEqual(saved["model"], "gemini-test-model")
                    self.assertEqual(len(saved["source_sha256"]), 64)
                    self.assertEqual(unchanged["score"], 82)
                    self.assertEqual(unchanged["decision"], "Strong Match")
                    self.assertEqual(unchanged["salary_status"], "employer_confirmed")
                    self.assertIn("PRIVATE APPLICATION NOTE", unchanged["application_notes"])

                    detail = client.get(f"/job/{job_id}")
                    self.assertEqual(detail.status_code, 200)
                    self.assertIn("AI job evidence review", detail.get_data(as_text=True))
                    self.assertIn("The listing states a salary range.", detail.get_data(as_text=True))

                    with app_module.db() as conn:
                        conn.execute(
                            "UPDATE jobs SET description=? WHERE id=?",
                            (description + " Updated posting text.", job_id),
                        )
                    stale_detail = client.get(f"/job/{job_id}")
                    stale_body = stale_detail.get_data(as_text=True)
                    self.assertIn("Previous review is out of date", stale_body)
                    self.assertNotIn("The listing states a salary range.", stale_body)
                finally:
                    app_module.app.config.update(TESTING=old_testing)


if __name__ == "__main__":
    unittest.main()
