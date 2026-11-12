#!/usr/bin/env python3
"""Show reject reasons on job cards (Parse gaps + render under banner)."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, traceback
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd().resolve()
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_DIR = ROOT / "backups" / ("reject_reason_" + STAMP)
TEST_FILE_NAME = "test_reject_reason.py"

PY_TARGET = ROOT / "app.py"
TPL_TARGET = ROOT / "templates" / "index.html"

PY_OLD = "        job = dict(row)\n        job['location_rank'], job['location_label'] = location_priority(job)\n"
PY_NEW = "        job = dict(row)\n        job['gaps_parsed'] = json.loads(job.get('gaps') or '[]')\n        job['location_rank'], job['location_label'] = location_priority(job)\n"

TPL_OLD = """{% if j.decision == 'reject' or j.eligibility_rank == 2 %}
<p class="tag bad">Fails a target eligibility requirement</p>
{% if j.gaps_parsed %}<ul class="muted" style="margin:4px 0 0 16px;padding:0;font-size:12px;">{% for gap in j.gaps_parsed %}<li>{{ gap }}</li>{% endfor %}</ul>{% endif %}
{% elif j.eligibility_rank == 1 %}"""

TPL_NEW = """{% if j.decision == 'reject' or j.eligibility_rank == 2 %}
<p class="tag bad">Fails a target eligibility requirement</p>
{% if j.gaps_parsed %}<ul class="muted" style="margin:4px 0 0 16px;padding:0;font-size:12px;">{% for gap in j.gaps_parsed %}<li>{{ gap }}</li>{% endfor %}</ul>{% endif %}
{% elif j.eligibility_rank == 1 %}"""

# TPL_OLD == TPL_NEW intentionally: the template insert goes *between* the
# banner line and the {% if j.gaps_parsed %} block, which does not exist yet.
# The actual edit adds the ul list. So use an explicit insert marker.
TPL_ANCHOR = """<p class="tag bad">Fails a target eligibility requirement</p>
{% elif j.eligibility_rank == 1 %}"""
TPL_REPLACEMENT = """<p class="tag bad">Fails a target eligibility requirement</p>
{% if j.gaps_parsed %}<ul class="muted" style="margin:4px 0 0 16px;padding:0;font-size:12px;">{% for gap in j.gaps_parsed %}<li>{{ gap }}</li>{% endfor %}</ul>{% endif %}
{% elif j.eligibility_rank == 1 %}"""

TEST_SRC = r'''import json, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import app as appmod

class RejectReasonTests(unittest.TestCase):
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

    def _add_reject_with_gap(self):
        gaps = ["Posting requires 12+ years of HR experience. This exceeds the current 6-year review ceiling."]
        row = dict(
            title="Director of Human Resources", company="Shinola", location="Detroit, MI",
            salary="", employment_type="",
            source="Test", url="https://example.com/j/1", canonical_url="https://example.com/j/1",
            description="shinola director of human resources",
            score=100, decision="reject", salary_status="verify",
            reasons='["Compensation not disclosed; verify before applying."]',
            gaps=json.dumps(gaps),
            discovery_platform=None, discovery_token=None, is_active=1,
        )
        cols = ",".join(row); marks = ",".join("?" * len(row))
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO jobs (" + cols + ") VALUES (" + marks + ")", list(row.values()))
        con.commit(); con.close()

    def test_reject_card_shows_gap_text(self):
        self._add_reject_with_gap()
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn(
            "Posting requires 12+ years of HR experience.",
            html,
            "the specific reject gap must appear on the card",
        )

    def test_non_reject_card_does_not_show_gaps(self):
        row = dict(
            title="HR Generalist", company="Acme", location="Lansing, MI",
            salary="$80,000 - $95,000", employment_type="Full-time",
            source="Test", url="https://example.com/j/2", canonical_url="https://example.com/j/2",
            description="hr generalist employee relations",
            score=80, decision="strong_match", salary_status="pass",
            reasons="[]", gaps='["unrelated_gap_marker_xyz"]',
            discovery_platform=None, discovery_token=None, is_active=1,
        )
        cols = ",".join(row); marks = ",".join("?" * len(row))
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO jobs (" + cols + ") VALUES (" + marks + ")", list(row.values()))
        con.commit(); con.close()
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn(
            "unrelated_gap_marker_xyz",
            html,
            "non-reject cards should not render gaps under the reject banner",
        )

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

def restore_all(backups):
    ok = True
    for target, backup in backups.items():
        if not backup.exists():
            print(f"ROLLBACK FAILURE: backup missing for {target}"); ok = False; continue
        atomic_write(target, backup.read_text(encoding="utf-8"))
        print(f"Restored {target.name} sha256={sha256(target)}")
    return ok

def main():
    if not PY_TARGET.exists() or not TPL_TARGET.exists():
        sys.exit("STOP: app.py or templates/index.html not found.")

    py_src = PY_TARGET.read_text(encoding="utf-8")
    tpl_src = TPL_TARGET.read_text(encoding="utf-8")

    if py_src.count(PY_OLD) != 1:
        sys.exit(f"STOP: app.py anchor count = {py_src.count(PY_OLD)}, expected 1.")
    if "gaps_parsed" in py_src:
        sys.exit("STOP: app.py already contains 'gaps_parsed' - patch appears applied or partially applied.")
    if tpl_src.count(TPL_ANCHOR) != 1:
        sys.exit(f"STOP: template anchor count = {tpl_src.count(TPL_ANCHOR)}, expected 1.")
    if "j.gaps_parsed" in tpl_src:
        sys.exit("STOP: template already contains 'j.gaps_parsed' - patch appears applied.")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    py_backup = BACKUP_DIR / "app.py"
    tpl_backup = BACKUP_DIR / "index.html"
    shutil.copy2(PY_TARGET, py_backup)
    shutil.copy2(TPL_TARGET, tpl_backup)
    py_pre = sha256(PY_TARGET); tpl_pre = sha256(TPL_TARGET)
    if sha256(py_backup) != py_pre or sha256(tpl_backup) != tpl_pre:
        sys.exit("STOP: backup hash mismatch.")

    (BACKUP_DIR / "manifest.json").write_text(json.dumps({
        "app.py": {"pre_sha256": py_pre, "backup": "app.py"},
        "templates/index.html": {"pre_sha256": tpl_pre, "backup": "index.html"},
    }, indent=2))
    print(f"Backups verified. app.py sha256={py_pre}  index.html sha256={tpl_pre}")

    py_new = py_src.replace(PY_OLD, PY_NEW, 1)
    tpl_new = tpl_src.replace(TPL_ANCHOR, TPL_REPLACEMENT, 1)

    try:
        atomic_write(PY_TARGET, py_new)
        atomic_write(TPL_TARGET, tpl_new)
        print("Patched app.py and templates/index.html")

        with tempfile.TemporaryDirectory() as tmpdir:
            stage = Path(tmpdir) / "project"
            ignore = shutil.ignore_patterns("*.db", "*.sqlite", "backups", "__pycache__", ".git", ".env*", "*.pyc", "*.log")
            shutil.copytree(ROOT, stage, ignore=ignore, dirs_exist_ok=True)
            (stage / "app.py").write_text(py_new, encoding="utf-8")
            (stage / "templates" / "index.html").write_text(tpl_new, encoding="utf-8")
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
        restored = restore_all({PY_TARGET: py_backup, TPL_TARGET: tpl_backup})
        return 1 if restored else 2

    print("\nPATCH APPLIED AND TESTS PASSED.")
    print(f"Backups in: {BACKUP_DIR.relative_to(ROOT)}")
    print(f"To undo:")
    print(f"  cp {py_backup.relative_to(ROOT)} app.py")
    print(f"  cp {tpl_backup.relative_to(ROOT)} templates/index.html")
    return 0

if __name__ == "__main__":
    sys.exit(main())
