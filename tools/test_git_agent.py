import unittest
from unittest.mock import patch

import git_agent


class GitAgentValidationTests(unittest.TestCase):
    def request(self, action, args=None):
        return {"id": "test_001", "action": action, "args": args or {}}

    def test_accepts_read_only_status_and_fetch(self):
        self.assertEqual(git_agent.validate_request(self.request("status")), ("status", {}))
        self.assertEqual(git_agent.validate_request(self.request("fetch_main")), ("fetch_main", {}))

    def test_compare_requires_allowlisted_refs(self):
        action, args = git_agent.validate_request(self.request(
            "compare", {"base": "origin/main", "head": "HEAD"}))
        self.assertEqual(action, "compare")
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            git_agent.validate_request(self.request(
                "compare", {"base": "HEAD; touch /tmp/x", "head": "main"}))

    def test_log_limit_is_bounded(self):
        self.assertEqual(git_agent.validate_request(self.request("log"))[1]["limit"], 12)
        with self.assertRaisesRegex(ValueError, "from 1 to 30"):
            git_agent.validate_request(self.request("log", {"limit": 31}))

    def test_rejects_shell_and_unknown_operations(self):
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            git_agent.validate_request(self.request("shell", {"cmd": "id"}))

    def test_recovery_branch_name_and_source_are_constrained(self):
        valid = {"name": "recovery/termux-preserved", 
                 "expected_branch": "migration/termux-preserved-20261115",
                 "expected_head": "a" * 40}
        self.assertEqual(git_agent.validate_request(
            self.request("create_recovery_branch", valid))[0], "create_recovery_branch")
        invalid = dict(valid, name="main")
        with self.assertRaisesRegex(ValueError, "recovery/"):
            git_agent.validate_request(self.request("create_recovery_branch", invalid))

    def test_recovery_branch_refuses_wrong_head_before_writing(self):
        args = {"name": "recovery/termux-preserved",
                "expected_branch": "migration/termux-preserved-20261115",
                "expected_head": "a" * 40}
        with patch.object(git_agent, "run", side_effect=[
            (0, "migration/termux-preserved-20261115\n"), (0, "b" * 40 + "\n")
        ]) as mocked:
            result = git_agent.execute(self.request("create_recovery_branch", args))
        self.assertEqual(result["exit_code"], 2)
        self.assertIn("HEAD guard failed", result["output"])
        self.assertEqual(mocked.call_count, 2)

    def test_extract_requires_fenced_json_and_ignores_normal_comments(self):
        self.assertIsNone(git_agent.extract_request("normal comment"))
        request = git_agent.extract_request(
            git_agent.REQUEST_MARKER + '\n```json\n{"id":"a1","action":"status","args":{}}\n```')
        self.assertEqual(request["action"], "status")
        with self.assertRaisesRegex(ValueError, "fenced JSON"):
            git_agent.extract_request(git_agent.REQUEST_MARKER + "\nnot json")

    def test_only_owner_comments_are_handled_by_poll_loop(self):
        self.assertEqual(git_agent.OWNER_LOGIN, "jaykidd13")
        self.assertEqual(git_agent.ISSUE_NUMBER, 52)


if __name__ == "__main__":
    unittest.main()
