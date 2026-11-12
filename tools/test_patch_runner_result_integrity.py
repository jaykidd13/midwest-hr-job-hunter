import tempfile
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import patch_runner as runner


class PatchRunnerResultIntegrityTests(unittest.TestCase):
    def test_rejects_marker_printed_outside_assertion_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tools = root / "tools"
            tools.mkdir()
            shutil.copy2(
                Path(runner.__file__).with_name("patch_test_results.py"),
                tools / "patch_test_results.py",
            )
            test_file = tools / "test_probe.py"
            test_file.write_text(
                "import unittest\n"
                "class Probe(unittest.TestCase):\n"
                "    def test_failure(self):\n"
                "        print('REGRESSION: expected marker')\n"
                "        self.fail('unrelated assertion failure')\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            )
            patch_data = {
                "tests": [{"path": "tools/test_probe.py"}],
                "regression_markers": ["REGRESSION: expected marker"],
            }
            with patch.object(runner, "ROOT", root):
                with self.assertRaises(runner.PatchError):
                    runner.run_regressions(root, patch_data, True)

    def test_rejects_skipped_tests_in_full_suite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tools = root / "tools"
            tools.mkdir()
            shutil.copy2(
                Path(runner.__file__).with_name("patch_test_results.py"),
                tools / "patch_test_results.py",
            )
            (tools / "test_probe.py").write_text(
                "import unittest\n"
                "class Probe(unittest.TestCase):\n"
                "    @unittest.skip('must not be silently accepted')\n"
                "    def test_skipped(self):\n"
                "        pass\n"
            )
            with self.assertRaises(runner.PatchError):
                runner.run_full_suite(root)


if __name__ == "__main__":
    unittest.main(verbosity=2)
