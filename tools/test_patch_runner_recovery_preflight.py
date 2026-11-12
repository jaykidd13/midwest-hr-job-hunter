import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_runner as runner


class RecoveryPreflightTests(unittest.TestCase):
    def test_unexpected_test_content_prevents_all_recovery_mutations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal_dir = root / "journal"
            journal_dir.mkdir()
            run_dir = journal_dir / "run1"
            run_dir.mkdir()

            source = root / "app.py"
            source.write_text("new source\n")
            backup = run_dir / "000.backup"
            backup.write_text("original source\n")

            test_file = root / "tools" / "test_new.py"
            test_file.parent.mkdir()
            test_file.write_text("unexpected user content")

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
