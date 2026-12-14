import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import discovery


class WorkdayDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.board = {
            "company": "Meijer",
            "platform": "workday",
            "token": "meijer",
            "tenant": "meijer",
            "host": "meijer.wd5.myworkdayjobs.com",
            "data_center": "wd5",
            "site": "Meijer_Stores_Hourly",
            "locale": "en-US",
        }

    def posting(self, number):
        return {
            "title": "HR Generalist " + str(number),
            "externalPath": "/job/Michigan/HR-Generalist_R" + str(number),
            "locationsText": "Grand Rapids, MI",
            "postedOn": "Posted 2 Days Ago",
        }

    def test_fetch_uses_workday_post_endpoint_and_paginates_at_twenty(self):
        first = [self.posting(i) for i in range(20)]
        second = [self.posting(i) for i in range(20, 25)]
        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", side_effect=[
                {"total": 25, "jobPostings": first},
                {"total": 0, "jobPostings": second},
                *([{"total": 0, "jobPostings": []}] * 6),
            ]) as fetch:
                jobs = discovery.fetch_workday(self.board)

        self.assertEqual(len(jobs), 25)
        self.assertEqual(fetch.call_count, 8)
        self.assertEqual(
            [call.kwargs["payload"]["searchText"] for call in fetch.call_args_list],
            ["", "", "human resources", "employee relations",
             "talent acquisition", "recruiter", "payroll", "benefits"],
        )
        endpoint = "https://meijer.wd5.myworkdayjobs.com/wday/cxs/meijer/Meijer_Stores_Hourly/jobs"
        self.assertEqual(fetch.call_args_list[0].args[0], endpoint)
        self.assertEqual(fetch.call_args_list[0].kwargs["payload"]["limit"], 20)
        self.assertEqual(fetch.call_args_list[0].kwargs["payload"]["offset"], 0)
        self.assertEqual(fetch.call_args_list[1].kwargs["payload"]["offset"], 20)
        self.assertEqual(
            jobs[0]["url"],
            "https://meijer.wd5.myworkdayjobs.com/en-US/Meijer_Stores_Hourly/job/Michigan/HR-Generalist_R0",
        )
        self.assertEqual(jobs[0]["posted_date"], "")
        self.assertEqual(jobs[0]["posted_label"], "Posted 2 Days Ago")

    def test_fetch_caps_scan_at_two_hundred_results(self):
        def fake_fetch(_url, payload):
            query = payload["searchText"] or "general"
            offset = payload["offset"]
            page = [
                self.posting(query.replace(" ", "_") + "_" + str(offset + i))
                for i in range(20)
            ]
            return {"total": 10000, "jobPostings": page}

        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", side_effect=fake_fetch) as fetch:
                jobs = discovery.fetch_workday(self.board)
        self.assertEqual(len(jobs), 440)
        self.assertEqual(fetch.call_count, 22)
        self.assertEqual(fetch.call_args_list[9].kwargs["payload"]["offset"], 180)
        self.assertEqual(fetch.call_args_list[-1].kwargs["payload"]["offset"], 20)

    def test_fetch_skips_external_paths_that_could_escape_the_board(self):
        page = [
            self.posting(1),
            {"title": "External", "externalPath": "//attacker.example/jobs"},
            {"title": "Traversal", "externalPath": "/../attacker/jobs"},
            {"title": "Absolute", "externalPath": "https://attacker.example/jobs"},
            {"title": "Missing path"},
        ]
        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", return_value={
                "total": 5, "jobPostings": page
            }):
                jobs = discovery.fetch_workday(self.board)
        self.assertEqual([job["title"] for job in jobs], ["HR Generalist 1"])

    def test_targeted_queries_expand_coverage_and_deduplicate_postings(self):
        shared = self.posting(1)
        targeted_only = {
            "title": "Senior Employee Relations Specialist",
            "externalPath": "/job/Grand-Rapids-MI/Employee-Relations_R99",
        }
        responses = [
            {"total": 1, "jobPostings": [shared]},
            {"total": 1, "jobPostings": [shared]},
            {"total": 1, "jobPostings": [targeted_only]},
            {"total": 0, "jobPostings": []},
            {"total": 0, "jobPostings": []},
            {"total": 0, "jobPostings": []},
            {"total": 0, "jobPostings": []},
        ]
        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", side_effect=responses) as fetch:
                jobs = discovery.fetch_workday(self.board)
        self.assertEqual(len(jobs), 2)
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual(
            [call.kwargs["payload"]["searchText"] for call in fetch.call_args_list],
            ["", "human resources", "employee relations", "talent acquisition",
             "recruiter", "payroll", "benefits"],
        )

    def test_targeted_query_result_budget_is_bounded(self):
        page = [self.posting(i) for i in range(20)]
        responses = [{"total": 10000, "jobPostings": page}] * 10
        responses += [{"total": 10000, "jobPostings": page}] * 12
        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", side_effect=responses) as fetch:
                jobs = discovery.fetch_workday(self.board)
        self.assertLessEqual(len(jobs), 440)
        self.assertLessEqual(fetch.call_count, 22)

    def test_excluded_operational_titles_override_hr_keyword(self):
        self.assertFalse(discovery.is_relevant_job({
            "title": "HR Warehouse Coordinator",
            "description": "Human resources support",
        }))
        self.assertFalse(discovery.is_relevant_job({
            "title": "HR Production Supervisor",
            "description": "Human resources support",
        }))

    def test_location_falls_back_to_city_state_in_external_path(self):
        page = [
            {
                "title": "Senior Employee Relations Specialist",
                "externalPath": "/job/Grand-Rapids-MI/Employee-Relations_R1",
            },
            {
                "title": "Payroll Coordinator",
                "externalPath": "/job/Southfield-MI/Payroll-Coordinator_R2",
            },
            {
                "title": "Remote HR Partner",
                "externalPath": "/job/United-States/Remote-HR-Partner_R3",
            },
        ]
        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", return_value={
                "total": 3, "jobPostings": page
            }):
                jobs = discovery.fetch_workday(self.board)
        self.assertEqual(
            [job["location"] for job in jobs],
            ["Grand Rapids, MI", "Southfield, MI", ""],
        )

    def test_explicit_workday_location_takes_precedence_over_path(self):
        page = [{
            "title": "HR Generalist",
            "externalPath": "/job/Grand-Rapids-MI/HR-Generalist_R4",
            "locationsText": "Hybrid, Michigan",
        }]
        with patch("discovery.is_relevant_job", return_value=False):
            with patch("discovery.fetch_json", return_value={
                "total": 1, "jobPostings": page
            }):
                jobs = discovery.fetch_workday(self.board)
        self.assertEqual(jobs[0]["location"], "Hybrid, Michigan")

    def test_likely_hr_posting_fetches_detail_and_uses_real_start_date(self):
        summary = {"total": 1, "jobPostings": [self.posting(9)]}
        detail = {"jobPostingInfo": {
            "jobDescription": "<p>Employee relations and leave administration.</p>",
            "startDate": "2026-11-14T00:00:00-05:00",
            "timeType": "Full time",
            "location": "Lansing, MI",
        }}
        with patch("discovery.fetch_json", side_effect=[
            summary, *([{"total": 0, "jobPostings": []}] * 6), detail
        ]) as fetch:
            jobs = discovery.fetch_workday(self.board)
        self.assertEqual(fetch.call_count, 8)
        self.assertIn("/wday/cxs/meijer/Meijer_Stores_Hourly/job/Michigan/HR-Generalist_R9", fetch.call_args_list[-1].args[0])
        self.assertEqual(jobs[0]["description"], "Employee relations and leave administration.")
        self.assertEqual(jobs[0]["posted_date"], "2026-11-14")
        self.assertEqual(jobs[0]["employment_type"], "Full time")
        self.assertEqual(jobs[0]["location"], "Lansing, MI")
        self.assertNotIn("_workday_external_path", jobs[0])

    def test_rejects_host_tenant_mismatch(self):
        invalid = dict(self.board, host="other.wd5.myworkdayjobs.com")
        with self.assertRaisesRegex(ValueError, "does not match"):
            discovery.fetch_workday(invalid)

    def test_rejects_invalid_site_before_network_access(self):
        invalid = dict(self.board, site="../External")
        with patch("discovery.fetch_json") as fetch:
            with self.assertRaisesRegex(ValueError, "site identifier"):
                discovery.fetch_workday(invalid)
        fetch.assert_not_called()

    def test_verification_uses_one_bounded_post_and_reports_total(self):
        with patch("discovery.fetch_json", return_value={
            "total": 43, "jobPostings": [self.posting(1)]
        }) as fetch:
            result = discovery.verify_board_feed(self.board)
        self.assertTrue(result["verified"])
        self.assertEqual(result["listing_count"], 43)
        self.assertEqual(result["sample_count"], 1)
        self.assertIn("/wday/cxs/meijer/Meijer_Stores_Hourly/jobs", result["endpoint"])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(fetch.call_args.kwargs["payload"]["limit"], 20)

    def test_verification_rejects_malformed_response(self):
        with patch("discovery.fetch_json", return_value={"total": 10}):
            result = discovery.verify_board_feed(self.board)
        self.assertFalse(result["verified"])
        self.assertIn("jobPostings", result["message"])

    def test_fetch_json_sends_json_post_when_payload_is_supplied(self):
        class FakeInfo:
            def get(self, key, default=None):
                return default
            def get_content_charset(self, default="utf-8"):
                return default

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def info(self):
                return FakeInfo()
            def read(self, limit=-1):
                return b'{"total": 0, "jobPostings": []}'

        payload = {
            "appliedFacets": {},
            "limit": 20,
            "offset": 0,
            "searchText": "",
        }
        with patch("discovery.urlopen", return_value=FakeResponse()) as opener:
            result = discovery.fetch_json("https://example.wd5.myworkdayjobs.com/wday/cxs/example/External/jobs", payload=payload)
        request = opener.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data.decode("utf-8")), payload)
        self.assertEqual(result["total"], 0)


    def test_scan_boards_contains_unknown_charset_error_and_continues(self):
        boards = [
            {"company": "Bad Charset", "platform": "pinpoint", "token": "bad"},
            {"company": "Healthy Board", "platform": "greenhouse", "token": "good"},
        ]
        with patch("discovery.load_boards", return_value=boards):
            with patch("discovery.fetch_board", side_effect=[
                LookupError("unknown encoding: x-not-a-real-charset"),
                [{"title": "HR Generalist", "company": "Healthy Board"}],
            ]):
                result = discovery.scan_boards()
        self.assertEqual(result["boards_checked"], 2)
        self.assertEqual(result["listings_found"], 1)
        self.assertEqual([item["status"] for item in result["board_results"]],
                         ["error", "success"])
        self.assertIn("unknown encoding", result["board_results"][0]["error"])


    def test_fetch_json_uses_optional_opener_without_changing_default(self):
        class FakeInfo:
            def get(self, key, default=None):
                return default
            def get_content_charset(self, default="utf-8"):
                return default

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def info(self):
                return FakeInfo()
            def read(self, limit=-1):
                return b'{"ok": true}'

        class FakeOpener:
            def __init__(self):
                self.calls = []
            def open(self, request, timeout):
                self.calls.append((request, timeout))
                return FakeResponse()

        opener = FakeOpener()
        with patch("discovery.urlopen") as default_urlopen:
            result = discovery.fetch_json("https://example.com/feed.json", opener=opener)
        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(opener.calls), 1)
        self.assertEqual(opener.calls[0][1], discovery.TIMEOUT_SECONDS)
        default_urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
