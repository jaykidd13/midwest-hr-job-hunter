import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import app as app_module
import discovery


class AdzunaIntegrationTests(unittest.TestCase):
    def test_adzuna_search_import_and_attribution(self):
        self.assertTrue(
            callable(getattr(discovery, "search_adzuna", None))
            and callable(getattr(app_module, "search_adzuna", None))
            and "run_adzuna_discovery" in app_module.app.view_functions,
            "ADZUNA_INTEGRATION_MISSING",
        )

        with patch.dict(os.environ, {
            "ADZUNA_APP_ID": "",
            "ADZUNA_APP_KEY": "",
        }):
            with self.assertRaisesRegex(RuntimeError, "ADZUNA_APP_ID"):
                discovery.search_adzuna("HR Generalist", "Michigan")

        payload = {
            "count": 124,
            "results": [{
                "id": "adzuna-123",
                "title": "HR Generalist",
                "company": {"display_name": "Acme Manufacturing"},
                "location": {"display_name": "Ann Arbor, MI"},
                "description": "Manage recruiting and employee relations.",
                "redirect_url": "https://www.adzuna.com/details/123",
                "created": "2026-11-10T10:00:00Z",
                "contract_type": "permanent",
                "contract_time": "full_time",
                "salary_min": 75000,
                "salary_max": 90000,
                "salary_is_predicted": True,
            }],
        }
        with patch.dict(os.environ, {
            "ADZUNA_APP_ID": "test-app-id",
            "ADZUNA_APP_KEY": "test-app-key",
            "ADZUNA_COUNTRY": "us",
        }), patch("discovery.fetch_json", return_value=payload) as fetch:
            result = discovery.search_adzuna(
                "HR Generalist", "Ann Arbor", page=2, results_per_page=50
            )

        self.assertEqual(result["count"], 124)
        self.assertEqual(result["page"], 2)
        self.assertEqual(len(result["jobs"]), 1)
        job = result["jobs"][0]
        self.assertEqual(job["title"], "HR Generalist")
        self.assertEqual(job["company"], "Acme Manufacturing")
        self.assertEqual(job["source"], "Adzuna")
        self.assertEqual(job["source_type"], "Job board API")
        self.assertEqual(job["salary"], "")
        self.assertEqual(job["posted_date"], "2026-11-10")

        called_url = fetch.call_args.args[0]
        parsed = urlparse(called_url)
        self.assertEqual(
            parsed.path, "/v1/api/jobs/us/search/2"
        )
        params = parse_qs(parsed.query)
        self.assertEqual(params["app_id"], ["test-app-id"])
        self.assertEqual(params["app_key"], ["test-app-key"])
        self.assertEqual(params["what"], ["HR Generalist"])
        self.assertEqual(params["where"], ["Ann Arbor"])
        self.assertEqual(params["results_per_page"], ["50"])
        self.assertEqual(params["sort_by"], ["date"])

        temp = tempfile.TemporaryDirectory()
        patches = [
            patch.object(app_module, "BASE", Path(temp.name)),
            patch.object(app_module, "DB", Path(temp.name) / "test_jobs.db"),
            patch.object(app_module, "load_boards", return_value=[]),
        ]
        old_testing = app_module.app.config.get("TESTING", False)
        for item in patches:
            item.start()
        try:
            app_module.app.config.update(TESTING=True)
            app_module.init_db()
            client = app_module.app.test_client()
            route_result = {
                "count": 2,
                "page": 1,
                "results_per_page": 50,
                "jobs": [
                    {
                        "title": "HR Generalist",
                        "company": "Acme Manufacturing",
                        "location": "Ann Arbor, MI",
                        "salary": "",
                        "employment_type": "Permanent, Full Time",
                        "source": "Adzuna",
                        "source_type": "Job board API",
                        "url": "https://www.adzuna.com/details/123",
                        "description": "HR Generalist recruiting and employee relations.",
                        "posted_date": "2026-11-10",
                    },
                    {
                        "title": "Warehouse Supervisor",
                        "company": "Other Employer",
                        "location": "Michigan",
                        "salary": "",
                        "employment_type": "Permanent, Full Time",
                        "source": "Adzuna",
                        "source_type": "Job board API",
                        "url": "https://www.adzuna.com/details/456",
                        "description": "Warehouse operations and inventory.",
                        "posted_date": "2026-11-10",
                    },
                ],
            }
            with patch.object(
                app_module, "search_adzuna", return_value=route_result
            ):
                response = client.post(
                    "/discover/adzuna",
                    data={
                        "what": "Human Resources",
                        "where": "Michigan",
                        "page": "1",
                    },
                )
            self.assertEqual(response.status_code, 302)
            self.assertIn("#employer-discovery", response.headers["Location"])

            with app_module.db() as conn:
                rows = conn.execute(
                    "SELECT title, source, source_type FROM jobs"
                ).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "HR Generalist")
            self.assertEqual(rows[0]["source"], "Adzuna")
            self.assertEqual(rows[0]["source_type"], "Job board API")

            dashboard = client.get("/")
            self.assertEqual(dashboard.status_code, 200)
            body = dashboard.get_data(as_text=True)
            self.assertIn('href="https://www.adzuna.com/"', body)
            self.assertIn("Adzuna job listing source", body)
            self.assertIn("New HR jobs saved: 1", body)
        finally:
            for item in reversed(patches):
                item.stop()
            app_module.app.config.update(TESTING=old_testing)
            temp.cleanup()


if __name__ == "__main__":
    unittest.main()
