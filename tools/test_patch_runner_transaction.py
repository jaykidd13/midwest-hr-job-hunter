import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import patch_runner as runner


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PatchRunnerTransactionTests(unittest.TestCase):
    def setup_project(self, root):
        tools = root / "tools"
        tools.mkdir()
        journal = tools / "patch_journal"
        journal.mkdir()
        return tools, journal, journal / "pending.json"

    def source_record(self, path, original, old, new):
        return {
            "path": path,
            "expected_sha256": sha(original),
            "replacements": [{"old": old, "new": new}],
        }

    def test_partial_source_commit_failure_restores_every_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, journal, pending = self.setup_project(root)
            first = root / "first.py"
            second = root / "second.py"
            first.write_bytes(b"value = 1\n")
            second.write_bytes(b"value = 10\n")

            patch_data = {
                "id": "partial-commit-test",
                "files": [
                    self.source_record(
                        "first.py", b"value = 1\n", "value = 1", "value = 2"
                    ),
                    self.source_record(
                        "second.py", b"value = 10\n",
                        "value = 10", "value = 20"
                    ),
                ],
                "tests": [],
            }

            real_replace = runner.os.replace
            injected = {"done": False}

            def fail_second_source_once(source, destination):
                if (
                    Path(destination) == second
                    and str(source).endswith(".patch.tmp")
                    and not injected["done"]
                ):
                    injected["done"] = True
                    raise OSError("injected second source replacement failure")
                return real_replace(source, destination)

            with patch.object(runner, "ROOT", root), \
                 patch.object(runner, "JOURNAL_DIR", journal), \
                 patch.object(runner, "PENDING", pending), \
                 patch.object(
                     runner.os, "replace",
                     side_effect=fail_second_source_once
                 ):
                with self.assertRaisesRegex(
                    OSError, "injected second source replacement failure"
                ):
                    runner.commit_locked(patch_data, "a" * 64, "MISSING")

            self.assertTrue(injected["done"])
            self.assertEqual(first.read_bytes(), b"value = 1\n")
            self.assertEqual(second.read_bytes(), b"value = 10\n")
            self.assertFalse(pending.exists())
            self.assertEqual(len(list(journal.glob("recovered_*.json"))), 1)
            self.assertEqual(list(root.glob("*.patch.tmp")), [])

    def test_successful_commit_installs_changes_and_archives_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools, journal, pending = self.setup_project(root)
            source = root / "app.py"
            original = b"value = 1\n"
            source.write_bytes(original)
            test_path = tools / "test_new.py"
            test_content = "def test_new_behavior():\n    assert True\n"

            patch_data = {
                "id": "successful-commit-test",
                "files": [
                    self.source_record(
                        "app.py", original, "value = 1", "value = 2"
                    )
                ],
                "tests": [{
                    "path": "tools/test_new.py",
                    "content": test_content,
                }],
            }

            with patch.object(runner, "ROOT", root), \
                 patch.object(runner, "JOURNAL_DIR", journal), \
                 patch.object(runner, "PENDING", pending):
                run_id = runner.commit_locked(
                    patch_data, "b" * 64, "MISSING"
                )

            self.assertEqual(source.read_bytes(), b"value = 2\n")
            self.assertEqual(test_path.read_text(), test_content)
            self.assertFalse(pending.exists())

            archives = list(journal.glob("committed_*.json"))
            self.assertEqual(len(archives), 1)
            self.assertEqual(archives[0].name, f"committed_{run_id}.json")

            archived = json.loads(archives[0].read_text())
            self.assertEqual(archived["state"], "committed")
            self.assertEqual(archived["run_id"], run_id)

            backup = journal / run_id / "000.backup"
            self.assertTrue(backup.is_file())
            self.assertEqual(backup.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
