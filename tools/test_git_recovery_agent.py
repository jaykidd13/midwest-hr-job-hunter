import unittest
from unittest.mock import patch

import git_recovery_agent


class RecoveryAgentPollingTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
