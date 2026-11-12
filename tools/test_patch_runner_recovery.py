import hashlib
from contextlib import ExitStack
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import patch_runner as runner


class PatchRunnerRecoveryTests(unittest.TestCase):
    def setup_recovery(self, root):
        journal_dir = root / "journal"
        journal_dir.mkdir()
        run_dir = journal_dir / "run1"
        run_dir.mkdir()
        source = root / "app.py"
        source.write_text("new source\n")
        backup = run_dir / "000.backup"
        backup.write_text("original source\n")
        test_file = root / "tools/test_new.py"
        test_file.parent.mkdir()
        test_file.write_text("expected test\n")
        temp = test_file.with_name(test_file.name + ".patch.tmp")

        record = {
            "version": 1,
            "run_id": "run1",
            "state": "prepared",
            "files": [{
                "path": "app.py",
                "backup": "run1/000.backup",
                "backup_sha256": hashlib.sha256(
                    backup.read_bytes()
                ).hexdigest(),
                "original_sha256": hashlib.sha256(
                    b"original source\n"
                ).hexdigest(),
                "patched_sha256": hashlib.sha256(
                    b"new source\n"
                ).hexdigest(),
                "patch_temp": "app.py.run1.patch.tmp",
            }],
            "tests": [{
                "path": "tools/test_new.py",
                "temp": "tools/test_new.py.patch.tmp",
                "expected_sha256": hashlib.sha256(
                    b"expected test\n"
                ).hexdigest(),
            }],
        }
        pending = journal_dir / "pending.json"
        pending.write_text(json.dumps(record))
        return source, test_file, temp, journal_dir, pending

    def test_recovery_restores_source_and_removes_created_test(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, test_file, temp, journal_dir, pending = (
                self.setup_recovery(root)
            )
            temp.write_text("expected test\n")

            with patch.object(runner, "ROOT", root), \
                 patch.object(runner, "JOURNAL_DIR", journal_dir), \
                 patch.object(runner, "PENDING", pending):
                result = runner.recover_locked()

            self.assertEqual(source.read_text(), "original source\n")
            self.assertFalse(test_file.exists())
            self.assertFalse(temp.exists())
            self.assertFalse(pending.exists())
            self.assertIn("rolled back and verified", result)

    def test_recovery_preserves_unexpected_test_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, test_file, temp, journal_dir, pending = (
                self.setup_recovery(root)
            )
            test_file.write_text("unexpected user content")

            with patch.object(runner, "ROOT", root), \
                 patch.object(runner, "JOURNAL_DIR", journal_dir), \
                 patch.object(runner, "PENDING", pending):
                with self.assertRaises(runner.PatchError):
                    runner.recover_locked()

            self.assertEqual(source.read_text(), "new source\n")
            self.assertEqual(
                test_file.read_text(), "unexpected user content"
            )
            self.assertTrue(pending.exists())

    def test_database_change_rolls_back_source_and_created_test(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / "tools"
            tools.mkdir()
            journal_dir = tools / "patch_journal"
            journal_dir.mkdir()
            pending = journal_dir / "pending.json"
            source = root / "app.py"
            source.write_text("old = 1\n")
            db = root / "jobs.db"
            db.write_text("database baseline")

            patch_data = {
                "id": "db-guard-test",
                "files": [{
                    "path": "app.py",
                    "expected_sha256": hashlib.sha256(
                        b"old = 1\n"
                    ).hexdigest(),
                    "replacements": [{
                        "old": "old = 1",
                        "new": "old = 2",
                    }],
                }],
                "tests": [{
                    "path": "tools/test_new.py",
                    "content": "import unittest\n",
                }],
            }
            real_digest = runner.digest_file

            def changed_database_digest(path):
                if Path(path) == db:
                    return "changed-during-commit"
                return real_digest(path)

            with patch.object(runner, "ROOT", root), \
                 patch.object(runner, "JOURNAL_DIR", journal_dir), \
                 patch.object(runner, "PENDING", pending), \
                 patch.object(
                     runner, "digest_file",
                     side_effect=changed_database_digest
                 ):
                with self.assertRaisesRegex(
                    runner.PatchError, "Production database changed"
                ):
                    runner.commit_locked(
                        patch_data, "a" * 64,
                        hashlib.sha256(db.read_bytes()).hexdigest()
                    )

            self.assertEqual(source.read_text(), "old = 1\n")
            self.assertFalse((tools / "test_new.py").exists())
            self.assertFalse(pending.exists())
            self.assertTrue(list(journal_dir.glob("recovered_*.json")))


    def test_backup_fsync_failure_cleans_orphan_run_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal_dir = root / "tools" / "patch_journal"
            journal_dir.mkdir(parents=True)
            pending = journal_dir / "pending.json"
            source = root / "app.py"
            original = b"value = 1\\n"
            source.write_bytes(original)

            patch_data = {
                "id": "preparation-failure-cleanup",
                "files": [{
                    "path": "app.py",
                    "expected_sha256": hashlib.sha256(
                        original
                    ).hexdigest(),
                    "replacements": [{
                        "old": "value = 1",
                        "new": "value = 2",
                    }],
                }],
                "tests": [],
            }

            with ExitStack() as stack:
                stack.enter_context(patch.object(runner, "ROOT", root))
                stack.enter_context(
                    patch.object(runner, "JOURNAL_DIR", journal_dir)
                )
                stack.enter_context(patch.object(runner, "PENDING", pending))
                stack.enter_context(
                    patch.object(
                        runner, "fsync_file",
                        side_effect=OSError(
                            "injected backup fsync failure"
                        ),
                    )
                )
                with self.assertRaisesRegex(
                    OSError, "injected backup fsync failure"
                ):
                    runner.commit_locked(
                        patch_data, "a" * 64, "unused"
                    )

            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(pending.exists())
            self.assertEqual(
                [path for path in journal_dir.iterdir() if path.is_dir()],
                [],
                "Preparation failure left an orphan run directory",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
