import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import patch_runner as runner


class PatchRunnerTests(unittest.TestCase):
    def test_digest_is_sha256(self):
        self.assertEqual(
            runner.digest_bytes(b"abc"),
            hashlib.sha256(b"abc").hexdigest(),
        )

    def test_rejects_parent_traversal(self):
        with self.assertRaises(runner.PatchError):
            runner.safe_path("../app.py")

    def test_rejects_absolute_path(self):
        with self.assertRaises(runner.PatchError):
            runner.safe_path(str(Path(tempfile.gettempdir()) / "app.py"))

    def test_rejects_database_target(self):
        with self.assertRaises(runner.PatchError):
            runner.safe_path("jobs.db")

    def test_rejects_runner_self_modification(self):
        data = {
            "version": 1,
            "id": "test-self",
            "files": [{
                "path": "tools/patch_runner.py",
                "expected_sha256": "0" * 64,
                "replacements": [{"old": "a", "new": "b"}],
            }],
            "tests": [{
                "path": "tools/test_example.py",
                "content": "import unittest",
            }],
            "regression_markers": ["REGRESSION:test"],
        }
        with self.assertRaises(runner.PatchError):
            runner.validate_patch(data)

    def test_rejects_existing_test_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "tools").mkdir()
            (root / "tools/test_example.py").write_text("x")
            data = {
                "version": 1,
                "id": "test-existing",
                "files": [{
                    "path": "app.py",
                    "expected_sha256": "0" * 64,
                    "replacements": [{"old": "a", "new": "b"}],
                }],
                "tests": [{
                    "path": "tools/test_example.py",
                    "content": "import unittest",
                }],
                "regression_markers": ["REGRESSION:test"],
            }
            with patch.object(runner, "ROOT", root):
                with self.assertRaises(runner.PatchError):
                    runner.validate_patch(data)

    def test_rejects_duplicate_source_anchors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "app.py").write_text("x = 1\nx = 1\n")
            with patch.object(runner, "ROOT", root):
                with self.assertRaises(runner.PatchError):
                    runner.apply_to_copy(root, {
                        "files": [{
                            "path": "app.py",
                            "replacements": [{"old": "x = 1", "new": "x = 2"}],
                        }],
                        "tests": [],
                    })

    def test_rejects_missing_source_anchor(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "app.py").write_text("x = 1\n")
            with patch.object(runner, "ROOT", root):
                with self.assertRaises(runner.PatchError):
                    runner.apply_to_copy(root, {
                        "files": [{
                            "path": "app.py",
                            "replacements": [{"old": "missing", "new": "x"}],
                        }],
                        "tests": [],
                    })

    def test_patch_schema_requires_regression_markers(self):
        data = {
            "version": 1,
            "id": "test-schema",
            "files": [{
                "path": "app.py",
                "expected_sha256": "0" * 64,
                "replacements": [{"old": "a", "new": "b"}],
            }],
            "tests": [{
                "path": "tools/test_example.py",
                "content": "import unittest",
            }],
            "regression_markers": [],
        }
        with self.assertRaises(runner.PatchError):
            runner.validate_patch(data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
