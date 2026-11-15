import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXPORTER = Path(__file__).with_name("export_llm_handoff.py")


class HandoffExportTest(unittest.TestCase):
    def test_authoritative_documents_and_safe_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "PROJECT_OBJECTIVES.md").write_text(
                "# Current objectives\nSalary lower endpoint rule: 140000\n",
                encoding="utf-8")
            (root / "CLAUDE.md").write_text(
                "# Current review instructions\nInspect callers and test behavior.\n",
                encoding="utf-8")
            (root / "app.py").write_text(
                'API_KEY = "secret-value-for-test"\n',
                encoding="utf-8")
            (root / "LLM_HANDOFF_2026-11-08.txt").write_text(
                "OBSOLETE HISTORICAL CONTENT MUST NOT BE COPIED",
                encoding="utf-8")
            (root / "next_fix_audit.txt").write_text(
                "OBSOLETE SALARY CEILING AND HARD RELOCATION GATE",
                encoding="utf-8")
            (root / "app.py.before_test.py").write_text(
                "OBSOLETE BACKUP SOURCE",
                encoding="utf-8")
            (root / "old_notes.bak").write_text(
                "OBSOLETE BACKUP NOTES",
                encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(EXPORTER)],
                cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

            output = (root / "LLM_HANDOFF.txt").read_text(encoding="utf-8")
            self.assertIn(
                "\\n\\n" + "=" * 78 + "\\nAUTHORITATIVE DOCUMENT: PROJECT_OBJECTIVES.md\\n",
                output
            )
            self.assertNotIn(
                "\\\\n\\\\n" + "=" * 78,
                output
            )
            self.assertIn("AUTHORITATIVE DOCUMENT: PROJECT_OBJECTIVES.md", output)
            self.assertIn("Salary lower endpoint rule: 140000", output)
            self.assertIn("AUTHORITATIVE DOCUMENT: CLAUDE.md", output)
            self.assertIn("Inspect callers and test behavior.", output)
            self.assertIn("FILE: app.py", output)
            self.assertIn("[REDACTED]", output)
            self.assertNotIn("secret-value-for-test", output)
            self.assertNotIn("OBSOLETE HISTORICAL CONTENT", output)
            self.assertNotIn("OBSOLETE SALARY CEILING", output)
            self.assertNotIn("OBSOLETE BACKUP SOURCE", output)
            self.assertNotIn("OBSOLETE BACKUP NOTES", output)
            self.assertNotIn("FILE: next_fix_audit.txt", output)
            self.assertNotIn("FILE: app.py.before_test.py", output)
            self.assertNotIn("FILE: old_notes.bak", output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
