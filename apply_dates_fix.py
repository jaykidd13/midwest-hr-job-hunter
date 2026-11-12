#!/usr/bin/env python3
"""Add '+' support to posting_age_minutes relative-date regex."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, traceback
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd().resolve()
TARGET = ROOT / "app.py"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_DIR = ROOT / "backups" / ("dates_" + STAMP)

OLD = '        r"(\\d+)\\s*(minute|min|hour|hr|day|week|month)s?\\s+ago",'
NEW = '        r"(\\d+)\\+?\\s*(minute|min|hour|hr|day|week|month)s?\\s+ago",'

TEST_SRC = r'''import unittest
from app import posting_age_minutes

class PostingAgeTests(unittest.TestCase):
    def test_days(self):
        self.assertEqual(posting_age_minutes("3 days ago"), 3 * 1440)
    def test_hours(self):
        self.assertEqual(posting_age_minutes("2 hours ago"), 120)
    def test_minutes(self):
        self.assertEqual(posting_age_minutes("1 min ago"), 1)
    def test_plus_days(self):
        self.assertEqual(posting_age_minutes("30+ days ago"), 30 * 1440)
    def test_just_posted(self):
        self.assertEqual(posting_age_minutes("Just posted"), 0)
    def test_not_a_date(self):
        self.assertIsNone(posting_age_minutes("not a date"))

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
        sys.exit(f"STOP: OLD regex appears {source.count(OLD)} times, expected 1. Not applying.")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / "app.py"
    shutil.copy2(TARGET, backup)
    if sha256(backup) != pre_sha:
        sys.exit("STOP: backup hash mismatch. Not applying.")

    (BACKUP_DIR / "manifest.json").write_text(json.dumps({
        "target": "app.py", "pre_sha256": pre_sha,
        "pre_mtime": TARGET.stat().st_mtime,
        "backup": str(backup.relative_to(ROOT)),
    }, indent=2))
    print(f"Backup verified: {backup.relative_to(ROOT)} sha256 {pre_sha}")

    patched = source.replace(OLD, NEW, 1)

    try:
        atomic_write(TARGET, patched)
        print(f"Patched app.py")

        with tempfile.TemporaryDirectory() as tmpdir:
            stage = Path(tmpdir) / "project"
            ignore = shutil.ignore_patterns("*.db", "*.sqlite", "backups",
                                             "__pycache__", ".git", ".env*",
                                             "*.pyc", "*.log")
            shutil.copytree(ROOT, stage, ignore=ignore, dirs_exist_ok=True)
            (stage / "app.py").write_text(patched, encoding="utf-8")
            tools = stage / "tools"; tools.mkdir(exist_ok=True)
            (tools / "test_posting_age.py").write_text(TEST_SRC, encoding="utf-8")

            env = os.environ.copy(); env["PYTHONPATH"] = str(stage)
            r = subprocess.run(
                [sys.executable, "-m", "unittest", "discover",
                 "-s", str(tools), "-p", "test_posting_age.py", "-v"],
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
    print(f"To undo: cp {backup.relative_to(ROOT)} app.py")
    return 0

if __name__ == "__main__":
    sys.exit(main())
