import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class ExpansionIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = Path(self.temporary.name) / "expansion_test.db"
        self.database_patch = patch.object(app_module, "DB", self.database)
        self.database_patch.start()
        self.addCleanup(self.database_patch.stop)
        old_testing = app_module.app.config.get("TESTING", False)
        self.addCleanup(app_module.app.config.update, TESTING=old_testing)
        app_module.app.config.update(TESTING=True)
        app_module.init_db()
        self.client = app_module.app.test_client()

    def valid_project(self):
        return {
            "company": "Acme Manufacturing",
            "parent_company": "Acme Group",
            "operating_name": "Acme Michigan",
            "project_name": "West Michigan production expansion",
            "location": "Grand Rapids, MI",
            "project_type": "Facility expansion",
            "lifecycle_stage": "announced",
            "announcement_date": "2026-10-01",
            "construction_start_date": "2027-01-15",
            "opening_date": "2027-10-01",
            "hiring_start_date": "2027-05-01",
            "investment_amount": "125.5",
            "projected_jobs": "180",
            "evidence_url": "https://example.com/announcement",
            "evidence_published_at": "2026-10-01",
            "confidence": "high",
            "workforce_implications": "Potential production and support hiring.",
            "supplier_implications": "Potential local supplier demand.",
            "career_url": "https://example.com/careers",
            "ats_info": "Not yet verified",
            "hr_hiring_signals": "No posting confirmed.",
            "likely_hiring_window": "Unverified estimate: 2027",
            "relocation_evidence": "Not stated",
        }

    def test_expansion_route_and_separate_pipeline_page(self):
        self.assertIn(
            "expansion_intelligence", app_module.app.view_functions,
            "EXPANSION_INTELLIGENCE_ROUTE_MISSING",
        )
        response = self.client.get("/expansion-intelligence")
        self.assertEqual(response.status_code, 200, "EXPANSION_INTELLIGENCE_PAGE_MISSING")
        body = response.get_data(as_text=True)
        self.assertIn("Expansion Intelligence", body)
        self.assertIn("An expansion announcement is not a job opening.", body)
        self.assertIn('name="evidence_url"', body)

    def test_schema_and_project_capture_are_separate_from_jobs(self):
        with app_module.db() as connection:
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(expansion_projects)")
            }
        self.assertIn("evidence_url", columns, "EXPANSION_PROJECT_SCHEMA_MISSING")
        self.assertIn("lifecycle_stage", columns, "EXPANSION_LIFECYCLE_SCHEMA_MISSING")
        response = self.client.post(
            "/expansion-intelligence", data=self.valid_project(), follow_redirects=False
        )
        self.assertEqual(response.status_code, 302, "EXPANSION_PROJECT_CAPTURE_MISSING")
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT * FROM expansion_projects WHERE company=?",
                ("Acme Manufacturing",),
            ).fetchone()
            job_count = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        self.assertIsNotNone(project, "EXPANSION_PROJECT_NOT_PERSISTED")
        self.assertEqual(project["projected_jobs"], 180)
        self.assertEqual(project["confidence"], "high")
        self.assertEqual(job_count, 0, "EXPANSION_PROJECT_MUST_NOT_CREATE_JOB")

    def test_evidence_and_career_urls_require_https(self):
        data = self.valid_project()
        data["evidence_url"] = "http://example.com/announcement"
        response = self.client.post("/expansion-intelligence", data=data)
        self.assertEqual(response.status_code, 400, "EXPANSION_EVIDENCE_HTTPS_NOT_ENFORCED")
        data = self.valid_project()
        data["career_url"] = "http://example.com/careers"
        response = self.client.post("/expansion-intelligence", data=data)
        self.assertEqual(response.status_code, 400, "EXPANSION_CAREER_HTTPS_NOT_ENFORCED")

    def test_negative_project_counts_and_invalid_dates_are_rejected(self):
        data = self.valid_project()
        data["projected_jobs"] = "-1"
        response = self.client.post("/expansion-intelligence", data=data)
        self.assertEqual(response.status_code, 400, "EXPANSION_NEGATIVE_JOBS_REJECTED")
        data = self.valid_project()
        data["announcement_date"] = "not-a-date"
        response = self.client.post("/expansion-intelligence", data=data)
        self.assertEqual(response.status_code, 400, "EXPANSION_DATE_VALIDATION_MISSING")

    def test_lifecycle_stage_updates_and_invalid_stages_are_rejected(self):
        response = self.client.post(
            "/expansion-intelligence", data=self.valid_project(), follow_redirects=False
        )
        self.assertEqual(response.status_code, 302, "EXPANSION_STAGE_SETUP_MISSING")
        with app_module.db() as connection:
            project_id = connection.execute(
                "SELECT id FROM expansion_projects"
            ).fetchone()["id"]
        changed = self.client.post(
            "/expansion-intelligence",
            data={"action": "update_stage", "project_id": str(project_id),
                  "lifecycle_stage": "construction"},
        )
        self.assertEqual(changed.status_code, 302, "EXPANSION_STAGE_UPDATE_MISSING")
        with app_module.db() as connection:
            stage = connection.execute(
                "SELECT lifecycle_stage FROM expansion_projects WHERE id=?",
                (project_id,),
            ).fetchone()["lifecycle_stage"]
        self.assertEqual(stage, "construction")
        invalid = self.client.post(
            "/expansion-intelligence",
            data={"action": "update_stage", "project_id": str(project_id),
                  "lifecycle_stage": "imaginary_stage"},
        )
        self.assertEqual(invalid.status_code, 400, "EXPANSION_INVALID_STAGE_ACCEPTED")


if __name__ == "__main__":
    unittest.main()
