import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import termux_bridge


class ProjectPythonSelectionTests(unittest.TestCase):
    def test_prefers_project_virtual_environment_interpreter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            interpreter = root / ".venv" / "bin" / "python"
            interpreter.parent.mkdir(parents=True)
            interpreter.write_text("#!/bin/sh\\n", encoding="utf-8")
            interpreter.chmod(0o755)
            with patch.object(termux_bridge, "ROOT", root):
                self.assertEqual(termux_bridge.project_python(), str(interpreter))

    def test_falls_back_to_running_interpreter_when_venv_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(termux_bridge, "ROOT", Path(directory)):
                with patch.object(termux_bridge.sys, "executable", "/system/python"):
                    self.assertEqual(termux_bridge.project_python(), "/system/python")


if __name__ == "__main__":
    unittest.main()
