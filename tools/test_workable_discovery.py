import unittest
from unittest.mock import patch

import discovery


class WorkableBoardCatalogTests(unittest.TestCase):
    def test_advisacare_board_is_loaded_by_the_discovery_catalog(self):
        boards = discovery.load_boards()
        matches = [
            board for board in boards
            if board.get("platform") == "workable"
            and board.get("token") == "advisacare-2"
        ]
        self.assertEqual(len(matches), 1)
        self.assertTrue(matches[0]["active"])

    def test_advisacare_public_workable_board_is_active_and_unique(self):
        from pathlib import Path
        import json

        catalog = json.loads(
            (Path(__file__).resolve().parents[1] / "job_boards.json").read_text(
                encoding="utf-8"
            )
        )
        matches = [
            board for board in catalog
            if board.get("platform") == "workable"
            and board.get("token") == "advisacare-2"
        ]

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["company"], "AdvisaCare")
        self.assertIs(matches[0]["active"], True)


class WorkableDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.board = {
            "company": "Example Manufacturing",
            "platform": "workable",
            "token": "example-manufacturing",
        }

    def test_fetch_maps_posting_fields_and_exact_publication_timestamp(self):
        payload = {
            "jobs": [{
                "title": "HR Generalist",
                "shortcode": "HRG-123",
                "employment_type": "Full-time",
                "department": "People",
                "published_on": "2026-12-14T09:30:00Z",
                "city": "Lansing",
                "state": "MI",
                "country": "US",
                "description": "<p>Employee <strong>relations</strong>.</p>",
            }]
        }
        with patch("discovery.fetch_json", return_value=payload) as fetch:
            jobs = discovery.fetch_workable(self.board)

        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(
            fetch.call_args.args[0],
            "https://apply.workable.com/api/v1/widget/accounts/"
            "example-manufacturing?details=true",
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "HR Generalist")
        self.assertEqual(jobs[0]["location"], "Lansing, MI, US")
        self.assertEqual(jobs[0]["employment_type"], "Full-time")
        self.assertEqual(
            jobs[0]["url"],
            "https://apply.workable.com/j/HRG-123/",
        )
        self.assertEqual(jobs[0]["posted_date"], "2026-12-14")
        self.assertEqual(
            jobs[0]["posted_at"], "2026-12-14T09:30:00+00:00"
        )
        self.assertEqual(
            jobs[0]["description"], "Department: People\n\nEmployee relations."
        )

    def test_date_only_publication_is_not_promoted_to_precise_time(self):
        payload = {"jobs": [{
            "title": "HR Specialist",
            "shortcode": "HRS-2",
            "published_on": "2026-12-14",
        }]}
        with patch("discovery.fetch_json", return_value=payload):
            jobs = discovery.fetch_workable(self.board)

        self.assertEqual(jobs[0]["posted_date"], "2026-12-14")
        self.assertEqual(jobs[0]["posted_at"], "")

    def test_multiple_locations_and_remote_flag_are_preserved(self):
        payload = {"jobs": [{
            "title": "People Partner",
            "shortcode": "PP-3",
            "locations": [
                {"city": "Ann Arbor", "state": "MI", "country": "US"},
                {"city": "Detroit", "state": "MI", "country": "US"},
            ],
            "telecommuting": True,
        }]}
        with patch("discovery.fetch_json", return_value=payload):
            jobs = discovery.fetch_workable(self.board)

        self.assertEqual(
            jobs[0]["location"],
            "Ann Arbor, MI, US; Detroit, MI, US Remote",
        )

    def test_untrusted_external_posting_url_is_rejected(self):
        payload = {"jobs": [{
            "title": "HR Generalist",
            "url": "https://attacker.example/j/HR-1",
        }]}
        with patch("discovery.fetch_json", return_value=payload):
            self.assertEqual(discovery.fetch_workable(self.board), [])

    def test_safe_workable_posting_url_fallback_is_accepted(self):
        payload = {"jobs": [{
            "title": "HR Manager",
            "url": "https://apply.workable.com/j/SAFE-9/",
        }]}
        with patch("discovery.fetch_json", return_value=payload):
            jobs = discovery.fetch_workable(self.board)

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["url"], "https://apply.workable.com/j/SAFE-9/")

    def test_invalid_account_identifier_is_rejected_before_network(self):
        invalid = dict(self.board, token="../attacker")
        with patch("discovery.fetch_json") as fetch:
            with self.assertRaisesRegex(ValueError, "Workable account"):
                discovery.fetch_workable(invalid)
        fetch.assert_not_called()

    def test_malformed_feed_is_rejected(self):
        with patch("discovery.fetch_json", return_value={"offers": []}):
            with self.assertRaisesRegex(ValueError, "jobs list"):
                discovery.fetch_workable(self.board)

    def test_verification_accepts_a_valid_empty_public_feed(self):
        with patch("discovery.fetch_json", return_value={"jobs": []}) as fetch:
            result = discovery.verify_board_feed(self.board)

        self.assertTrue(result["verified"])
        self.assertEqual(result["platform"], "workable")
        self.assertEqual(result["listing_count"], 0)
        self.assertEqual(result["sample_count"], 0)
        self.assertEqual(fetch.call_count, 1)

    def test_fetch_board_dispatches_to_workable(self):
        expected = [{"title": "HR Manager"}]
        with patch("discovery.fetch_workable", return_value=expected) as fetch:
            result = discovery.fetch_board(self.board)

        self.assertEqual(result, expected)
        fetch.assert_called_once_with(self.board)


if __name__ == "__main__":
    unittest.main(verbosity=2)
