#!/usr/bin/env python3
"""Add salary_verification to dashboard headline counts."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, traceback
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd().resolve()
TARGET = ROOT / "templates" / "index.html"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_DIR = ROOT / "backups" / ("count_fix_" + STAMP)
TEST_FILE_NAME = "test_count_headline.py"

OLD = """<div class="stat"><b>{{ counts.get('reject',0) }}</b>Rejected</div>
<div class="stat"><b>{{ salary_counts.get('overlap',0) }}</b>Salary Overlap</div>"""

NEW = """<div class="stat"><b>{{ counts.get('reject',0) }}</b>Rejected</div>
<div class="stat"><b>{{ counts.get('salary_verification',0) }}</b>Salary Verification</div>
<div class="stat"><b>{{ salary_counts.get('overlap',0) }}</b>Salary Overlap</div>"""

TEST_SRC = r'''import re, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import app as appmod

class HeadlineCountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "t.db"
        self.p1 = patch.object(appmod, "DB", self.db)
        self.p2 = patch.object(appmod, "load_boards", return_value=[])
        self.p1.start(); self.p2.start()
        appmod.init_db()
        appmod.app.config["TESTING"] = True
        self.client = appmod.app.test_client()

    def tearDown(self):
        self.p2.stop(); self.p1.stop(); self.tmp.cleanup()

    def _add(self, decision, salary_status, score=75):
        row = dict(
            title="HR Generalist", company="Acme", location="Lansing, MI",
            salary="$80,000 - $95,000", employment_type="Full-time",
            source="Test", url="https://example.com/j/%d" % id(row if False else decision + salary_status),
            canonical_url="https://example.com/j/%d" % hash((decision, salary_status, id(self))),
            description="hr generalist employee relations",
            score=score, decision=decision, salary_status=salary_status,
            reasons="[]", gaps="[]", discovery_platform=None,
            discovery_token=None, is_active=1,
        )
        cols = ",".join(row)
        marks = ",".join("?" * len(row))
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO jobs (" + cols + ") VALUES (" + marks + ")", list(row.values()))
        con.commit(); con.close()

    def test_salary_verification_headline_present_and_counted(self):
        self._add("salary_verification", "verify")
        self._add("salary_verification", "verify")
        self._add("reject", "reject")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Salary Verification", html)
        # The number next to the Salary Verification label must be 2.
        m = re.search(r'<b>(\d+)</b>Salary Verification', html)
        self.assertIsNotNone(m, "Salary Verification headline not found")
        self.assertEqual(m.group(1), "2", "Salary Verification count wrong")

if __name__ == "__main__":
    unittest.main(verbosity=2)
'''

def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def atomic_write(path, content):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try: os.unlink(tmp)
            except OSError: pass

def restore_and_verify(pre_sha, backup):
    if not backup.exists():
        print("ROLLBACK FAILURE: backup missing."); return False
    atomic_write(TARGET, backup.read_text(encoding="utf-8"))
    if sha256(TARGET) == pre_sha:
        print(f"ROLLBACK OK: restored sha256 {pre_sha}"); return True
    print("ROLLBACK FAILURE: restored hash mismatch."); return False

def main():
    pre_sha = sha256(TARGET)
    source = TARGET.read_text(encoding="utf-8")
    if source.count(OLD) != 1:
        sys.exit(f"STOP: OLD block appears {source.count(OLD)} times, expected 1.")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / "index.html"
    shutil.copy2(TARGET, backup)
    if sha256(backup) != pre_sha:
        sys.exit("STOP: backup hash mismatch.")
    (BACKUP_DIR / "manifest.json").write_text(json.dumps({
        "target": "templates/index.html", "pre_sha256": pre_sha,
        "pre_mtime": TARGET.stat().st_mtime,
        "backup": str(backup.relative_to(ROOT)),
    }, indent=2))
    print(f"Backup verified: {backup.relative_to(ROOT)} sha256 {pre_sha}")

    patched = source.replace(OLD, NEW, 1)

    try:
        atomic_write(TARGET, patched)
        print("Patched templates/index.html")

        with tempfile.TemporaryDirectory() as tmpdir:
            stage = Path(tmpdir) / "project"
            ignore = shutil.ignore_patterns("*.db", "*.sqlite", "backups",
                                             "__pycache__", ".git", ".env*",
                                             "*.pyc", "*.log")
            shutil.copytree(ROOT, stage, ignore=ignore, dirs_exist_ok=True)
            (stage / "templates" / "index.html").write_text(patched, encoding="utf-8")
            tools = stage / "tools"; tools.mkdir(exist_ok=True)
            (tools / TEST_FILE_NAME).write_text(TEST_SRC, encoding="utf-8")
            env = os.environ.copy(); env["PYTHONPATH"] = str(stage)
            r = subprocess.run(
                [sys.executable, "-m", "unittest", "discover",
                 "-s", str(tools), "-p", TEST_FILE_NAME, "-v"],
                cwd=str(stage), capture_output=True, text=True, env=env)
            print(r.stdout); print(r.stderr)
            if r.returncode != 0:
                raise RuntimeError(f"test exit code {r.returncode}")
    except BaseException as exc:
        print(f"\nFAILURE: {exc!r}")
        traceback.print_exc()
        return 1 if restore_and_verify(pre_sha, backup) else 2

    print("\nPATCH APPLIED AND TESTS PASSED.")
    print(f"Backup: {backup.relative_to(ROOT)}")
    print(f"To undo: cp {backup.relative_to(ROOT)} templates/index.html")
    return 0

if __name__ == "__main__":
    sys.exit(main())
