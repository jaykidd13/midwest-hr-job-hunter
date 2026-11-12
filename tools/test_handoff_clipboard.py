import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "argv", ["handoff"]):
    import handoff

class ClipboardTests(unittest.TestCase):
    @patch("subprocess.run")
    @patch("shutil.which", return_value="/usr/bin/termux-clipboard-set")
    def test_copies_complete_report(self, which, run):
        report = "complete report\nwith all sections"
        result = handoff.copy_to_clipboard(report)
        self.assertEqual(result, (True, "copied"))
        run.assert_called_once_with(
            ["/usr/bin/termux-clipboard-set"],
            input=report + "\n",
            text=True,
            check=True,
            timeout=10,
            stdout=-3,
            stderr=-1,
        )

    @patch("subprocess.run")
    @patch("shutil.which", return_value=None)
    def test_missing_clipboard_command_fails_safely(self, which, run):
        result = handoff.copy_to_clipboard("report")
        self.assertEqual(result, (False, "termux-clipboard-set not found"))
        run.assert_not_called()

    @patch("subprocess.run", side_effect=OSError("clipboard unavailable"))
    @patch("shutil.which", return_value="/usr/bin/termux-clipboard-set")
    def test_clipboard_error_fails_safely(self, which, run):
        result = handoff.copy_to_clipboard("report")
        self.assertFalse(result[0])
        self.assertIn("OSError", result[1])

if __name__ == "__main__":
    unittest.main()
