#!/usr/bin/env python3
"""Midwest HR Job Hunter, Batch 1.

Run from the project folder (the one containing app.py):
    python batch1_fixes.py            apply everything
    python batch1_fixes.py --check    only run the tests, change nothing

What it does, in order:
  1. Backs up source files and jobs.db (with integrity check).
  2. Starts git history if git is installed.
  3. Applies 7 fixes (all-or-nothing, safe to re-run).
  4. Writes tools/test_batch1_fixes.py (behavior tests).
  5. Runs all tests plus kaizen_check. On any failure, restores everything.
  6. Prints how many jobs changed decision after re-scoring.
"""
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd()
CHECK_ONLY = "--check" in sys.argv
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP = ROOT / "backups" / ("batch1_" + STAMP)
FILES = ["app.py", "qualification.py", "discovery.py", "templates/index.html"]
TEST_FILE = ROOT / "tools" / "test_batch1_fixes.py"
DB = ROOT / "jobs.db"


# ----------------------------------------------------------------- patches
def sub_once(text, pattern, repl, flags=0):
    new, n = re.subn(pattern, repl, text, flags=flags)
    return new, n


def p_details(t):
    """Close the Listing activity <details> for every job, not just one branch."""
    if re.search(r"Not linked to an employer board scan</div>\s*\{% endif %\}\s*</details>", t):
        return t, "already"
    pat = r"(Not linked to an employer board scan</div>)\s*</details>(\s*\{% endif %\})"
    new, n = sub_once(t, pat, lambda m: m.group(1) + m.group(2) + "\n</details>")
    return (new, "applied") if n == 1 else (t, "FAIL: details anchor found %d times" % n)


def p_rowcount(t):
    """Application form: use the cursor, not the connection, for rowcount."""
    if re.search(r"\bcur\.rowcount == 0", t) and not re.search(r"\bc\.rowcount", t):
        return t, "already"
    pat1 = r'(\n        )c\.execute\("""(\s+UPDATE jobs\s+SET application_status=\?,)'
    new, n1 = sub_once(t, pat1, lambda m: m.group(1) + 'cur = c.execute("""' + m.group(2))
    new, n2 = sub_once(new, r"\bc\.rowcount == 0", "cur.rowcount == 0")
    if n1 == 1 and n2 == 1:
        return new, "applied"
    return t, "FAIL: rowcount anchors found %d and %d times" % (n1, n2)


def p_dates(t):
    """Make '3 days ago', '2 hours ago', '30+ days ago' parse."""
    good = r'(\d+)\+?\s*(minute'
    if good in t:
        return t, "already"
    pat = (r'r"\(\\+d\+\)\\+s\*\(minute\|min\|hour\|hr\|day\|week\|month\)'
           r's\?\\+s\+ago",')
    new_line = r'r"(\d+)\+?\s*(minute|min|hour|hr|day|week|month)s?\s+ago",'
    new, n = sub_once(t, pat, lambda m: new_line)
    return (new, "applied") if n == 1 else (t, "FAIL: date regex found %d times" % n)


GEO_OLD = '"jackson", "battle creek", "kalamazoo", "albion",'
GEO_NEW = '"jackson", "albion",'
MI_OLD = '"michigan", "muskegon", "saginaw", "midland",'
MI_NEW = '"michigan", "muskegon", "saginaw", "midland",\n        "kalamazoo", "battle creek",'


def p_geo(t):
    """Kalamazoo and Battle Creek are Michigan: Other, not Metro Lansing."""
    if GEO_OLD not in t and '"kalamazoo", "battle creek",' in t:
        return t, "already"
    if t.count(GEO_OLD) != 1 or t.count(MI_OLD) != 1:
        return t, "FAIL: geography anchors not found exactly once"
    return t.replace(GEO_OLD, GEO_NEW).replace(MI_OLD, MI_NEW), "applied"


OVERLAP_ANCHOR = "    # Salary verification remains independent of qualification."
OVERLAP_BLOCK = r"""    # Salary overlap requires review: a range crossing $70,000 cannot
    # qualify automatically. Hard rejections remain unchanged.
    if (
        not hard_hr_experience_reject
        and not standalone_payroll_reject
        and salary_status == 'overlap'
        and decision in ('strong_match', 'qualified')
    ):
        decision = 'review'

"""


def p_overlap(t):
    if "# Salary overlap requires review" in t:
        return t, "already"
    if t.count(OVERLAP_ANCHOR) != 1:
        return t, "FAIL: overlap anchor found %d times" % t.count(OVERLAP_ANCHOR)
    return t.replace(OVERLAP_ANCHOR, OVERLAP_BLOCK + OVERLAP_ANCHOR), "applied"


RANGE_ANCHOR = "    text = title + ' ' + desc\n\n    reasons = []"
RANGE_BLOCK = r"""    text = title + ' ' + desc

    # A years range such as "5 to 7 years" is judged by its lower bound.
    text = re.sub(
        r'\b(\d+)\s*(?:-|\u2013|\u2014|to)\s*\d+\+?(\s+years?)\b',
        r'\1\2',
        text
    )

    reasons = []"""


def p_range(t):
    if "judged by its lower bound" in t:
        return t, "already"
    if t.count(RANGE_ANCHOR) != 1:
        return t, "FAIL: experience-range anchor found %d times" % t.count(RANGE_ANCHOR)
    return t.replace(RANGE_ANCHOR, RANGE_BLOCK), "applied"


EXCL_PAT = (r"    if any\(re\.search\(pattern, title\) for pattern in "
            r"excluded_title_patterns\):\n        return False\n")
EXCL_NEW = r'''    strong_hr_patterns = [
        r"\bhr\b", r"human resources", r"human capital",
        r"talent acquisition", r"\brecruit(?:er|ing|ment)\b",
        r"people operations", r"people ops", r"people and culture",
        r"people & culture", r"people partner", r"employee relations",
        r"labor relations", r"labour relations",
    ]

    if any(re.search(pattern, title) for pattern in excluded_title_patterns):
        # Keep clear HR titles that merely name a business area,
        # such as "HR Generalist, Production" or "Sales Recruiter".
        if not any(re.search(p, title) for p in strong_hr_patterns):
            return False
'''


def p_relevance(t):
    if "strong_hr_patterns" in t:
        return t, "already"
    new, n = sub_once(t, EXCL_PAT, lambda m: EXCL_NEW)
    return (new, "applied") if n == 1 else (t, "FAIL: relevance anchor found %d times" % n)


PATCHES = [
    ("templates/index.html", "Fix 1  unclosed details hiding Save/eligibility", p_details),
    ("app.py", "Fix 2  application form crash (rowcount)", p_rowcount),
    ("app.py", "Fix 3  relative posting dates", p_dates),
    ("qualification.py", "Fix 4  salary overlap requires review", p_overlap),
    ("discovery.py", "Fix 5  HR titles with Production/Sales kept", p_relevance),
    ("qualification.py", "Rule   5 to 7 years uses lower bound", p_range),
    ("app.py", "Rule   Kalamazoo/Battle Creek = Michigan: Other", p_geo),
]


# ------------------------------------------------------------------- tests
TEST_SRC = r'''"""Behavior tests for Batch 1 fixes. Uses a temporary database."""
import sqlite3
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as appmod
import discovery
import qualification as q

STRONG = (
    "onboarding employee relations benefits administration FMLA ADA "
    "leave administration performance management compliance HRIS "
    "employee records workplace investigations corrective action "
    "manager coaching SHRM-CP manufacturing"
)
APP_COLS = [
    "application_status TEXT", "application_date TEXT",
    "follow_up_date TEXT", "application_notes TEXT",
]


class SaveFormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.saves = 0
        self.nested = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "details":
            self.depth += 1
        if tag == "form" and "/save" in (a.get("action") or ""):
            self.saves += 1
            if self.depth > 0:
                self.nested.append(a.get("action"))

    def handle_endtag(self, tag):
        if tag == "details":
            self.depth = max(0, self.depth - 1)


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "t.db"
        self.p1 = patch.object(appmod, "DB", self.db)
        self.p2 = patch.object(appmod, "load_boards", return_value=[])
        self.p1.start()
        self.p2.start()
        appmod.init_db()
        con = sqlite3.connect(self.db)
        have = {r[1] for r in con.execute("PRAGMA table_info(jobs)")}
        for col in APP_COLS:
            if col.split()[0] not in have:
                con.execute("ALTER TABLE jobs ADD COLUMN " + col)
        con.commit()
        con.close()
        appmod.app.config["TESTING"] = True
        self.client = appmod.app.test_client()

    def tearDown(self):
        self.p2.stop()
        self.p1.stop()
        self.tmp.cleanup()

    def add_job(self, **kw):
        row = dict(
            title="HR Generalist", company="Acme", location="Lansing, MI",
            salary="$80,000 - $95,000", employment_type="Full-time",
            source="Test", url="https://example.com/job/1",
            canonical_url="https://example.com/job/1", description=STRONG,
            score=75, decision="qualified", salary_status="pass",
            reasons="[]", gaps="[]", discovery_platform=None,
            discovery_token=None, is_active=1,
        )
        row.update(kw)
        cols = ",".join(row)
        marks = ",".join("?" * len(row))
        con = sqlite3.connect(self.db)
        cur = con.execute(
            "INSERT INTO jobs (" + cols + ") VALUES (" + marks + ")",
            list(row.values()),
        )
        con.commit()
        job_id = cur.lastrowid
        con.close()
        return job_id

    def row(self, job_id):
        con = sqlite3.connect(self.db)
        r = con.execute(
            "SELECT application_status, application_date, follow_up_date, "
            "application_notes FROM jobs WHERE id=?", (job_id,)
        ).fetchone()
        con.close()
        return r


class DashboardTests(Isolated):
    def test_save_button_never_inside_collapsed_details(self):
        self.add_job(discovery_platform="greenhouse", discovery_token="acme")
        self.add_job(
            title="HR Specialist", url="https://example.com/job/2",
            canonical_url="https://example.com/job/2",
        )
        html = self.client.get("/").get_data(as_text=True)
        parser = SaveFormParser()
        parser.feed(html)
        self.assertEqual(parser.saves, 2)
        self.assertEqual(parser.nested, [])

    def test_application_form_saves_dates_and_notes(self):
        job_id = self.add_job()
        r = self.client.post("/job/%d/application" % job_id, data={
            "application_status": "Applied",
            "application_date": "2026-11-01",
            "follow_up_date": "2026-11-08",
            "application_notes": "Called HR",
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(
            self.row(job_id),
            ("Applied", "2026-11-01", "2026-11-08", "Called HR"),
        )

    def test_inline_status_keeps_dates_and_notes(self):
        job_id = self.add_job()
        self.client.post("/job/%d/application" % job_id, data={
            "application_status": "Applied",
            "application_date": "2026-11-01",
            "follow_up_date": "2026-11-08",
            "application_notes": "Called HR",
        })
        r = self.client.post(
            "/job/%d/application" % job_id,
            data={"application_status": "Interviewing"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            self.row(job_id),
            ("Interviewing", "2026-11-01", "2026-11-08", "Called HR"),
        )

    def test_unknown_job_returns_404(self):
        r = self.client.post(
            "/job/999999/application", data={"application_status": "Applied"}
        )
        self.assertEqual(r.status_code, 404)


class DateTests(unittest.TestCase):
    def test_relative_dates(self):
        f = appmod.posting_age_minutes
        self.assertEqual(f("3 days ago"), 3 * 1440)
        self.assertEqual(f("2 hours ago"), 120)
        self.assertEqual(f("30+ days ago"), 30 * 1440)
        self.assertEqual(f("Just posted"), 0)
        self.assertIsNotNone(f("2026-01-01"))
        self.assertIsNone(f("not a date"))


class RuleTests(unittest.TestCase):
    def evaluate(self, **kw):
        job = {
            "title": "HR Generalist", "description": STRONG,
            "salary": "$80,000 - $95,000", "employment_type": "Full-time",
        }
        job.update(kw)
        return q.evaluate_job(job)

    def test_overlap_never_auto_qualifies(self):
        for salary in ("$60,000 - $90,000", "$65,000 - $80,000"):
            ev = self.evaluate(salary=salary)
            self.assertEqual(ev.salary_status, "overlap")
            self.assertNotIn(ev.decision, ("strong_match", "qualified"))

    def test_clear_salary_can_still_qualify(self):
        ev = self.evaluate()
        self.assertEqual(ev.salary_status, "pass")
        self.assertIn(ev.decision, ("strong_match", "qualified"))

    def test_experience_ranges_use_lower_bound(self):
        for phrase in ("5 to 7 years", "5-7 years"):
            ev = self.evaluate(
                description=STRONG + " Requires " + phrase +
                " of human resources experience."
            )
            self.assertNotEqual(ev.decision, "reject", phrase)
            self.assertFalse(
                any("7+" in g for g in ev.missing_or_unclear), phrase
            )

    def test_seven_or_more_years_still_rejects(self):
        for phrase in ("7 years", "7+ years", "10 years"):
            ev = self.evaluate(
                description=STRONG + " Requires " + phrase +
                " of human resources experience."
            )
            self.assertEqual(ev.decision, "reject", phrase)

    def test_six_years_is_review_and_preferred_is_ignored(self):
        ev = self.evaluate(
            description=STRONG + " Requires 6 years of human resources experience."
        )
        self.assertEqual(ev.decision, "review")
        ev = self.evaluate(
            description=STRONG + " 8+ years of HR experience preferred."
        )
        self.assertNotEqual(ev.decision, "reject")

    def test_standalone_payroll_titles_stay_rejected(self):
        for title in ("HR Payroll Specialist", "HR/Payroll Specialist",
                      "Payroll Specialist"):
            self.assertEqual(self.evaluate(title=title).decision, "reject", title)
        self.assertNotEqual(self.evaluate().decision, "reject")


class DiscoveryFilterTests(unittest.TestCase):
    def test_hr_titles_with_business_area_words_are_kept(self):
        for title in ("HR Generalist, Production", "Sales Recruiter",
                      "Recruiter - Warehouse Operations",
                      "Talent Acquisition Partner, Supply Chain",
                      "HR Business Partner, Sales", "Benefits Specialist",
                      "Director of Human Resources"):
            self.assertTrue(
                discovery.is_relevant_job({"title": title, "description": ""}),
                title,
            )

    def test_non_hr_titles_are_still_dropped(self):
        for title in ("Warehouse Supervisor", "Production Planner",
                      "Sales Compensation Analyst", "Inventory Clerk",
                      "Maintenance Technician"):
            self.assertFalse(
                discovery.is_relevant_job({"title": title, "description": ""}),
                title,
            )


class GeographyTests(unittest.TestCase):
    def rank(self, location):
        return appmod.location_priority({"location": location})[0]

    def test_michigan_tiers(self):
        self.assertEqual(self.rank("Grand Rapids, MI"), 0)
        self.assertEqual(self.rank("Lansing, MI"), 1)
        self.assertEqual(self.rank("East Lansing, MI"), 1)
        self.assertEqual(self.rank("Howell, MI"), 1)
        self.assertEqual(self.rank("Brighton, MI"), 1)
        self.assertEqual(self.rank("Detroit, MI"), 2)

    def test_kalamazoo_and_battle_creek_are_michigan_other(self):
        self.assertEqual(self.rank("Kalamazoo, MI"), 3)
        self.assertEqual(self.rank("Battle Creek, MI"), 3)

    def test_remote_united_states_is_accepted(self):
        self.assertEqual(self.rank("Remote, United States"), 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
'''


# ----------------------------------------------------------------- helpers
def say(msg):
    print(msg, flush=True)


def decision_counts():
    if not DB.exists():
        return {}
    con = sqlite3.connect(DB)
    try:
        return dict(con.execute(
            "SELECT COALESCE(decision,'none'), COUNT(*) FROM jobs GROUP BY 1"
        ).fetchall())
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def make_backup():
    BACKUP.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = BACKUP / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, dest)
    if DB.exists():
        src = sqlite3.connect(DB)
        dst = sqlite3.connect(BACKUP / "jobs.db")
        src.backup(dst)
        ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        dst.close()
        src.close()
        if ok != "ok":
            raise RuntimeError("Database backup failed its integrity check.")
    say("Backup saved: " + str(BACKUP.relative_to(ROOT)))


def restore_backup():
    for name in FILES:
        shutil.copy2(BACKUP / name, ROOT / name)
    if (BACKUP / "jobs.db").exists():
        shutil.copy2(BACKUP / "jobs.db", DB)
    if TEST_FILE.exists():
        TEST_FILE.unlink()
    say("RESTORED all files and the database from " + str(BACKUP.relative_to(ROOT)))


def git(*args):
    return subprocess.run(
        ["git", "-c", "user.name=Joe", "-c", "user.email=local@localhost", *args],
        cwd=ROOT, capture_output=True, text=True,
    )


def git_commit(message):
    try:
        if not (ROOT / ".git").exists():
            git("init")
            gi = ROOT / ".gitignore"
            if not gi.exists():
                gi.write_text("jobs.db\njobs.db-*\nbackups/\n__pycache__/\n*.pyc\n")
        git("add", "-A")
        result = git("commit", "-m", message)
        say("Git: committed '" + message + "'" if result.returncode == 0
            else "Git: nothing new to commit.")
    except FileNotFoundError:
        say("Git not installed (optional). To add undo history: pkg install git")


def run_tests():
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tools",
         "-p", "test_*.py"],
        cwd=ROOT, capture_output=True, text=True,
    )
    out = (result.stdout + "\n" + result.stderr).strip()
    tail = [ln for ln in out.splitlines() if ln.strip()]
    ran = next((ln for ln in tail if ln.startswith("Ran ")), "Ran ? tests")
    return result.returncode == 0, ran, out


def main():
    for name in FILES + ["tools/kaizen_check.py"]:
        if not (ROOT / name).exists():
            sys.exit("STOP: run this from the project folder. Missing " + name)

    if CHECK_ONLY:
        TEST_FILE.write_text(TEST_SRC, encoding="utf-8")
        ok, ran, out = run_tests()
        say(("PASS: " if ok else "FAIL: ") + ran)
        if not ok:
            say(out[-3500:])
        return 0 if ok else 1

    # Plan every edit in memory first. Nothing is written if any anchor fails.
    texts = {name: (ROOT / name).read_text(encoding="utf-8") for name in FILES}
    results = []
    for name, label, fn in PATCHES:
        texts[name], status = fn(texts[name])
        results.append((label, status))
    for label, status in results:
        say(("  " + status.upper() + ": " if status.startswith("FAIL") else
             "  " + status + ": ") + label)
    if any(s.startswith("FAIL") for _, s in results):
        sys.exit("STOP: a code anchor did not match. No files were changed. "
                 "Send me the lines above.")

    before = decision_counts()
    make_backup()
    git_commit("Baseline before batch 1")

    try:
        for name in FILES:
            (ROOT / name).write_text(texts[name], encoding="utf-8")
        TEST_FILE.write_text(TEST_SRC, encoding="utf-8")
        for name in FILES:
            compile(texts[name], name, "exec") if name.endswith(".py") else None

        ok, ran, out = run_tests()
        if not ok:
            say("FAIL: " + ran)
            say(out[-3500:])
            raise RuntimeError("tests failed")
        say("PASS: " + ran)

        kz = subprocess.run([sys.executable, "tools/kaizen_check.py"],
                            cwd=ROOT, capture_output=True, text=True)
        kz_lines = [ln for ln in (kz.stdout + kz.stderr).splitlines() if ln.strip()]
        say("Kaizen audit: " + (kz_lines[-1] if kz_lines else "no output"))
        if kz.returncode != 0:
            say("\n".join(kz_lines[-12:]))
            raise RuntimeError("kaizen_check failed")
    except Exception as exc:
        say("ERROR: " + str(exc))
        restore_backup()
        return 1

    after = decision_counts()
    say("\nRe-scored jobs (decision before -> after):")
    changed = False
    for key in sorted(set(before) | set(after)):
        if before.get(key, 0) != after.get(key, 0):
            say("  %-22s %4d -> %d" % (key, before.get(key, 0), after.get(key, 0)))
            changed = True
    if not changed:
        say("  no decisions changed")

    git_commit("Batch 1 fixes")
    say("\nBATCH 1 COMPLETE. Restart the Flask app to use the fixes.")
    say("Undo: restore from " + str(BACKUP.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
