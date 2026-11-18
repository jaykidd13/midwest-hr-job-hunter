import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as app_module


class EmployerRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.base_patch = patch.object(app_module, "BASE", self.root)
        self.db_patch = patch.object(
            app_module, "DB", self.root / "jobs.test.db"
        )
        self.base_patch.start()
        self.db_patch.start()

        if app_module.DB.parent != self.root:
            raise AssertionError("Test database is not isolated.")
        app_module.init_db()
        app_module.app.config.update(TESTING=True)
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def write_json(self, name, value):
        (self.root / name).write_text(
            json.dumps(value), encoding="utf-8"
        )

    def read_json(self, name):
        return json.loads(
            (self.root / name).read_text(encoding="utf-8")
        )

    def ajax_post(self, url):
        return self.client.post(
            url,
            headers={"X-Requested-With": "XMLHttpRequest"}
        )

    def test_overdue_discovery_remains_in_queue_after_batch(self):
        old = "2026-10-01T00:00:00"
        targets = [
            {
                "company": f"Employer {i}",
                "status": "research_required",
                "career_discovery_checked_at": old
            }
            for i in range(4)
        ]
        self.write_json("regional_employer_targets.json", {
            "targets": targets
        })

        with patch(
            "career_discovery.discover_career_page",
            return_value={"found": False, "message": "No career page found"}
        ):
            response = self.ajax_post("/regional-employers/research")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["processed"], 3)
        self.assertEqual(result["remaining"], 1)

        saved = self.read_json("regional_employer_targets.json")["targets"]
        self.assertNotEqual(
            saved[0]["career_discovery_checked_at"], old
        )
        self.assertEqual(
            saved[3]["career_discovery_checked_at"], old
        )

    def test_verified_greenhouse_board_is_promoted(self):
        self.write_json("regional_employer_targets.json", {
            "targets": [{
                "company": "Acme",
                "status": "ats_identified",
                "ats_platform": "greenhouse",
                "ats_url": "https://boards.greenhouse.io/acme",
                "board_token": "acme"
            }]
        })
        self.write_json("job_boards.json", [])

        with patch(
            "discovery.verify_board_feed",
            return_value={
                "verified": True,
                "listing_count": 12,
                "endpoint": "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
                "message": "Feed verified"
            }
        ):
            response = self.ajax_post("/regional-employers/verify")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["verified"], 1)
        self.assertEqual(result["promoted"], 1)

        boards = self.read_json("job_boards.json")
        self.assertEqual(len(boards), 1)
        self.assertEqual(boards[0]["platform"], "greenhouse")
        self.assertEqual(boards[0]["token"], "acme")
        self.assertTrue(boards[0]["active"])


    def test_verification_processes_employers_in_three_record_batches(self):
        targets = [{
            "company": f"Employer {i}",
            "status": "ats_identified",
            "ats_platform": "greenhouse",
            "ats_url": f"https://boards.greenhouse.io/company{i}",
            "board_token": f"company{i}"
        } for i in range(4)]

        self.write_json("regional_employer_targets.json", {"targets": targets})
        self.write_json("job_boards.json", [])

        mock_result = {
            "verified": True,
            "listing_count": 5,
            "endpoint": "https://example.com/feed",
            "message": "Verified"
        }

        with patch("discovery.verify_board_feed", return_value=mock_result) as verify:
            first = self.ajax_post("/regional-employers/verify")
            self.assertEqual(first.status_code, 200)
            result1 = first.get_json()

            self.assertEqual(result1["checked"], 3)
            self.assertEqual(result1["promoted"], 3)
            self.assertEqual(result1["offset"], 3)
            self.assertEqual(result1["remaining"], 1)
            self.assertFalse(result1["complete"])
            self.assertEqual(verify.call_count, 3)

            second = self.client.post(
                "/regional-employers/verify",
                data={"offset": "3"},
                headers={"X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(second.status_code, 200)
            result2 = second.get_json()

            self.assertEqual(result2["checked"], 1)
            self.assertEqual(result2["promoted"], 1)
            self.assertEqual(result2["offset"], 4)
            self.assertEqual(result2["remaining"], 0)
            self.assertTrue(result2["complete"])
            self.assertEqual(verify.call_count, 4)

        boards = self.read_json("job_boards.json")
        self.assertEqual(len(boards), 4)


    def test_batch_verification_flash_is_rendered_once(self):
        self.write_json("regional_employer_targets.json", {
            "targets": [{
                "company": "Acme",
                "status": "ats_identified",
                "ats_platform": "greenhouse",
                "ats_url": "https://boards.greenhouse.io/acme",
                "board_token": "acme"
            }]
        })
        self.write_json("job_boards.json", [])

        with patch("discovery.verify_board_feed", return_value={
            "verified": True,
            "listing_count": 5,
            "endpoint": "https://example.com/feed",
            "message": "Verified"
        }):
            response = self.client.post(
                "/regional-employers/verify",
                follow_redirects=True
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_data(as_text=True).count(
                "Batch verification complete:"
            ),
            1
        )


    def test_verification_rejects_mismatched_board_token_and_http_source(self):
        self.write_json("regional_employer_targets.json", {
            "targets": [
                {
                    "company": "Acme",
                    "status": "ats_identified",
                    "ats_platform": "greenhouse",
                    "ats_url": "https://boards.greenhouse.io/acme",
                    "board_token": "different-company"
                },
                {
                    "company": "Example",
                    "status": "ats_identified",
                    "ats_platform": "greenhouse",
                    "ats_url": "http://boards.greenhouse.io/example",
                    "board_token": "example"
                }
            ]
        })
        self.write_json("job_boards.json", [])

        with patch("discovery.verify_board_feed") as verify:
            response = self.ajax_post("/regional-employers/verify")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["checked"], 0)
        self.assertEqual(result["skipped"], 2)
        verify.assert_not_called()
        self.assertEqual(self.read_json("job_boards.json"), [])


    def test_paycor_research_target_is_not_promoted_without_a_verified_feed_adapter(self):
        self.write_json("regional_employer_targets.json", {
            "targets": [
                {
                    "company": "Hansae Mobility USA Manufacturing",
                    "status": "ats_identified",
                    "ats_platform": "Paycor",
                    "ats_url": "https://recruitingbypaycor.com/career/CareerHome.action?clientId=8a7883c694d8dc7001951acee3b0215e",
                    "board_token": "8a7883c694d8dc7001951acee3b0215e"
                }
            ]
        })
        self.write_json("job_boards.json", [])

        with patch("discovery.verify_board_feed") as verify:
            response = self.ajax_post("/regional-employers/verify")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["checked"], 0)
        self.assertEqual(response.get_json()["skipped"], 1)
        verify.assert_not_called()
        self.assertEqual(self.read_json("job_boards.json"), [])


    def test_verified_workday_board_is_promoted_with_site_identifiers(self):
        self.write_json("regional_employer_targets.json", {
            "targets": [{
                "company": "Meijer",
                "status": "ats_identified",
                "ats_platform": "Workday",
                "ats_url": "https://meijer.wd5.myworkdayjobs.com/Meijer_Stores_Hourly",
                "board_token": "meijer"
            }]
        })
        self.write_json("job_boards.json", [])

        with patch("discovery.fetch_json", return_value={
            "total": 37,
            "jobPostings": [{
                "title": "HR Generalist",
                "externalPath": "/job/Michigan/HR-Generalist_R123",
                "locationsText": "Grand Rapids, MI"
            }]
        }) as fetch:
            response = self.ajax_post("/regional-employers/verify")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["verified"], 1)
        self.assertEqual(result["promoted"], 1)
        request = fetch.call_args
        self.assertIn(
            "/wday/cxs/meijer/Meijer_Stores_Hourly/jobs",
            request.args[0]
        )
        board = self.read_json("job_boards.json")[0]
        self.assertEqual(board["platform"], "workday")
        self.assertEqual(board["tenant"], "meijer")
        self.assertEqual(board["host"], "meijer.wd5.myworkdayjobs.com")
        self.assertEqual(board["site"], "Meijer_Stores_Hourly")
        self.assertEqual(board["locale"], "en-US")
        self.assertTrue(board["active"])

    def test_workday_feed_with_zero_jobs_is_verified_but_not_activated(self):
        self.write_json("regional_employer_targets.json", {
            "targets": [{
                "company": "Meijer",
                "status": "ats_identified",
                "ats_platform": "Workday",
                "ats_url": "https://meijer.wd5.myworkdayjobs.com/Meijer_Stores_Hourly",
                "board_token": "meijer"
            }]
        })
        self.write_json("job_boards.json", [])

        with patch("discovery.fetch_json", return_value={
            "total": 0, "jobPostings": []
        }):
            response = self.ajax_post("/regional-employers/verify")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["verified"], 1)
        self.assertEqual(result["promoted"], 0)
        self.assertEqual(self.read_json("job_boards.json"), [])
        target = self.read_json("regional_employer_targets.json")["targets"][0]
        self.assertEqual(target["status"], "feed_verified")

if __name__ == "__main__":
    unittest.main(verbosity=2)
