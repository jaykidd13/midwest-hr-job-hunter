import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class HRResourcesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base_patch = patch.object(app_module, "BASE", Path(self.temp.name))
        self.db_patch = patch.object(
            app_module, "DB", Path(self.temp.name) / "test_jobs.db"
        )
        self.base_patch.start()
        self.db_patch.start()
        app_module.app.config.update(TESTING=True)
        app_module.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def test_hr_resource_schema_is_additive_and_repeatable(self):
        with app_module.db() as conn:
            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
        self.assertIn(
            "hr_resources", tables,
            "HR_RESOURCE_SCHEMA_MISSING"
        )

        with app_module.db() as conn:
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(hr_resources)")
            }
        self.assertTrue(
            {"name", "resource_type", "region", "url",
             "verification_status", "verification_evidence",
             "verified_at", "created_at", "updated_at"}.issubset(columns),
            "HR_RESOURCE_COLUMNS_MISSING"
        )

        with app_module.db() as conn:
            conn.execute(
                """INSERT INTO jobs (title, company, location, url)
                   VALUES (?, ?, ?, ?)""",
                ("Preserved test job", "Test Employer", "Michigan",
                 "https://example.org/job")
            )

        app_module.init_db()
        with app_module.db() as conn:
            job = conn.execute(
                "SELECT title FROM jobs WHERE company=?",
                ("Test Employer",)
            ).fetchone()
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM hr_resources"
            ).fetchone()["n"]
        self.assertIsNotNone(job, "HR_RESOURCE_MIGRATION_DAMAGED_EXISTING_DATA")
        self.assertGreaterEqual(count, 18, "HR_RESOURCE_SEEDS_MISSING")
        with app_module.db() as conn:
            categories = {
                row["resource_type"]
                for row in conn.execute(
                    "SELECT DISTINCT resource_type FROM hr_resources"
                )
            }
            names = {
                row["name"]
                for row in conn.execute("SELECT name FROM hr_resources")
            }
        self.assertTrue(
            {
                "Employment Law & Compliance",
                "HR Knowledge & Research",
                "Compensation & Workforce Data",
                "Education & Training",
                "HR Job Board",
            }.issubset(categories),
            "HR_RESOURCE_CATEGORIES_INCOMPLETE"
        )
        self.assertTrue(
            {
                "Greater Ann Arbor SHRM",
                "Greater Grand Rapids Association for HR Management",
                "SHRM Greater Lansing",
                "SHRM Livingston County",
                "SHRM Kalamazoo",
                "U.S. Department of Labor Wage and Hour Division",
                "Equal Employment Opportunity Commission",
                "U.S. Bureau of Labor Statistics Occupational Employment and Wage Statistics",
            }.issubset(names),
            "HR_RESOURCE_CORE_DIRECTORY_INCOMPLETE"
        )

    def test_hr_resource_seeds_exist(self):
        with app_module.db() as conn:
            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "hr_resources" not in tables:
                self.fail("HR_RESOURCE_SEEDS_MISSING")
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM hr_resources"
            ).fetchone()["n"]
        self.assertGreaterEqual(count, 6, "HR_RESOURCE_SEEDS_MISSING")

    def test_hr_resource_route_exists_and_renders_directory(self):
        response = self.client.get("/hr-resources")
        self.assertEqual(
            response.status_code, 200,
            "HR_RESOURCE_ROUTE_MISSING"
        )
        body = response.get_data(as_text=True)
        self.assertIn("HR Professional Resources", body)
        self.assertIn("SHRM", body, "HR_RESOURCE_DIRECTORY_RENDER_MISSING")

    def test_category_filter_returns_only_matching_resources(self):
        response = self.client.get(
            "/hr-resources?type=Employment+Law+%26+Compliance"
        )
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("U.S. Department of Labor Wage and Hour Division", body)
        self.assertNotIn("Greater Ann Arbor SHRM", body)

    def test_create_edit_search_and_url_validation(self):
        response = self.client.post(
            "/hr-resources",
            data={
                "name": "Test HR Association",
                "resource_type": "Professional Association",
                "region": "Michigan",
                "url": "https://example.org/hr-association",
                "verification_status": "verified",
                "verification_evidence": "Official organization page checked.",
                "description": "A test professional association."
            }
        )
        self.assertEqual(
            response.status_code, 302,
            "HR_RESOURCE_CREATE_MISSING"
        )

        with app_module.db() as conn:
            item = conn.execute(
                "SELECT * FROM hr_resources WHERE name=?",
                ("Test HR Association",)
            ).fetchone()
        self.assertIsNotNone(item, "HR_RESOURCE_CREATE_NOT_PERSISTED")
        resource_id = item["id"]
        self.assertIsNotNone(item["verified_at"])

        response = self.client.get("/hr-resources?q=Test+HR+Association")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Test HR Association", response.get_data(as_text=True))

        response = self.client.post(
            "/hr-resources",
            data={
                "resource_id": str(resource_id),
                "name": "Updated HR Association",
                "resource_type": "Professional Association",
                "region": "Southeast Michigan",
                "url": "https://example.org/hr-association",
                "verification_status": "verified",
                "verification_evidence": "Official page rechecked.",
                "description": "Updated description."
            }
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as conn:
            updated = conn.execute(
                "SELECT name, region FROM hr_resources WHERE id=?",
                (resource_id,)
            ).fetchone()
        self.assertEqual(updated["name"], "Updated HR Association")
        self.assertEqual(updated["region"], "Southeast Michigan")

        response = self.client.post(
            "/hr-resources",
            data={
                "name": "Unsafe URL",
                "resource_type": "Professional Association",
                "url": "javascript:alert(1)",
                "verification_status": "unverified"
            }
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as conn:
            unsafe = conn.execute(
                "SELECT COUNT(*) AS n FROM hr_resources WHERE name=?",
                ("Unsafe URL",)
            ).fetchone()["n"]
        self.assertEqual(unsafe, 0, "HR_RESOURCE_UNSAFE_URL_ACCEPTED")

        response = self.client.post(
            "/hr-resources",
            data={
                "name": "Unsubstantiated Verification",
                "resource_type": "Professional Association",
                "url": "https://example.org/unsubstantiated",
                "verification_status": "verified",
                "verification_evidence": ""
            }
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as conn:
            unsubstantiated = conn.execute(
                "SELECT COUNT(*) AS n FROM hr_resources WHERE name=?",
                ("Unsubstantiated Verification",)
            ).fetchone()["n"]
        self.assertEqual(
            unsubstantiated, 0,
            "HR_RESOURCE_VERIFICATION_WITHOUT_EVIDENCE_ACCEPTED"
        )


if __name__ == "__main__":
    unittest.main()
