import unittest
from unittest.mock import patch

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import git_recovery_agent


class RecoveryAgentPollingTests(unittest.TestCase):

    def test_call_can_preserve_complete_large_api_response(self):
        from types import SimpleNamespace
        payload = "[" + (" " * 15000) + "]"
        completed = SimpleNamespace(returncode=0, stdout=payload)
        with patch.object(git_recovery_agent.subprocess, "run", return_value=completed):
            code, output = git_recovery_agent.call(["gh", "api", "endpoint"], max_output=20000)
        self.assertEqual(code, 0)
        self.assertEqual(output, payload)

    def test_gh_requests_large_output_limit_for_api_payloads(self):
        with patch.object(git_recovery_agent, "call", return_value=(0, "[]")) as mocked:
            self.assertEqual(git_recovery_agent.gh("endpoint"), "[]")
        mocked.assert_called_once_with(
            ["gh", "api", "endpoint"], timeout=60, max_output=2_000_000
        )

    def test_poll_uses_single_page_issue_comment_endpoint(self):
        with patch.object(git_recovery_agent, "gh", return_value="[]") as mocked:
            git_recovery_agent.poll(set())
        mocked.assert_called_once_with(
            "repos/jaykidd13/midwest-hr-job-hunter/issues/55/comments?per_page=100"
        )

    def test_poll_reports_empty_github_response_clearly(self):
        with patch.object(git_recovery_agent, "gh", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "returned an empty response"):
                git_recovery_agent.poll(set())

    def test_poll_reports_non_json_github_response(self):
        with patch.object(git_recovery_agent, "gh", return_value="Bad Gateway"):
            with self.assertRaisesRegex(RuntimeError, "not valid JSON"):
                git_recovery_agent.poll(set())


    def test_legacy_function_reads_unbounded_source_before_ast_parse(self):
        source = "def posting_age_days(value, now=None):\n    return 0\n" + ("# preserved source\n" * 2000)
        with patch.object(git_recovery_agent, "call", return_value=(0, source)) as mocked:
            code, snippet = git_recovery_agent.execute("legacy_function", {"name": "posting_age_days"})
        self.assertEqual(code, 0)
        self.assertEqual(snippet, "def posting_age_days(value, now=None):\n    return 0")
        mocked.assert_called_once_with(
            ["git", "show", f"{git_recovery_agent.LEGACY}:app.py"],
            timeout=60,
            max_output=0,
        )



if __name__ == "__main__":
    unittest.main(verbosity=2)
