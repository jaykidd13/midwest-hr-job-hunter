"""Deterministic fixture tests for read-only source-health reporting."""
import json
import unittest

from source_health_report import summarize_source_health


class SourceHealthReportTests(unittest.TestCase):
    def test_healthy_board_reports_verified_values_without_inference(self):
        observations = [
            {"board": "Workday-MI", "status": "ok", "returned_count": 12,
             "checked_at": "2026-12-14", "duration_seconds": 1.5},
            {"board": "Workday-MI", "status": "ok", "returned_count": 9,
             "checked_at": "2026-12-15", "duration_seconds": 2.0},
        ]
        result = summarize_source_health(observations)
        board = result["boards"][0]
        self.assertEqual(board["verified"]["successful"], 2)
        self.assertEqual(board["verified"]["latest_returned_count"], 9)
        self.assertEqual(board["verified"]["min_returned_count"], 9)
        self.assertEqual(board["verified"]["max_returned_count"], 12)
        self.assertEqual(board["verified"]["last_success"], "2026-12-15T00:00:00+00:00")
        self.assertEqual(board["verified"]["duration_seconds"], 2.0)
        self.assertEqual(board["inferences"], [])
        self.assertEqual(board["verified"]["order_source"], "timestamp")

    def test_empty_and_repeatedly_failing_boards_label_inference_separately(self):
        observations = [
            {"board": "Empty-Board", "status": "empty", "checked_at": "2026-12-11"},
            {"board": "Empty-Board", "status": "ok", "returned_count": 3, "checked_at": "2026-12-12"},
            {"board": "Empty-Board", "status": "empty", "checked_at": "2026-12-13"},
            {"board": "Empty-Board", "status": "empty", "checked_at": "2026-12-14"},
            {"board": "Failing-Board", "status": "error", "error": "HTTP_429", "checked_at": "2026-12-13"},
            {"board": "Failing-Board", "status": "error", "error": "HTTP_429", "checked_at": "2026-12-14"},
            {"board": "Rate-Board", "status": "rate_limited", "checked_at": "2026-12-14"},
        ]
        by_board = {item["board"]: item for item in summarize_source_health(observations)["boards"]}
        self.assertEqual(by_board["Empty-Board"]["verified"]["empty_streak"], 2)
        self.assertTrue(any("consecutive empty" in text and "inferred" in text
                            for text in by_board["Empty-Board"]["inferences"]))
        self.assertEqual(by_board["Failing-Board"]["verified"]["sample_error_class"], "HTTP_429")
        self.assertTrue(any("repeated 'HTTP_429'" in text for text in by_board["Failing-Board"]["inferences"]))
        self.assertTrue(any("rate-limited" in text for text in by_board["Rate-Board"]["inferences"]))

    def test_review_findings_distinct_classes_and_mixed_statuses(self):
        observations = [
            {"board": "Mixed", "status": "error", "error": "HTTP_500", "checked_at": "2026-12-12"},
            {"board": "Mixed", "status": "error", "error": "HTTP_503", "checked_at": "2026-12-13"},
            {"board": "Mixed", "status": "rate_limited", "error": "HTTP_429", "checked_at": "2026-12-14"},
            {"board": "Unclassified", "status": "error", "checked_at": "2026-12-13"},
            {"board": "Unclassified", "status": "error", "checked_at": "2026-12-14"},
        ]
        by_board = {item["board"]: item for item in summarize_source_health(observations)["boards"]}
        self.assertNotIn("repeated '", " ".join(by_board["Mixed"]["inferences"]))
        self.assertNotEqual(by_board["Mixed"]["verified"]["sample_error_class"], "HTTP_429")
        self.assertEqual(by_board["Mixed"]["verified"]["sample_error_class"], "HTTP_500")
        self.assertTrue(any("no single repeated class" in text
                            for text in by_board["Unclassified"]["inferences"]))

    def test_shuffled_input_with_timestamps_is_deterministic(self):
        rows = [
            {"board": "B", "status": "empty", "checked_at": "2026-12-13"},
            {"board": "B", "status": "empty", "checked_at": "2026-12-14"},
            {"board": "B", "status": "ok", "returned_count": 4, "checked_at": "2026-12-12",
             "duration_seconds": 1.0},
        ]
        first = summarize_source_health(rows)
        second = summarize_source_health(list(reversed(rows)))
        self.assertEqual(first, second)
        self.assertEqual(first["boards"][0]["verified"]["empty_streak"], 2)
        self.assertEqual(first["boards"][0]["verified"]["latest_returned_count"], 4)

    def test_missing_timestamps_do_not_produce_chronology_claims(self):
        result = summarize_source_health([
            {"board": "B", "status": "empty"},
            {"board": "B", "status": "empty"},
            {"board": "B", "status": "ok", "returned_count": 2},
        ])
        verified = result["boards"][0]["verified"]
        self.assertEqual(verified["order_source"], "unavailable")
        self.assertIsNone(verified["empty_streak"])
        self.assertIsNone(verified["latest_returned_count"])
        self.assertFalse(any("consecutive" in text for text in result["boards"][0]["inferences"]))

    def test_verbatim_persisted_row_shape_is_accepted_without_an_adapter(self):
        # Shapes copied from app.py:2567-2578 (employer_scan_runs INSERT).
        rows = [
            {"platform": "workday", "token": "workday-example-co", "company": "Example Co",
             "checked_at": "2026-12-14T10:00:00-05:00", "status": "success",
             "listings_found": 7, "error": None},
            {"platform": "workday", "token": "workday-example-co", "company": "Example Co",
             "checked_at": "2026-12-15T10:00:00-05:00", "status": "error",
             "listings_found": 0, "error": "HTTP_500"},
        ]
        result = summarize_source_health(rows)
        self.assertEqual(result["totals"]["malformed"], 0)
        board = result["boards"][0]
        self.assertTrue(board["board"].startswith("workday|"))
        self.assertNotIn("workday-example-co", board["board"])
        self.assertEqual(board["verified"]["successful"], 1)
        self.assertEqual(board["verified"]["errors"], 1)
        self.assertEqual(board["verified"]["latest_returned_count"], 7)

    def test_malformed_and_bad_container_fail_closed(self):
        observations = [
            None, "not-a-dict", {}, {"board": "  "}, {"board": "Board", "status": "unknown"},
            {"board": "Board", "status": "ok", "returned_count": "many"},
        ]
        result = summarize_source_health(observations)
        self.assertEqual(result["totals"]["malformed"], 5)
        self.assertEqual(result["totals"]["boards"], 1)
        board = result["boards"][0]
        self.assertIsNone(board["verified"]["latest_returned_count"])
        self.assertIsNone(board["verified"]["last_success"])
        self.assertIsNone(board["verified"]["duration_seconds"])
        with self.assertRaises(TypeError):
            summarize_source_health({"board": "Board"})

    def test_report_does_not_mutate_observations_or_invent_history(self):
        observations = [{"board": "Board", "status": "ok", "returned_count": 1}]
        before = json.dumps(observations, sort_keys=True)
        first = summarize_source_health(observations)
        second = summarize_source_health(observations)
        self.assertEqual(json.dumps(observations, sort_keys=True), before)
        self.assertEqual(first, second)
        self.assertIsNone(first["boards"][0]["verified"]["last_success"])
        self.assertIsNone(first["boards"][0]["verified"]["duration_seconds"])


    def test_real_scan_rows_derive_empty_and_explicit_rate_limit(self):
        # RATE_LIMITED is an agreed normalized code, not prose inferred from
        # arbitrary exception text; the app must emit it explicitly if wanted.
        rows = [
            {"platform": "workday", "company": "RealCo", "checked_at": "2026-12-13T10:00:00-05:00",
             "status": "success", "listings_found": 0, "error": None},
            {"platform": "workday", "company": "RealCo", "checked_at": "2026-12-14T15:00:00Z",
             "status": "success", "listings_found": 0, "error": None},
            {"platform": "workday", "company": "RateCo", "checked_at": "2026-12-14T15:00:00Z",
             "status": "error", "listings_found": 0, "error": "RATE_LIMITED"},
            {"platform": "workday", "company": "ProseCo", "checked_at": "2026-12-14T15:00:00Z",
             "status": "error", "listings_found": 0, "error": "HTTPError 429: Too Many Requests"},
        ]
        result = summarize_source_health(rows)
        self.assertEqual(result["totals"]["malformed"], 0)
        by_board = {item["board"]: item for item in result["boards"]}
        self.assertEqual(by_board["workday|RealCo"]["verified"]["empty"], 2)
        self.assertEqual(by_board["workday|RealCo"]["verified"]["empty_streak"], 2)
        self.assertEqual(by_board["workday|RateCo"]["verified"]["rate_limited"], 1)
        self.assertEqual(by_board["workday|RateCo"]["verified"]["errors"], 0)
        self.assertEqual(by_board["workday|ProseCo"]["verified"]["errors"], 1)

    def test_tied_timestamps_suppress_chronology_and_are_order_independent(self):
        rows = [
            {"board": "B", "status": "empty", "checked_at": "2026-12-14T10:00:00Z"},
            {"board": "B", "status": "ok", "returned_count": 1, "checked_at": "2026-12-14T10:00:00Z"},
        ]
        first = summarize_source_health(rows)
        second = summarize_source_health(list(reversed(rows)))
        self.assertEqual(first, second)
        self.assertEqual(first["boards"][0]["verified"]["order_source"], "unavailable")
        self.assertIsNone(first["boards"][0]["verified"]["empty_streak"])
        self.assertIsNone(first["boards"][0]["verified"]["latest_returned_count"])

    def test_unhashable_status_and_invalid_timestamps_fail_closed(self):
        result = summarize_source_health([
            {"board": "B", "status": []}, {"board": "B", "status": {}},
            {"board": "B", "status": "ok", "checked_at": "2026-99-99 garbage",
             "returned_count": 1},
        ])
        self.assertEqual(result["totals"]["malformed"], 2)
        self.assertEqual(result["totals"]["boards"], 1)
        self.assertEqual(result["boards"][0]["verified"]["order_source"], "unavailable")

    def test_mixed_type_keys_do_not_crash_the_report(self):
        row = {"board": "B", "status": "ok", 1: "x", "b": "y", "checked_at": "2026-12-14"}
        result = summarize_source_health([row])
        self.assertEqual(result["boards"][0]["verified"]["successful"], 1)
        self.assertEqual(summarize_source_health([row]), result)

    def test_invalid_preferred_key_falls_back_to_persisted_alias(self):
        result = summarize_source_health([
            {"board": "B", "status": "success", "returned_count": None,
             "listings_found": 7, "checked_at": "2026-12-14"},
            {"board": "B", "status": "error", "error_class": None,
             "error": "HTTP_500", "checked_at": "2026-12-15"},
        ])
        verified = result["boards"][0]["verified"]
        self.assertEqual(verified["latest_returned_count"], 7)
        self.assertEqual(verified["errors"], 1)
        self.assertEqual(verified["sample_error_class"], "HTTP_500")


if __name__ == "__main__":
    unittest.main()
