import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import app as app_module
import discovery
from scan_accounting import (
    MAX_ERROR_CODE, MAX_ERROR_DETAIL, classify_error, determine_scan_state,
)
from listing_validation import is_valid_http_url


def make_job(platform, token, title="HR Generalist", url=None, **overrides):
    job = {
        "title": title,
        "company": "Acme Manufacturing",
        "location": "Lansing, Michigan",
        "salary": "$85,000",
        "employment_type": "Full-time",
        "source": platform.capitalize() + ": Acme Manufacturing",
        "source_type": "Direct employer API",
        "url": url or ("https://jobs.example/" + platform + "/" + token + "/1"),
        "description": (
            "Human resources generalist supporting employee relations, "
            "benefits, recruiting and HR compliance."
        ),
        "posted_date": "2026-12-15",
        "_discovered_at": "2026-12-19T10:00:00+00:00",
        "_discovery_platform": platform,
        "_discovery_token": token,
    }
    job.update(overrides)
    return job


def make_board(platform, token, company, *, outcome="success",
               listings_found=1, listings_received=None, error="",
               error_code=None, error_detail=""):
    if listings_received is None and outcome in {"success", "empty"}:
        listings_received = listings_found
    return {
        "company": company,
        "platform": platform,
        "token": token,
        "status": "success" if outcome in {"success", "empty"} else (
            "skipped" if outcome == "skipped" else "error"
        ),
        "outcome": outcome,
        "attempted": 0 if outcome == "skipped" else 1,
        "started_at": (
            None if outcome == "skipped" else "2026-12-19T10:00:00.000+00:00"
        ),
        "finished_at": (
            None if outcome == "skipped" else "2026-12-19T10:00:01.000+00:00"
        ),
        "duration_ms": None if outcome == "skipped" else 1000,
        "listings_found": listings_found,
        "listings_received": listings_received,
        "error": error,
        "error_code": error_code,
        "error_detail": error_detail,
    }


def make_scan_result(scan_id, boards, jobs):
    configured = len(boards)
    attempted = sum(1 for board in boards if board["outcome"] != "skipped")
    succeeded = sum(1 for board in boards if board["outcome"] == "success")
    empty = sum(1 for board in boards if board["outcome"] == "empty")
    failed = sum(
        1 for board in boards
        if board["outcome"] in {"failure", "partial_failure"}
    )
    skipped = sum(1 for board in boards if board["outcome"] == "skipped")
    completed = [
        board for board in boards if board["outcome"] in {"success", "empty"}
    ]
    listings_received = (
        sum(int(board.get("listings_received") or 0) for board in completed)
        if completed else None
    )
    return {
        "scan_id": scan_id,
        "started_at": "2026-12-19T10:00:00.000+00:00",
        "finished_at": "2026-12-19T10:00:02.000+00:00",
        "duration_ms": 2000,
        "state": determine_scan_state(
            configured, attempted, failed, skipped
        ),
        "boards_configured": configured,
        "boards_attempted": attempted,
        "boards_succeeded": succeeded,
        "boards_empty": empty,
        "boards_failed": failed,
        "boards_skipped": skipped,
        "listings_received": listings_received,
        "boards_checked": attempted,
        "listings_found": sum(int(board["listings_found"]) for board in boards),
        "jobs": jobs,
        "errors": [
            board["company"] + ": " + board["error"]
            for board in boards if board.get("error")
        ],
        "board_results": boards,
    }


class ScanStateClassificationTests(unittest.TestCase):
    def test_scan_state_classification_and_inconsistent_counters(self):
        cases = [
            ((0, 0, 0, 0), "success"),
            ((2, 2, 0, 0), "success"),
            ((2, 2, 1, 0), "partial_failure"),
            ((2, 2, 2, 0), "failure"),
            ((1, 0, 0, 1), "partial_failure"),
            ((2, 1, 0, 1), "partial_failure"),
            ((1, 0, 0, 0), "failure"),
            ((2, 1, 0, 0), "partial_failure"),
            ((1, 2, 0, 0), "failure"),
            ((2, 1, 2, 0), "failure"),
            ((0, 0, 1, 0), "failure"),
            ((2, 2, 0, 1), "partial_failure"),
        ]
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                self.assertEqual(
                    determine_scan_state(*arguments), expected
                )


class ErrorClassificationTests(unittest.TestCase):
    def test_error_details_are_bounded_and_redacted(self):
        raw = (
            "https://user:supersecret@example.com/path?token=abc123"
            "&password=pw789 Authorization: Bearer tok456 " + "x" * 400
        )
        code, message = classify_error(URLError(raw))
        self.assertEqual(code, "NETWORK_ERROR")
        self.assertLessEqual(len(message), MAX_ERROR_DETAIL)
        for secret in ("supersecret", "abc123", "pw789", "tok456"):
            self.assertNotIn(secret, message)
        self.assertIn("[redacted]", message)

        code, message = classify_error(ValueError("y" * 500))
        self.assertEqual(code, "INVALID_RESPONSE")
        self.assertLessEqual(len(message), MAX_ERROR_DETAIL)

        long_code = classify_error(type("VeryLongErrorName" * 10, (Exception,), {})())
        self.assertLessEqual(len(long_code[0]), MAX_ERROR_CODE)


class DiscoveryScanAccountingTests(unittest.TestCase):
    def test_duplicate_board_entries_are_deduplicated_and_normalized(self):
        boards = [
            {"company": "Acme", "platform": " Greenhouse ", "token": " acme "},
            {"company": "Acme duplicate", "platform": "greenhouse",
             "token": "acme"},
        ]
        with patch(
            "discovery.fetch_board",
            return_value=[make_job("greenhouse", "acme")],
        ) as fetch:
            result = discovery.scan_boards(boards=boards)

        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(result["boards_configured"], 1)
        self.assertEqual(result["boards_attempted"], 1)
        self.assertEqual(result["state"], "success")
        self.assertEqual(len(result["board_results"]), 1)
        board = result["board_results"][0]
        self.assertEqual((board["platform"], board["token"]),
                         ("greenhouse", "acme"))
        self.assertEqual(
            result["jobs"][0]["_discovery_platform"], "greenhouse"
        )
        self.assertEqual(result["jobs"][0]["_discovery_token"], "acme")

    def test_falsy_active_board_is_skipped_not_attempted(self):
        boards = [{
            "company": "Off", "platform": "lever", "token": "off",
            "active": 0,
        }]
        with patch("discovery.fetch_board", return_value=[]) as fetch:
            result = discovery.scan_boards(boards=boards)

        fetch.assert_not_called()
        self.assertEqual(result["boards_configured"], 1)
        self.assertEqual(result["boards_attempted"], 0)
        self.assertEqual(result["boards_skipped"], 1)
        self.assertEqual(result["state"], "partial_failure")
        board = result["board_results"][0]
        self.assertEqual(board["outcome"], "skipped")
        self.assertEqual(board["attempted"], 0)
        self.assertIsNone(board["listings_received"])

    def test_zero_configured_boards_is_success(self):
        with patch("discovery.fetch_board") as fetch:
            result = discovery.scan_boards(boards=[])

        fetch.assert_not_called()
        self.assertEqual(result["state"], "success")
        self.assertEqual(result["boards_configured"], 0)
        self.assertEqual(result["boards_attempted"], 0)
        self.assertIsNone(result["listings_received"])

    def test_all_boards_succeed(self):
        boards = [
            {"company": "Acme", "platform": "greenhouse", "token": "acme"},
            {"company": "Beta", "platform": "lever", "token": "beta"},
        ]
        with patch("discovery.fetch_board", side_effect=[
            [make_job("greenhouse", "acme")],
            [make_job("lever", "beta")],
        ]):
            result = discovery.scan_boards(boards=boards)

        self.assertTrue(result["scan_id"].startswith("scan-"))
        self.assertEqual(result["state"], "success")
        self.assertEqual(result["boards_configured"], 2)
        self.assertEqual(result["boards_attempted"], 2)
        self.assertEqual(result["boards_succeeded"], 2)
        self.assertEqual(result["boards_empty"], 0)
        self.assertEqual(result["boards_failed"], 0)
        self.assertEqual(result["listings_received"], 2)
        self.assertEqual(result["listings_found"], 2)
        self.assertGreaterEqual(result["duration_ms"], 0)
        self.assertIsNotNone(datetime.fromisoformat(result["started_at"]))
        self.assertIsNotNone(datetime.fromisoformat(result["finished_at"]))
        self.assertEqual(
            [item["outcome"] for item in result["board_results"]],
            ["success", "success"],
        )
        self.assertTrue(all(
            item["status"] == "success" and item["listings_received"] == 1
            for item in result["board_results"]
        ))

    def test_successful_empty_board(self):
        boards = [
            {"company": "Empty Co", "platform": "greenhouse", "token": "empty"}
        ]
        with patch("discovery.fetch_board", return_value=[]):
            result = discovery.scan_boards(boards=boards)

        self.assertEqual(result["state"], "success")
        self.assertEqual(result["boards_attempted"], 1)
        self.assertEqual(result["boards_empty"], 1)
        self.assertEqual(result["boards_succeeded"], 0)
        self.assertEqual(result["listings_received"], 0)
        board = result["board_results"][0]
        self.assertEqual(board["status"], "success")
        self.assertEqual(board["outcome"], "empty")
        self.assertEqual(board["listings_received"], 0)

    def test_one_board_fails_while_other_succeeds(self):
        boards = [
            {"company": "Broken", "platform": "greenhouse", "token": "broken"},
            {"company": "Working", "platform": "lever", "token": "working"},
        ]
        with patch("discovery.fetch_board", side_effect=[
            URLError("connection refused"),
            [make_job("lever", "working")],
        ]):
            result = discovery.scan_boards(boards=boards)

        self.assertEqual(result["state"], "partial_failure")
        self.assertEqual(result["boards_attempted"], 2)
        self.assertEqual(result["boards_failed"], 1)
        self.assertEqual(result["boards_succeeded"], 1)
        self.assertEqual(result["listings_received"], 1)
        failed = result["board_results"][0]
        self.assertEqual(failed["outcome"], "failure")
        self.assertEqual(failed["status"], "error")
        self.assertIsNone(failed["listings_received"])
        self.assertEqual(failed["error_code"], "NETWORK_ERROR")

    def test_total_source_outage_keeps_listing_counts_unknown(self):
        boards = [
            {"company": "Down A", "platform": "greenhouse", "token": "a"},
            {"company": "Down B", "platform": "lever", "token": "b"},
        ]
        with patch("discovery.fetch_board", side_effect=[
            TimeoutError("timed out"),
            HTTPError("https://example", 503, "Unavailable", {}, None),
        ]):
            result = discovery.scan_boards(boards=boards)

        self.assertEqual(result["state"], "failure")
        self.assertEqual(result["boards_failed"], 2)
        self.assertEqual(result["boards_succeeded"], 0)
        self.assertIsNone(result["listings_received"])
        self.assertEqual(
            [board["error_code"] for board in result["board_results"]],
            ["TIMEOUT", "HTTP_503"],
        )
        self.assertTrue(all(
            board["listings_received"] is None
            for board in result["board_results"]
        ))

    def test_skipped_board_is_recorded_without_attempting_it(self):
        boards = [
            {"company": "Active", "platform": "greenhouse", "token": "active"},
            {"company": "Inactive", "platform": "lever", "token": "inactive",
             "active": False},
        ]
        with patch("discovery.fetch_board", return_value=[]) as fetch:
            result = discovery.scan_boards(boards=boards)

        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(result["boards_configured"], 2)
        self.assertEqual(result["boards_attempted"], 1)
        self.assertEqual(result["boards_skipped"], 1)
        self.assertEqual(result["state"], "partial_failure")
        skipped = [
            item for item in result["board_results"]
            if item["outcome"] == "skipped"
        ]
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]["attempted"], 0)
        self.assertIsNone(skipped[0]["listings_received"])


class ScanAccountingRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(app_module, "BASE", Path(self.temp.name)),
            patch.object(
                app_module, "DB", Path(self.temp.name) / "scan_test.db"
            ),
            patch.object(app_module, "load_boards", return_value=[]),
        ]
        for item in self.patches:
            item.start()
        app_module.app.config.update(TESTING=True)
        app_module.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def run_scan(self, result):
        with patch.object(app_module, "scan_boards", return_value=result):
            response = self.client.post("/discover/scan")
        self.assertEqual(response.status_code, 302)

    def scan_runs(self):
        with app_module.db() as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM scan_runs ORDER BY id"
                ).fetchall()
            ]

    def board_results(self, scan_id):
        with app_module.db() as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM scan_board_results "
                    "WHERE scan_id=? ORDER BY id",
                    (scan_id,),
                ).fetchall()
            ]

    def test_all_boards_succeed_with_new_inserts(self):
        boards = [
            make_board("greenhouse", "acme", "Acme", listings_found=1),
            make_board("lever", "beta", "Beta", listings_found=1),
        ]
        jobs = [
            make_job("greenhouse", "acme", url="https://jobs.example/acme/1"),
            make_job("lever", "beta", url="https://jobs.example/beta/1"),
        ]
        self.run_scan(make_scan_result("scan-success", boards, jobs))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "success")
        self.assertEqual(scan["boards_configured"], 2)
        self.assertEqual(scan["boards_attempted"], 2)
        self.assertEqual(scan["boards_succeeded"], 2)
        self.assertEqual(scan["listings_received"], 2)
        self.assertEqual(scan["eligible_after_normalization"], 2)
        self.assertEqual(scan["inserted_new"], 2)
        self.assertEqual(scan["updated_existing"], 0)
        self.assertEqual(scan["unchanged_duplicate"], 0)
        self.assertGreaterEqual(scan["duration_ms"], 0)

        boards_rows = self.board_results("scan-success")
        self.assertEqual([row["status"] for row in boards_rows],
                         ["success", "success"])
        self.assertEqual([row["inserted_new"] for row in boards_rows], [1, 1])
        self.assertTrue(all(
            row["last_success_at"] is not None
            and row["last_attempt_at"] is not None
            for row in boards_rows
        ))

        with app_module.db() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                2,
            )
            legacy = connection.execute(
                "SELECT status, listings_found FROM employer_scan_runs "
                "ORDER BY id"
            ).fetchall()
        self.assertEqual(
            [(row["status"], row["listings_found"]) for row in legacy],
            [("success", 1), ("success", 1)],
        )

    def test_discovery_trims_shared_listing_fields(self):
        board = {"company": "Acme", "platform": "greenhouse", "token": "acme"}
        listing = make_job(
            "greenhouse", "acme",
            title="  HR Generalist  ",
            url="  https://jobs.example/acme/1  ",
        )
        with patch("discovery.fetch_board", return_value=[listing]):
            result = discovery.scan_boards(boards=[board])

        self.assertEqual(result["jobs"][0]["title"], "HR Generalist")
        self.assertEqual(result["jobs"][0]["url"], "https://jobs.example/acme/1")

    def test_normalization_funnel_counts_valid_listings_before_later_gates(self):
        board = make_board(
            "greenhouse", "funnel", "Funnel Co",
            listings_found=5, listings_received=5,
        )
        jobs = [
            make_job("greenhouse", "funnel", title="Valid HR role"),
            make_job("greenhouse", "funnel", title="Irrelevant role",
                     url="https://jobs.example/funnel/irrelevant"),
            make_job("greenhouse", "funnel", title="Blocked role",
                     url="https://jobs.example/funnel/blocked"),
            make_job("greenhouse", "funnel", title="Internship",
                     url="https://jobs.example/funnel/internship"),
            make_job("greenhouse", "funnel", title="Missing URL"),
        ]
        jobs[-1]["url"] = ""
        relevance = [True, False, True, True]
        outcomes = ["saved", "blocked", "internship"]
        with (
            patch.object(app_module, "is_relevant_job", side_effect=relevance),
            patch.object(app_module, "save_job", side_effect=outcomes),
        ):
            self.run_scan(make_scan_result("scan-funnel", [board], jobs))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["listings_received"], 5)
        self.assertEqual(scan["eligible_after_normalization"], 4)
        self.assertEqual(scan["relevance_accepted"], 3)
        self.assertEqual(scan["rejected_relevance"], 1)
        self.assertEqual(scan["missing_required_fields"], 1)
        self.assertEqual(scan["inserted_new"], 1)
        self.assertEqual(scan["rejected_validation"], 2)
        board_row = self.board_results("scan-funnel")[0]
        self.assertEqual(board_row["eligible_after_normalization"], 4)

    def test_invalid_listing_fields_are_rejected_before_normalization(self):
        board = make_board(
            "greenhouse", "invalid-fields", "Invalid Fields Co",
            listings_found=7, listings_received=7,
        )
        jobs = [
            make_job("greenhouse", "invalid-fields", title="   "),
            make_job("greenhouse", "invalid-fields", url=" \t "),
            make_job(
                "greenhouse", "invalid-fields",
                url="ftp://jobs.example/unsupported-scheme",
            ),
            make_job(
                "greenhouse", "invalid-fields",
                url="https:///missing-host",
            ),
            make_job(
                "greenhouse", "invalid-fields",
                url="http://[invalid-ipv6",
            ),
            make_job(
                "greenhouse", "invalid-fields",
                url="https://jobs.example:99999/out-of-range-port",
            ),
            make_job(
                "greenhouse", "invalid-fields",
                url="https://%%%/invalid-host",
            ),
        ]
        self.run_scan(make_scan_result("scan-invalid-fields", [board], jobs))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["listings_received"], 7)
        self.assertEqual(scan["eligible_after_normalization"], 0)
        self.assertEqual(scan["missing_required_fields"], 2)
        self.assertEqual(scan["rejected_validation"], 5)
        self.assertEqual(scan["relevance_accepted"], 0)
        self.assertEqual(scan["inserted_new"], 0)
        board_row = self.board_results("scan-invalid-fields")[0]
        self.assertEqual(board_row["eligible_after_normalization"], 0)
        self.assertEqual(board_row["missing_required_fields"], 2)
        self.assertEqual(board_row["rejected_validation"], 5)
        with app_module.db() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                0,
            )

    def test_save_job_rejects_invalid_title_and_urls_at_persistence_boundary(self):
        invalid_jobs = [
            make_job("greenhouse", "persist", title="   "),
            make_job("greenhouse", "persist", url="javascript:alert(1)"),
            make_job("greenhouse", "persist", url="https:///missing-host"),
            make_job("greenhouse", "persist", url="https://jobs.example:99999/job"),
            make_job("greenhouse", "persist", url="https://%%%/invalid-host"),
            make_job("greenhouse", "persist", url="http://[invalid-ipv6"),
        ]
        for job in invalid_jobs:
            with self.subTest(title=job["title"], url=job["url"]):
                self.assertEqual(app_module.save_job(job), "invalid")
                if not is_valid_http_url(job["url"]):
                    self.assertEqual(app_module.canonical_job_url(job["url"]), "")

        with app_module.db() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                0,
            )

    def test_successful_empty_board_recorded_as_empty(self):
        boards = [make_board(
            "greenhouse", "empty", "Empty Co", outcome="empty",
            listings_found=0, listings_received=0,
        )]
        self.run_scan(make_scan_result("scan-empty", boards, []))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "success")
        self.assertEqual(scan["boards_empty"], 1)
        self.assertEqual(scan["boards_failed"], 0)
        self.assertEqual(scan["listings_received"], 0)
        self.assertEqual(scan["eligible_after_normalization"], 0)
        board = self.board_results("scan-empty")[0]
        self.assertEqual(board["status"], "empty")
        self.assertEqual(board["listings_received"], 0)
        with app_module.db() as connection:
            legacy = connection.execute(
                "SELECT status, listings_found FROM employer_scan_runs"
            ).fetchone()
        self.assertEqual(tuple(legacy), ("success", 0))

    def test_one_board_failure_is_partial_failure(self):
        boards = [
            make_board("greenhouse", "good", "Good", listings_found=1),
            make_board(
                "lever", "bad", "Bad", outcome="failure",
                listings_found=0, listings_received=None,
                error="HTTP 503", error_code="HTTP_503",
                error_detail="HTTP 503",
            ),
        ]
        jobs = [make_job("greenhouse", "good")]
        self.run_scan(make_scan_result("scan-partial", boards, jobs))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "partial_failure")
        self.assertEqual(scan["boards_failed"], 1)
        self.assertEqual(scan["boards_succeeded"], 1)
        self.assertEqual(scan["listings_received"], 1)
        self.assertEqual(scan["inserted_new"], 1)
        self.assertEqual(scan["error_code"], "PARTIAL_FAILURE")
        rows = {row["token"]: row for row in self.board_results("scan-partial")}
        self.assertEqual(rows["bad"]["status"], "failure")
        self.assertIsNone(rows["bad"]["listings_received"])
        self.assertEqual(rows["bad"]["error_code"], "HTTP_503")
        self.assertEqual(rows["bad"]["last_success_at"], None)
        self.assertIsNotNone(rows["bad"]["last_attempt_at"])

    def test_total_source_outage(self):
        boards = [
            make_board(
                "greenhouse", "a", "A", outcome="failure",
                listings_found=0, listings_received=None,
                error="timed out", error_code="TIMEOUT",
            ),
            make_board(
                "lever", "b", "B", outcome="failure",
                listings_found=0, listings_received=None,
                error="network", error_code="NETWORK_ERROR",
            ),
        ]
        self.run_scan(make_scan_result("scan-outage", boards, []))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "failure")
        self.assertEqual(scan["boards_failed"], 2)
        self.assertIsNone(scan["listings_received"])
        self.assertIsNone(scan["eligible_after_normalization"])
        self.assertEqual(scan["inserted_new"], 0)
        self.assertEqual(scan["error_code"], "TIMEOUT")
        for row in self.board_results("scan-outage"):
            self.assertIsNone(row["listings_received"])
            self.assertIsNone(row["eligible_after_normalization"])

    def test_relevance_validation_and_missing_field_rejects(self):
        boards = [make_board(
            "greenhouse", "mix", "Mix Co", listings_found=5, listings_received=5
        )]
        jobs = [
            make_job("greenhouse", "mix", url="https://jobs.example/mix/saved"),
            make_job(
                "greenhouse", "mix", title="Warehouse Supervisor",
                url="https://jobs.example/mix/irrelevant",
            ),
            make_job(
                "greenhouse", "mix", title="", url="https://jobs.example/mix/missing"
            ),
            make_job(
                "greenhouse", "mix", title="HR Intern",
                url="https://jobs.example/mix/intern",
            ),
            make_job(
                "greenhouse", "mix", title="HR Generalist",
                source="craigslist", url="https://jobs.example/mix/blocked",
            ),
        ]
        self.run_scan(make_scan_result("scan-rejects", boards, jobs))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["listings_received"], 5)
        self.assertEqual(scan["eligible_after_normalization"], 4)
        self.assertEqual(scan["relevance_accepted"], 3)
        self.assertEqual(scan["rejected_relevance"], 1)
        self.assertEqual(scan["rejected_validation"], 2)
        self.assertEqual(scan["missing_required_fields"], 1)
        self.assertEqual(scan["inserted_new"], 1)
        row = self.board_results("scan-rejects")[0]
        self.assertEqual(row["rejected_relevance"], 1)
        self.assertEqual(row["rejected_validation"], 2)
        self.assertEqual(row["missing_required_fields"], 1)
        with app_module.db() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                1,
            )

    def test_duplicate_only_run(self):
        boards = [make_board("greenhouse", "dup", "Dup Co")]
        job = make_job("greenhouse", "dup", url="https://jobs.example/dup/1")
        self.run_scan(make_scan_result("scan-dup-1", boards, [job]))
        self.run_scan(make_scan_result(
            "scan-dup-2", [make_board("greenhouse", "dup", "Dup Co")],
            [make_job("greenhouse", "dup", url="https://jobs.example/dup/1")],
        ))

        duplicate_scan = self.scan_runs()[-1]
        self.assertEqual(duplicate_scan["scan_id"], "scan-dup-2")
        self.assertEqual(duplicate_scan["listings_received"], 1)
        self.assertEqual(duplicate_scan["eligible_after_normalization"], 1)
        self.assertEqual(duplicate_scan["inserted_new"], 0)
        self.assertEqual(duplicate_scan["updated_existing"], 0)
        self.assertEqual(duplicate_scan["unchanged_duplicate"], 1)
        board = self.board_results("scan-dup-2")[0]
        self.assertEqual(board["unchanged_duplicate"], 1)
        with app_module.db() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                1,
            )

    def test_update_only_run(self):
        boards = [make_board("greenhouse", "upd", "Update Co")]
        first_job = make_job(
            "greenhouse", "upd", url="https://jobs.example/upd/1",
            description="", salary="",
        )
        self.run_scan(make_scan_result("scan-upd-1", boards, [first_job]))
        updated_job = make_job(
            "greenhouse", "upd", url="https://jobs.example/upd/1",
            description="Employee relations and benefits administration.",
            salary="$92,000",
        )
        self.run_scan(make_scan_result(
            "scan-upd-2", [make_board("greenhouse", "upd", "Update Co")],
            [updated_job],
        ))

        update_scan = self.scan_runs()[-1]
        self.assertEqual(update_scan["inserted_new"], 0)
        self.assertEqual(update_scan["updated_existing"], 1)
        self.assertEqual(update_scan["unchanged_duplicate"], 0)
        self.assertEqual(update_scan["eligible_after_normalization"], 1)
        with app_module.db() as connection:
            row = connection.execute(
                "SELECT salary FROM jobs WHERE url=?",
                ("https://jobs.example/upd/1",),
            ).fetchone()
            self.assertEqual(row["salary"], "$92,000")
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                1,
            )

    def test_failed_scan_preserves_previous_last_success(self):
        self.run_scan(make_scan_result(
            "scan-last-ok",
            [make_board("greenhouse", "recover", "Recover Co")],
            [make_job("greenhouse", "recover")],
        ))
        self.run_scan(make_scan_result(
            "scan-later-fail",
            [make_board(
                "greenhouse", "recover", "Recover Co", outcome="failure",
                listings_found=0, listings_received=None,
                error="timed out", error_code="TIMEOUT",
            )],
            [],
        ))

        failed = self.board_results("scan-later-fail")[0]
        previous = self.board_results("scan-last-ok")[0]
        self.assertEqual(failed["status"], "failure")
        self.assertEqual(failed["last_success_at"], previous["finished_at"])
        self.assertIsNotNone(failed["last_attempt_at"])
        self.assertIsNone(failed["listings_received"])

    def test_lifecycle_deactivation_is_tracked(self):
        with app_module.db() as connection:
            connection.execute(
                """INSERT INTO jobs
                   (title, company, location, salary, source, url,
                    canonical_url, description, discovery_platform,
                    discovery_token, missing_scan_count, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Life Co", "Lansing, MI", "$80,000",
                    "Greenhouse: Life Co", "https://jobs.example/life/old",
                    "https://jobs.example/life/old", "HR role",
                    "greenhouse", "life", 1, 1,
                ),
            )
        boards = [make_board(
            "greenhouse", "life", "Life Co", listings_found=1,
            listings_received=1,
        )]
        jobs = [make_job(
            "greenhouse", "life", url="https://jobs.example/life/new"
        )]
        self.run_scan(make_scan_result("scan-life", boards, jobs))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["lifecycle_deactivated"], 1)
        self.assertEqual(scan["lifecycle_boards_checked"], 1)
        board = self.board_results("scan-life")[0]
        self.assertEqual(board["lifecycle_deactivated"], 1)
        with app_module.db() as connection:
            row = connection.execute(
                "SELECT missing_scan_count, is_active FROM jobs WHERE url=?",
                ("https://jobs.example/life/old",),
            ).fetchone()
            self.assertEqual(tuple(row), (2, 0))

    def test_skipped_only_scan_persists_summary_without_legacy_attempt(self):
        boards = [make_board(
            "lever", "paused", "Paused Co", outcome="skipped",
            listings_found=0, listings_received=None,
        )]
        self.run_scan(make_scan_result("scan-skipped-only", boards, []))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "partial_failure")
        self.assertEqual(scan["boards_configured"], 1)
        self.assertEqual(scan["boards_attempted"], 0)
        self.assertEqual(scan["boards_skipped"], 1)
        self.assertEqual(scan["boards_failed"], 0)
        self.assertIsNone(scan["listings_received"])
        self.assertIsNone(scan["eligible_after_normalization"])
        self.assertEqual(scan["lifecycle_boards_checked"], 0)
        row = self.board_results("scan-skipped-only")[0]
        self.assertEqual(row["status"], "skipped")
        self.assertEqual(row["attempted"], 0)
        self.assertIsNone(row["listings_received"])
        self.assertIsNone(row["eligible_after_normalization"])
        self.assertIsNone(row["last_success_at"])
        self.assertIsNone(row["last_attempt_at"])
        with app_module.db() as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM employer_scan_runs"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM employer_scan_history"
                ).fetchone()[0],
                0,
            )

    def test_skipped_scan_preserves_previous_health_timestamps(self):
        self.run_scan(make_scan_result(
            "scan-health-ok",
            [make_board("greenhouse", "keep", "Keep Co")],
            [make_job("greenhouse", "keep")],
        ))
        previous = self.board_results("scan-health-ok")[0]
        self.run_scan(make_scan_result(
            "scan-health-skip",
            [make_board(
                "greenhouse", "keep", "Keep Co", outcome="skipped",
                listings_found=0, listings_received=None,
            )],
            [],
        ))

        skipped = self.board_results("scan-health-skip")[0]
        self.assertEqual(skipped["status"], "skipped")
        self.assertEqual(skipped["last_success_at"], previous["last_success_at"])
        self.assertEqual(skipped["last_attempt_at"], previous["last_attempt_at"])
        self.assertEqual(
            skipped["last_success_at"], "2026-12-19T10:00:01.000+00:00"
        )

    def test_failed_and_skipped_boards_do_not_deactivate_jobs(self):
        with app_module.db() as connection:
            connection.executemany(
                """INSERT INTO jobs
                   (title, company, location, salary, source, url,
                    canonical_url, description, discovery_platform,
                    discovery_token, missing_scan_count, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        "HR Generalist", "Failed Co", "Lansing, MI",
                        "$80,000", "Greenhouse: Failed Co",
                        "https://jobs.example/failed/old",
                        "https://jobs.example/failed/old", "HR role",
                        "greenhouse", "failed", 1, 1,
                    ),
                    (
                        "HR Generalist", "Paused Co", "Lansing, MI",
                        "$80,000", "Lever: Paused Co",
                        "https://jobs.example/paused/old",
                        "https://jobs.example/paused/old", "HR role",
                        "lever", "paused", 1, 1,
                    ),
                ],
            )
        boards = [
            make_board(
                "greenhouse", "failed", "Failed Co", outcome="failure",
                listings_found=0, listings_received=None,
                error="timed out", error_code="TIMEOUT",
            ),
            make_board(
                "lever", "paused", "Paused Co", outcome="skipped",
                listings_found=0, listings_received=None,
            ),
        ]
        self.run_scan(make_scan_result("scan-no-deactivate", boards, []))

        scan = self.scan_runs()[0]
        self.assertEqual(scan["lifecycle_deactivated"], 0)
        self.assertEqual(scan["lifecycle_boards_checked"], 0)
        rows = {
            row["token"]: row
            for row in self.board_results("scan-no-deactivate")
        }
        self.assertIsNone(rows["failed"]["lifecycle_deactivated"])
        self.assertIsNone(rows["paused"]["lifecycle_deactivated"])
        with app_module.db() as connection:
            statuses = {
                row["url"]: (row["missing_scan_count"], row["is_active"])
                for row in connection.execute(
                    "SELECT url, missing_scan_count, is_active FROM jobs"
                ).fetchall()
            }
        self.assertEqual(
            statuses["https://jobs.example/failed/old"], (1, 1)
        )
        self.assertEqual(
            statuses["https://jobs.example/paused/old"], (1, 1)
        )

    def test_duplicate_board_results_reconcile_once(self):
        with app_module.db() as connection:
            connection.execute(
                """INSERT INTO jobs
                   (title, company, location, salary, source, url,
                    canonical_url, description, discovery_platform,
                    discovery_token, missing_scan_count, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "HR Generalist", "Dup Co", "Lansing, MI", "$80,000",
                    "Greenhouse: Dup Co", "https://jobs.example/dup/old",
                    "https://jobs.example/dup/old", "HR role",
                    "greenhouse", "dup", 0, 1,
                ),
            )
        board = make_board(
            "greenhouse", "dup", "Dup Co",
            listings_found=1, listings_received=1,
        )
        result = make_scan_result(
            "scan-dup-board", [board],
            [make_job("greenhouse", "dup", url="https://jobs.example/dup/new")],
        )
        result["board_results"] = [dict(board), dict(board)]
        self.run_scan(result)

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "success")
        self.assertEqual(scan["lifecycle_boards_checked"], 1)
        self.assertEqual(scan["lifecycle_deactivated"], 0)
        rows = self.board_results("scan-dup-board")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["attempted"], 1)
        with app_module.db() as connection:
            job = connection.execute(
                "SELECT missing_scan_count, is_active FROM jobs WHERE url=?",
                ("https://jobs.example/dup/old",),
            ).fetchone()
            legacy_count = connection.execute(
                "SELECT COUNT(*) FROM employer_scan_runs WHERE token='dup'"
            ).fetchone()[0]
        self.assertEqual(tuple(job), (1, 1))
        self.assertEqual(legacy_count, 1)

    def test_scan_errors_are_bounded_and_redacted(self):
        raw = (
            "https://user:supersecret@example.com/path?token=abc123"
            "&api_key=xyz789 " + "x" * 400
        )
        boards = [make_board(
            "greenhouse", "err", "Err Co", outcome="failure",
            listings_found=0, listings_received=None,
            error=raw, error_code="X" * 120, error_detail=raw,
        )]
        self.run_scan(make_scan_result("scan-errors", boards, []))

        scan = self.scan_runs()[0]
        row = self.board_results("scan-errors")[0]
        for value in (scan["error_detail"], row["error_detail"]):
            self.assertLessEqual(len(value), MAX_ERROR_DETAIL)
            for secret in ("supersecret", "abc123", "xyz789"):
                self.assertNotIn(secret, value)
            self.assertIn("[redacted]", value)
        for value in (scan["error_code"], row["error_code"]):
            self.assertEqual(len(value), MAX_ERROR_CODE)
            self.assertEqual(value, "X" * MAX_ERROR_CODE)

    def test_route_consumes_real_discovery_scan_result(self):
        boards = [
            {"company": "Acme", "platform": "greenhouse", "token": "acme"},
            {"company": "Bad", "platform": "lever", "token": "bad"},
        ]
        job = make_job(
            "greenhouse", "acme", url="https://jobs.example/acme/integration"
        )
        with patch("discovery.load_boards", return_value=boards), patch(
            "discovery.fetch_board",
            side_effect=[[job], URLError("connection refused")],
        ):
            response = self.client.post("/discover/scan")
        self.assertEqual(response.status_code, 302)

        scan = self.scan_runs()[0]
        self.assertEqual(scan["state"], "partial_failure")
        self.assertEqual(scan["boards_configured"], 2)
        self.assertEqual(scan["boards_attempted"], 2)
        self.assertEqual(scan["boards_succeeded"], 1)
        self.assertEqual(scan["boards_failed"], 1)
        self.assertEqual(scan["listings_received"], 1)
        self.assertEqual(scan["eligible_after_normalization"], 1)
        self.assertEqual(scan["relevance_accepted"], 1)
        self.assertEqual(scan["inserted_new"], 1)
        self.assertEqual(scan["error_code"], "PARTIAL_FAILURE")
        rows = {
            row["token"]: row
            for row in self.board_results(scan["scan_id"])
        }
        self.assertEqual(rows["acme"]["status"], "success")
        self.assertEqual(rows["acme"]["listings_received"], 1)
        self.assertEqual(rows["acme"]["eligible_after_normalization"], 1)
        self.assertEqual(rows["bad"]["status"], "failure")
        self.assertIsNone(rows["bad"]["listings_received"])
        self.assertIsNone(rows["bad"]["eligible_after_normalization"])
        self.assertEqual(rows["bad"]["error_code"], "NETWORK_ERROR")
        self.assertIsNotNone(rows["bad"]["last_attempt_at"])
        self.assertIsNone(rows["bad"]["last_success_at"])
        with app_module.db() as connection:
            legacy = {
                row["token"]: row["status"]
                for row in connection.execute(
                    "SELECT token, status FROM employer_scan_runs"
                ).fetchall()
            }
        self.assertEqual(legacy, {"acme": "success", "bad": "error"})

    def test_repeated_initialization_is_idempotent_with_identity_index(self):
        self.run_scan(make_scan_result(
            "scan-idempotent",
            [make_board("greenhouse", "idem", "Idem Co")],
            [make_job("greenhouse", "idem")],
        ))
        app_module.init_db()
        app_module.init_db()
        with app_module.db() as connection:
            indexes = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA index_list(scan_board_results)"
                ).fetchall()
            }
            scan_count = connection.execute(
                "SELECT COUNT(*) FROM scan_runs"
            ).fetchone()[0]
        self.assertIn("idx_scan_board_results_identity", indexes)
        self.assertEqual(scan_count, 1)

    def test_dashboard_distinguishes_unknown_scan_state(self):
        self.run_scan(make_scan_result(
            "scan-unknown-state",
            [make_board("greenhouse", "view", "View Co")],
            [make_job("greenhouse", "view")],
        ))
        with app_module.db() as connection:
            connection.execute(
                "UPDATE scan_runs SET state='unexpected' WHERE scan_id=?",
                ("scan-unknown-state",),
            )
            connection.execute(
                "UPDATE scan_board_results SET status='unexpected' "
                "WHERE scan_id=?",
                ("scan-unknown-state",),
            )
        with patch.object(app_module, "load_boards", return_value=[]):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("The scan state is unknown or was not recorded.", page)
        self.assertNotIn(
            "All attempted employer boards completed successfully.", page
        )
        self.assertIn('<span class="tag bad">Unknown</span>', page)
        self.assertNotIn('<span class="tag bad">Failure</span>', page)

    def test_dashboard_escapes_scan_metadata(self):
        boards = [make_board(
            "greenhouse", "escape", "<script>alert('x')</script>",
            outcome="failure", listings_found=0, listings_received=None,
            error="<img src=x onerror=alert(1)>",
            error_code="BOARD_ERROR",
            error_detail="<img src=x onerror=alert(1)>",
        )]
        self.run_scan(make_scan_result("scan-escape", boards, []))
        with patch.object(app_module, "load_boards", return_value=[]):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertNotIn("<script>alert('x')</script>", page)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;script&gt;alert", page)
        self.assertIn("&lt;img src=x", page)

    def test_mixed_scan_counts_match_database_writes(self):
        first_boards = [make_board(
            "greenhouse", "mixed", "Mixed Co",
            listings_found=2, listings_received=2,
        )]
        self.run_scan(make_scan_result(
            "scan-mixed-1", first_boards,
            [
                make_job(
                    "greenhouse", "mixed", url="https://jobs.example/mixed/a",
                    description="", salary="",
                ),
                make_job(
                    "greenhouse", "mixed", url="https://jobs.example/mixed/b",
                    description="", salary="",
                ),
            ],
        ))
        second_boards = [make_board(
            "greenhouse", "mixed", "Mixed Co",
            listings_found=3, listings_received=3,
        )]
        self.run_scan(make_scan_result(
            "scan-mixed-2", second_boards,
            [
                make_job(
                    "greenhouse", "mixed", url="https://jobs.example/mixed/a",
                    description="", salary="",
                ),
                make_job(
                    "greenhouse", "mixed", url="https://jobs.example/mixed/b",
                    description="Employee relations and benefits.",
                    salary="$92,000",
                ),
                make_job(
                    "greenhouse", "mixed", url="https://jobs.example/mixed/c",
                ),
            ],
        ))
        scan = self.scan_runs()[-1]
        self.assertEqual(scan["listings_received"], 3)
        self.assertEqual(scan["eligible_after_normalization"], 3)
        self.assertEqual(scan["inserted_new"], 1)
        self.assertEqual(scan["updated_existing"], 1)
        self.assertEqual(scan["unchanged_duplicate"], 1)
        with app_module.db() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                3,
            )
            salary = connection.execute(
                "SELECT salary FROM jobs WHERE url=?",
                ("https://jobs.example/mixed/b",),
            ).fetchone()["salary"]
        self.assertEqual(salary, "$92,000")

    def test_legacy_database_compatibility_and_dashboard_rendering(self):
        legacy_path = Path(self.temp.name) / "legacy.db"
        legacy = sqlite3.connect(legacy_path)
        legacy.executescript("""
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT, company TEXT, location TEXT, salary TEXT,
                employment_type TEXT, source TEXT, url TEXT, description TEXT,
                score INTEGER, decision TEXT, salary_status TEXT,
                reasons TEXT, gaps TEXT,
                added_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company, title, location, url)
            );
            CREATE TABLE employer_scan_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                token TEXT NOT NULL,
                company TEXT,
                checked_at TEXT NOT NULL,
                status TEXT,
                listings_found INTEGER NOT NULL DEFAULT 0,
                error TEXT
            );
            CREATE TABLE employer_scan_history (
                platform TEXT NOT NULL,
                token TEXT NOT NULL,
                company TEXT,
                last_checked TEXT,
                status TEXT,
                listings_found INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                PRIMARY KEY (platform, token)
            );
            INSERT INTO jobs
                (title, company, location, salary, source, url, description,
                 score, decision, salary_status, reasons, gaps)
            VALUES ('HR Manager', 'Legacy Co', 'Lansing, MI', '$90,000',
                    'Legacy', 'https://legacy.example/job', 'HR role',
                    80, 'strong_match', 'pass', '[]', '[]');
            INSERT INTO employer_scan_runs
                (platform, token, company, checked_at, status, listings_found, error)
            VALUES ('greenhouse', 'legacy', 'Legacy Co',
                    '2026-12-18T09:00:00-05:00', 'success', 1, '');
            INSERT INTO employer_scan_history
                (platform, token, company, last_checked, status, listings_found, error)
            VALUES ('greenhouse', 'legacy', 'Legacy Co',
                    '2026-12-18T09:00:00-05:00', 'success', 1, '');
        """)
        legacy.commit()
        legacy.close()

        with patch.object(app_module, "DB", legacy_path):
            app_module.init_db()
            with app_module.db() as connection:
                tables = {
                    row["name"] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                self.assertIn("scan_runs", tables)
                self.assertIn("scan_board_results", tables)
                legacy_job = connection.execute(
                    "SELECT title FROM jobs WHERE url='https://legacy.example/job'"
                ).fetchone()
                self.assertEqual(legacy_job["title"], "HR Manager")
                legacy_run = connection.execute(
                    "SELECT status, listings_found FROM employer_scan_runs"
                ).fetchone()
                self.assertEqual(tuple(legacy_run), ("success", 1))
                legacy_columns = {
                    row["name"] for row in connection.execute(
                        "PRAGMA table_info(employer_scan_runs)"
                    )
                }
            self.assertEqual(legacy_columns, {
                "id", "platform", "token", "company", "checked_at",
                "status", "listings_found", "error",
            })

            legacy_board = {
                "company": "Legacy Co",
                "platform": "greenhouse",
                "token": "legacy",
                "active": True,
            }
            with patch.object(
                app_module, "load_boards", return_value=[legacy_board]
            ):
                response = self.client.get("/")
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertIn("Scan diagnostics", page)
            self.assertNotIn("Latest scan summary", page)

            boards = [
                make_board("greenhouse", "legacy", "Legacy Co", listings_found=1),
                make_board(
                    "lever", "failed", "Failed Co", outcome="failure",
                    listings_found=0, listings_received=None,
                    error="HTTP 503", error_code="HTTP_503",
                    error_detail="HTTP 503",
                ),
            ]
            jobs = [make_job(
                "greenhouse", "legacy", url="https://legacy.example/new-job"
            )]
            self.run_scan(make_scan_result("scan-dashboard", boards, jobs))

            with patch.object(
                app_module, "load_boards", return_value=[legacy_board]
            ):
                response = self.client.get("/")
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertIn("Latest scan summary", page)
            self.assertIn("Partial failure", page)
            self.assertIn("Source activity:", page)
            self.assertIn("Listings received from sources:", page)
            self.assertIn("Changes saved to job tracker:", page)
            self.assertIn("New jobs added 1", page)
            self.assertIn("Source listing totals are not newly saved jobs", page)
            self.assertIn("Latest scan per-board health", page)
            self.assertIn("HTTP_503", page)
            self.assertIn("Unknown", page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
