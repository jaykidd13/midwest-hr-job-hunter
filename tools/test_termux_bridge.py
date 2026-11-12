import unittest

import termux_bridge


class TermuxBridgeValidationTests(unittest.TestCase):
    def test_extracts_structured_request(self):
        body = (
            "Please run this.\n"
            + termux_bridge.REQUEST_MARKER
            + '\n```json\n{"id":"check_1","action":"status","args":{}}\n```'
        )
        self.assertEqual(
            termux_bridge.extract_request(body),
            {"id": "check_1", "action": "status", "args": {}},
        )

    def test_ignores_comments_without_request_marker(self):
        self.assertIsNone(termux_bridge.extract_request("ordinary comment"))

    def test_rejects_unknown_action(self):
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            termux_bridge.validate_request({"id": "x1", "action": "shell", "args": {}})

    def test_rejects_invalid_request_id(self):
        with self.assertRaisesRegex(ValueError, "Invalid request id"):
            termux_bridge.validate_request({"id": "../bad", "action": "status", "args": {}})

    def test_accepts_status_without_arguments(self):
        self.assertEqual(
            termux_bridge.validate_request({"id": "x1", "action": "status", "args": {}}),
            ("status", {}),
        )

    def test_rejects_arguments_for_status(self):
        with self.assertRaisesRegex(ValueError, "does not accept arguments"):
            termux_bridge.validate_request({"id": "x1", "action": "status", "args": {"cmd": "whoami"}})

    def test_allows_inspection_of_project_source(self):
        action, args = termux_bridge.validate_request(
            {"id": "x2", "action": "inspect", "args": {"path": "app.py"}}
        )
        self.assertEqual(action, "inspect")
        self.assertEqual(args, {"path": "app.py"})

    def test_rejects_database_inspection(self):
        with self.assertRaisesRegex(ValueError, "inspection allowlist"):
            termux_bridge.validate_request(
                {"id": "x3", "action": "inspect", "args": {"path": "jobs.db"}}
            )

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "inspection allowlist"):
            termux_bridge.validate_request(
                {"id": "x4", "action": "inspect", "args": {"path": "tools/../../etc/passwd"}}
            )

    def test_rejects_absolute_paths(self):
        with self.assertRaisesRegex(ValueError, "relative project file"):
            termux_bridge.validate_request(
                {"id": "x5", "action": "inspect", "args": {"path": "/etc/passwd"}}
            )


    def test_summarizes_successful_suite_compactly(self):
        output = "test_one ... ok\n\nRan 154 tests in 1.23s\n\nOK\n"
        self.assertEqual(
            termux_bridge.summarize_test_output(0, output),
            "Full suite: PASS\nTests run: 154\nDuration: 1.23s\n",
        )

    def test_failure_summary_preserves_failure_names_and_details(self):
        output = (
            "FAIL: test_example (test_sample.SampleTests.test_example)\n"
            "AssertionError: expected value\n"
            "Ran 2 tests in 0.01s\n"
            "FAILED (failures=1)\n"
        )
        summary = termux_bridge.summarize_test_output(1, output)
        self.assertIn("Full suite: FAIL", summary)
        self.assertIn("Tests run: 2", summary)
        self.assertIn("test_example", summary)
        self.assertIn("AssertionError: expected value", summary)


if __name__ == "__main__":
    unittest.main()
