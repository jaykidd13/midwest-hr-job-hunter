#!/usr/bin/env python3
"""Apply the p_details template fix to templates/index.html.

One file. One change. Reversible.

Exit codes:
  0  change applied and staged test passed
  1  change failed; rollback succeeded
  2  change failed AND rollback failed
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd().resolve()
TARGET = ROOT / "templates" / "index.html"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_DIR = ROOT / "backups" / ("details_" + STAMP)
TEST_FILE_NAME = "test_details_rendering.py"

PRE = (
    "{% else %}\n"
    '<div class="muted"><b>Listing status:</b> Not linked to an employer board scan</div>\n'
    "</details>\n"
    "{% endif %}"
)

POST = (
    "{% else %}\n"
    '<div class="muted"><b>Listing status:</b> Not linked to an employer board scan</div>\n'
    "{% endif %}\n"
    "</details>"
)

TEST_SRC = r'''"""Rendering and parser tests for the p_details fix."""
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

# Capture the staged application's original DB path before patching.
_LIVE_DB_PATH = Path(appmod.DB).resolve()


class Node:
    __slots__ = ("tag", "cls", "parent")

    def __init__(self, tag, cls, parent):
        self.tag = tag
        self.cls = cls
        self.parent = parent


class TreeParser(HTMLParser):
    """Build nodes with parent links and inspect actual parsed ancestry."""

    VOID = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr"
    }

    def __init__(self):
        super().__init__()
        self.root = Node("#root", None, None)
        self.current = self.root
        self.forms = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        node = Node(tag, a.get("class"), self.current)

        if tag == "form":
            self.forms.append((node, a.get("action") or ""))

        if tag not in self.VOID:
            self.current = node

    def handle_endtag(self, tag):
        node = self.current

        while node is not self.root and node.tag != tag:
            node = node.parent

        if node is self.root:
            return

        self.current = node.parent

    def inside_job_details(self, node):
        node = node.parent

        while node is not None:
            if (
                node.tag == "details"
                and node.cls
                and "job-secondary-details" in node.cls.split()
            ):
                return True
            node = node.parent

        return False


class ParserSelfTests(unittest.TestCase):
    def parse(self, html):
        parser = TreeParser()
        parser.feed(html)
        return parser

    def test_form_inside_job_secondary_details_is_flagged(self):
        parser = self.parse(
            '<details class="job-secondary-details">'
            '<form action="/job/1/save"></form>'
            "</details>"
        )
        self.assertEqual(len(parser.forms), 1)
        node, action = parser.forms[0]
        self.assertEqual(action, "/job/1/save")
        self.assertTrue(parser.inside_job_details(node))

    def test_form_outside_any_details_is_not_flagged(self):
        parser = self.parse('<form action="/job/1/save"></form>')
        self.assertEqual(len(parser.forms), 1)
        node, _action = parser.forms[0]
        self.assertFalse(parser.inside_job_details(node))

    def test_form_inside_plain_details_is_not_flagged(self):
        parser = self.parse(
            "<details>"
            '<form action="/job/1/save"></form>'
            "</details>"
        )
        self.assertEqual(len(parser.forms), 1)
        node, _action = parser.forms[0]
        self.assertFalse(parser.inside_job_details(node))


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "t.db"

        self.p1 = patch.object(appmod, "DB", self.db)
        self.p2 = patch.object(appmod, "load_boards", return_value=[])

        self.p1.start()
        self.p2.start()

        # Refuse to initialize a database unless redirection worked.
        self.assertNotEqual(
            Path(appmod.DB).resolve(),
            _LIVE_DB_PATH,
            "app.DB was not redirected; refusing to touch the live database",
        )

        appmod.init_db()
        appmod.app.config["TESTING"] = True
        self.client = appmod.app.test_client()

    def tearDown(self):
        self.p2.stop()
        self.p1.stop()
        self.tmp.cleanup()

    def add_job(self, **kw):
        row = dict(
            title="HR Generalist",
            company="Acme",
            location="Lansing, MI",
            salary="$80,000 - $95,000",
            employment_type="Full-time",
            source="Test",
            url="https://example.com/job/1",
            canonical_url="https://example.com/job/1",
            description="onboarding employee relations benefits FMLA ADA",
            score=75,
            decision="qualified",
            salary_status="pass",
            reasons="[]",
            gaps="[]",
            discovery_platform=None,
            discovery_token=None,
            is_active=1,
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


class RenderingTests(Isolated):
    def test_save_forms_outside_job_secondary_details(self):
        board_id = self.add_job(
            discovery_platform="greenhouse",
            discovery_token="acme",
        )

        unlinked_id = self.add_job(
            title="HR Specialist",
            url="https://example.com/job/2",
            canonical_url="https://example.com/job/2",
        )

        html = self.client.get("/").get_data(as_text=True)

        # Confirm both Jinja branches rendered.
        self.assertIn("Employer board status:", html)
        self.assertIn("Not linked to an employer board scan", html)

        # Confirm exactly the two expected Save actions exist.
        expected = [
            "/job/%d/save" % board_id,
            "/job/%d/save" % unlinked_id,
        ]

        parser = TreeParser()
        parser.feed(html)

        save_actions = [
            action
            for (_node, action) in parser.forms
            if (action or "").endswith("/save")
        ]

        self.assertEqual(
            len(save_actions),
            2,
            "expected exactly 2 /save forms, got %d: %r"
            % (len(save_actions), save_actions),
        )

        self.assertEqual(
            sorted(save_actions),
            sorted(expected),
            "expected exactly the two inserted jobs' /save actions",
        )

        # Confirm neither Save form is inside the collapsed disclosure.
        offenders = [
            action
            for (node, action) in parser.forms
            if (action or "").endswith("/save")
            and parser.inside_job_details(node)
        ]

        self.assertEqual(
            offenders,
            [],
            "no /save form may have a details.job-secondary-details ancestor",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
'''


def sha256(path):
    h = hashlib.sha256()

    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)

    return h.hexdigest()


def copy_project(src, dst):
    ignore = shutil.ignore_patterns(
        "*.db",
        "*.sqlite",
        "backups",
        "__pycache__",
        ".git",
        ".pytest_cache",
        ".env",
        ".env.*",
        "*.pyc",
        "*.log",
    )

    shutil.copytree(src, dst, ignore=ignore, dirs_exist_ok=True)


def restore_and_verify(pre_sha256, backup_file):
    if not backup_file.exists():
        print("ROLLBACK FAILURE: backup file missing.")
        return False

    shutil.copy2(backup_file, TARGET)
    restored = sha256(TARGET)

    if restored == pre_sha256:
        print(f"ROLLBACK OK: restored sha256 {restored}")
        return True

    print(
        f"ROLLBACK FAILURE: restored sha256 {restored} != {pre_sha256}"
    )
    return False


def main():
    if not TARGET.exists():
        sys.exit(
            f"STOP: {TARGET} not found. Run from the project root."
        )

    original = TARGET.read_text(encoding="utf-8")

    if PRE not in original:
        if POST in original:
            print("Already applied. No changes made.")
            return 0

        sys.exit(
            "STOP: exact pre-patch text not found in templates/index.html.\n"
            "No changes made."
        )

    if original.count(PRE) != 1:
        sys.exit(
            f"STOP: pre-patch text appears {original.count(PRE)} times, "
            "expected exactly 1. No changes made."
        )

    # Create and verify backup before touching the live file.
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_file = BACKUP_DIR / "index.html"
    shutil.copy2(TARGET, backup_file)

    pre_sha256 = sha256(TARGET)
    backup_sha256 = sha256(backup_file)

    if backup_sha256 != pre_sha256:
        sys.exit(
            f"STOP: backup sha256 {backup_sha256} != original "
            f"{pre_sha256}.\nNo changes made to the live file."
        )

    pre_mtime = TARGET.stat().st_mtime

    manifest = {
        "target": str(TARGET.relative_to(ROOT)),
        "pre_sha256": pre_sha256,
        "pre_mtime": pre_mtime,
        "backup": str(backup_file.relative_to(ROOT)),
    }

    (BACKUP_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )

    print(
        f"Backup verified: {backup_file.relative_to(ROOT)} "
        f"sha256 {pre_sha256}"
    )

    patched = original.replace(PRE, POST, 1)

    # Everything after this point is protected by rollback.
    try:
        fd, tmp_path = tempfile.mkstemp(
            dir=str(TARGET.parent),
            text=True,
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(patched)
                f.flush()
                os.fsync(f.fileno())

            os.replace(tmp_path, TARGET)

        finally:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        manifest["post_sha256"] = sha256(TARGET)

        (BACKUP_DIR / "manifest.json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )

        print(
            f"Patched {TARGET.relative_to(ROOT)} "
            f"(post sha256 {manifest['post_sha256']})"
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir) / "project"

            copy_project(ROOT, tmp_root)

            (tmp_root / "templates" / "index.html").write_text(
                patched,
                encoding="utf-8",
            )

            tools_dir = tmp_root / "tools"
            tools_dir.mkdir(exist_ok=True)

            (tools_dir / TEST_FILE_NAME).write_text(
                TEST_SRC,
                encoding="utf-8",
            )

            env = os.environ.copy()
            env["PYTHONPATH"] = str(tmp_root)

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    str(tools_dir),
                    "-p",
                    TEST_FILE_NAME,
                    "-v",
                ],
                cwd=str(tmp_root),
                capture_output=True,
                text=True,
                env=env,
            )

            out = (result.stdout + "\n" + result.stderr).strip()
            print(out)

            if result.returncode != 0:
                raise RuntimeError(
                    "staged test failed with exit code "
                    f"{result.returncode}"
                )

    except BaseException as exc:
        print("\nFAILURE AFTER REPLACEMENT:", repr(exc))
        traceback.print_exc()
        print("\nRolling back...")

        if restore_and_verify(pre_sha256, backup_file):
            print(
                "Live file restored. Exit code 1 "
                "(patch failed, rollback OK)."
            )
            return 1

        print(
            "ROLLBACK FAILED. Live file may be inconsistent. Exit code 2."
        )
        return 2

    print("\nSTAGED TEST PASSED (HTML-structure level).")
    print("Established:")
    print("  - parser self-tests passed (inside / outside / plain details)")
    print("  - app.DB was redirected before init_db ran")
    print("  - both Jinja branches rendered")
    print("  - exactly two /save forms; no duplicates; expected actions")
    print("  - neither /save form has a details.job-secondary-details ancestor")
    print("Not established:")
    print("  - browser visual rendering; HTML-structure check only")
    print("\nTo undo this change:")
    print(f"  cp {backup_file.relative_to(ROOT)} templates/index.html")

    return 0


if __name__ == "__main__":
    sys.exit(main())
