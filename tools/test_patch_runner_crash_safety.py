import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_runner as runner


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PatchRunnerCrashSafetyTests(unittest.TestCase):
    def setup_case(self, root):
        journal_dir = root / "journal"
        journal_dir.mkdir()
        run_dir = journal_dir / "run1"
        run_dir.mkdir()

        source = root / "app.py"
        backup = run_dir / "000.backup"
        original = b"original source\n"
        intended = b"patched source\n"
        source.write_bytes(intended)
        backup.write_bytes(original)

        patch_temp = source.with_name("app.py.run1.patch.tmp")
        patch_temp.write_bytes(intended)

        pending = journal_dir / "pending.json"
        pending.write_text(json.dumps({
            "version": 1,
            "run_id": "run1",
            "state": "prepared",
            "files": [{
                "path": "app.py",
                "backup": "run1/000.backup",
                "backup_sha256": sha(original),
                "original_sha256": sha(original),
                "patched_sha256": sha(intended),
                "patch_temp": "app.py.run1.patch.tmp",
            }],
            "tests": [],
        }))
        return source, patch_temp, pending, journal_dir

    def recover(self, root, journal_dir, pending):
        with patch.object(runner, "ROOT", root), \
             patch.object(runner, "JOURNAL_DIR", journal_dir), \
             patch.object(runner, "PENDING", pending):
            return runner.recover_locked()

    def test_recovery_cleans_recorded_interrupted_patch_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, patch_temp, pending, journal_dir = self.setup_case(root)

            self.recover(root, journal_dir, pending)

            self.assertEqual(source.read_bytes(), b"original source\n")
            self.assertFalse(patch_temp.exists())
            self.assertFalse(pending.exists())
            self.assertEqual(
                len(list(journal_dir.glob("recovered_*.json"))), 1
            )

    def test_recovery_refuses_to_overwrite_unrelated_source_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, patch_temp, pending, journal_dir = self.setup_case(root)
            unrelated = b"user's unrelated edit\n"
            source.write_bytes(unrelated)

            with self.assertRaises(runner.PatchError):
                self.recover(root, journal_dir, pending)

            self.assertEqual(source.read_bytes(), unrelated)
            self.assertTrue(pending.exists())
            self.assertTrue(patch_temp.exists())
            self.assertFalse(list(journal_dir.glob("recovered_*.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
