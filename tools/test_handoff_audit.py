import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
with patch.object(sys, "argv", ["handoff"]):
    import handoff


class HandoffAuditTests(unittest.TestCase):
    def test_audit_report_collects_live_sources_and_read_only_db(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "app.py").write_text(
                "def batch_verify_regional_employers():\n"
                "    return 'verification route'\n",
                encoding="utf-8",
            )
            (root / "discovery.py").write_text(
                "def verify_board_feed(board):\n"
                "    return {'verified': True}\n"
                "def fetch_phenom(board):\n"
                "    return []\n",
                encoding="utf-8",
            )
            (root / "employer_research.py").write_text(
                "def research_career_page(url):\n"
                "    return {}\n",
                encoding="utf-8",
            )
            (root / "career_discovery.py").write_text(
                "def discover_career_page(company):\n"
                "    return {}\n",
                encoding="utf-8",
            )
            (root / "job_boards.json").write_text(
                '[{"company":"Example","platform":"greenhouse",'
                '"token":"secret-token","active":true}]',
                encoding="utf-8",
            )
            (root / "regional_employer_targets.json").write_text(
                '{"targets":[{"company":"Example","status":"ats_identified"}]}',
                encoding="utf-8",
            )
            (root / "templates").mkdir()
            (root / "static/js").mkdir(parents=True)
            (root / "templates/regional_employers.html").write_text(
                '<select name="industry"></select>', encoding="utf-8"
            )
            (root / "templates/index.html").write_text(
                '<select name="country"></select>', encoding="utf-8"
            )
            (root / "static/js/ui.js").write_text(
                'button.addEventListener("click", handler);',
                encoding="utf-8",
            )
            db = root / "jobs.db"
            with sqlite3.connect(db) as con:
                con.executescript("""
                    CREATE TABLE jobs (
                        id INTEGER, company TEXT, title TEXT,
                        location TEXT, decision TEXT, salary_status TEXT,
                        is_active INTEGER, discovery_platform TEXT,
                        discovery_token TEXT, source_type TEXT,
                        canonical_url TEXT
                    );
                    INSERT INTO jobs VALUES
                    (1,'Example','HR Generalist','Toledo','qualified',
                     'pass',1,'greenhouse','secret-token',
                     'Direct employer API','https://example.com/job/1');
                    CREATE TABLE employer_scan_history (
                        platform TEXT, token TEXT, company TEXT,
                        last_checked TEXT, status TEXT,
                        listings_found INTEGER, error TEXT
                    );
                    INSERT INTO employer_scan_history VALUES
                    ('greenhouse','secret-token','Example','2026-11-11',
                     'success',1,'');
                    CREATE TABLE employer_scan_runs (
                        id INTEGER, platform TEXT, token TEXT,
                        company TEXT, checked_at TEXT, status TEXT,
                        listings_found INTEGER, error TEXT
                    );
                    INSERT INTO employer_scan_runs VALUES
                    (1,'greenhouse','secret-token','Example',
                     '2026-11-11','success',1,'');
                """)

            with patch.object(handoff, "ROOT", root), patch.object(
                handoff, "parts", []
            ):
                report = handoff.build_audit_report()

            self.assertIn("batch_verify_regional_employers", report)
            self.assertIn("verify_board_feed", report)
            self.assertIn("fetch_phenom", report)
            self.assertIn("PER-BOARD JOB YIELD", report)
            self.assertIn("Example", report)
            self.assertNotIn("secret-token", report)
            self.assertIn("[REDACTED]", report)
            self.assertIn("regional_employers.html", report)
            self.assertIn("static/js/ui.js", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
