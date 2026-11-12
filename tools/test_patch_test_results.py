import unittest

import patch_test_results as results


def make_probe_suite():
    class ProbeTests(unittest.TestCase):
        def test_success(self):
            self.assertTrue(True)

        def test_failure(self):
            self.assertEqual(1, 2, "REGRESSION: actual assertion marker")

        def test_error(self):
            raise RuntimeError("probe runtime error")

        @unittest.skip("probe skip")
        def test_skip(self):
            pass

        @unittest.expectedFailure
        def test_expected_failure(self):
            self.assertEqual(1, 2)

        @unittest.expectedFailure
        def test_unexpected_success(self):
            self.assertTrue(True)

    return unittest.defaultTestLoader.loadTestsFromTestCase(ProbeTests)


class PatchTestResultsTests(unittest.TestCase):
    def test_captures_all_six_outcomes(self):
        payload = results.run_suite(make_probe_suite())
        results.validate_result(payload)

        outcomes = {record["outcome"] for record in payload["records"]}
        self.assertEqual(
            outcomes,
            {
                "success",
                "failure",
                "error",
                "skipped",
                "expected_failure",
                "unexpected_success",
            },
        )
        self.assertEqual(payload["tests_run"], 6)
        self.assertEqual(len(payload["records"]), 6)

    def test_failure_detail_contains_actual_assertion_marker(self):
        payload = results.run_suite(make_probe_suite())
        failures = [
            record for record in payload["records"]
            if record["id"].endswith(".test_failure")
        ]
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["outcome"], "failure")
        self.assertIn(
            "REGRESSION: actual assertion marker",
            failures[0]["detail"],
        )

    def test_rejects_duplicate_test_ids(self):
        payload = {
            "tests_run": 2,
            "records": [
                {"id": "test_a.Case.test_one", "outcome": "success", "detail": ""},
                {"id": "test_a.Case.test_one", "outcome": "success", "detail": ""},
            ],
        }
        with self.assertRaises(results.ResultIntegrityError):
            results.validate_result(payload)

    def test_rejects_incomplete_results(self):
        payload = {
            "tests_run": 2,
            "records": [
                {"id": "test_a.Case.test_one", "outcome": "success", "detail": ""},
            ],
        }
        with self.assertRaises(results.ResultIntegrityError):
            results.validate_result(payload)

    def test_rejects_unknown_outcome(self):
        payload = {
            "tests_run": 1,
            "records": [
                {"id": "test_a.Case.test_one", "outcome": "passed-ish", "detail": ""},
            ],
        }
        with self.assertRaises(results.ResultIntegrityError):
            results.validate_result(payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
