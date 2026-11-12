#!/usr/bin/env python3
"""Apply the HR experience-range fix to qualification.py."""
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
TARGET = ROOT / "qualification.py"
EXPECTED_SHA = "5aed35f906119368b9e5d5c73f92859bd20e39273f062624a37919b080d6c146"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_DIR = ROOT / "backups" / ("experience_" + STAMP)
TEST_FILE_NAME = "test_experience_ranges.py"

OLD = """    hr_experience_patterns = [
        r'(\\d+)\\+?\\s+years?\\s+(?:of\\s+)?'
        r'(?:progressive\\s+)?(?:human resources|hr)\\b',
        r'(\\d+)\\+?\\s+years?\\s+(?:of\\s+)?'
        r'(?:progressive\\s+)?(?:experience|background)\\s+'
        r'(?:in|within)\\s+(?:human resources|hr)\\b',
        r'(?:human resources|hr)\\s+(?:experience|background)'
        r'.{0,35}?(\\d+)\\+?\\s+years?'
    ]

    preferred_experience_terms = (
        'preferred', 'preferably', 'desired', 'ideally',
        'a plus', 'nice to have', 'bonus'
    )

    required_hr_years = []

    for pattern in hr_experience_patterns:
        for match in re.finditer(pattern, text):
            start, end = match.span()
            left = max(
                text.rfind('.', 0, start),
                text.rfind(';', 0, start),
                text.rfind('\\n', 0, start)
            ) + 1
            right_candidates = [
                position for position in (
                    text.find('.', end),
                    text.find(';', end),
                    text.find('\\n', end)
                ) if position != -1
            ]
            right = min(right_candidates) if right_candidates else len(text)
            context = text[left:right]

            if has_any(context, preferred_experience_terms):
                continue

            required_hr_years.append(int(match.group(1)))
"""

NEW = """    hr_experience_range_patterns = [
        r"(?<!\\d)(\\d+)\\s*(?:-|\u2013|to)\\s*(\\d+)\\s+years?['\u2019]?\\s+(?:of\\s+)?(?:progressive\\s+)?(?:human resources|hr)\\b",
        r"(?<!\\d)(\\d+)\\s*(?:-|\u2013|to)\\s*(\\d+)\\s+years?['\u2019]?\\s+(?:of\\s+)?(?:progressive\\s+)?(?:experience|background)\\s+(?:in|within)\\s+(?:human resources|hr)\\b",
        r"(?:human resources|hr)\\s+(?:experience|background)\\s+(?:of\\s+)?(\\d+)\\s*(?:-|\u2013|to)\\s*(\\d+)\\s+years?['\u2019]?(?=\\s|[.,;:!?]|$)",
        r"(?:human resources|hr)\\s+(?:experience|background)\\s*(?:[:\\-]\\s*)?(?:(?:required|is|minimum|at\\s+least)\\s*:?\\s*)?\\(?\\s*(\\d+)\\s*(?:-|\u2013|to)\\s*(\\d+)\\s+years?['\u2019]?(?=\\s|[.,;:!?)]|$)",
    ]

    hr_experience_patterns = [
        r"(\\d+)\\+?\\s+years?['\u2019]?\\s+(?:of\\s+)?"
        r"(?:progressive\\s+)?(?:human resources|hr)\\b",
        r"(\\d+)\\+?\\s+years?['\u2019]?\\s+(?:of\\s+)?"
        r"(?:progressive\\s+)?(?:experience|background)\\s+"
        r"(?:in|within)\\s+(?:human resources|hr)\\b",
        r"(?:human resources|hr)\\s+(?:experience|background)"
        r".{0,35}?(\\d+)\\+?\\s+years?['\u2019]?"
    ]

    preferred_experience_terms = (
        'preferred', 'preferably', 'desired', 'ideally',
        'a plus', 'nice to have', 'bonus'
    )

    def experience_context(start, end):
        left = max(
            text.rfind('.', 0, start),
            text.rfind('!', 0, start),
            text.rfind('?', 0, start),
            text.rfind(';', 0, start),
            text.rfind('\\n', 0, start)
        ) + 1
        right_candidates = [
            position for position in (
                text.find('.', end),
                text.find('!', end),
                text.find('?', end),
                text.find(';', end),
                text.find('\\n', end)
            ) if position != -1
        ]
        right = min(right_candidates) if right_candidates else len(text)
        return text[left:right]

    required_hr_years = []
    experience_ranges = []

    for pattern in hr_experience_range_patterns:
        for match in re.finditer(pattern, text):
            start, end = match.span()
            if any(start < old_end and end > old_start
                   for old_start, old_end in experience_ranges):
                continue
            if has_any(
                experience_context(start, end),
                preferred_experience_terms
            ):
                continue
            experience_ranges.append((start, end))
            required_hr_years.append(int(match.group(1)))

    for pattern in hr_experience_patterns:
        for match in re.finditer(pattern, text):
            start, end = match.span()
            if any(start < range_end and end > range_start
                   for range_start, range_end in experience_ranges):
                continue
            if has_any(
                experience_context(start, end),
                preferred_experience_terms
            ):
                continue
            required_hr_years.append(int(match.group(1)))
"""

TEST_SRC = r'''import unittest

from qualification import evaluate_job

REJECTION_GAP = "exceeds the current 6-year review ceiling"
SIX_YEAR_REVIEW_GAP = "Flagged for individual review."

def evaluate(description):
    return evaluate_job({
        "title": "HR Generalist",
        "salary": "$80,000-$90,000",
        "description": description,
    })

def has_experience_rejection(result):
    return any(REJECTION_GAP in gap for gap in result.missing_or_unclear)

class ExperienceRangeTests(unittest.TestCase):

    def test_hr_experience_range_7_to_10_triggers_rejection(self):
        result = evaluate("Requires 7-10 years of HR experience.")
        self.assertTrue(has_experience_rejection(result))
        self.assertTrue(any("Posting requires 7+" in gap for gap in result.missing_or_unclear))
        self.assertFalse(any("Posting requires 10+" in gap for gap in result.missing_or_unclear))

    def test_hr_experience_range_6_to_8_triggers_review_not_rejection(self):
        result = evaluate("Requires 6-8 years of HR experience.")
        self.assertFalse(has_experience_rejection(result))
        self.assertTrue(any(SIX_YEAR_REVIEW_GAP in gap for gap in result.missing_or_unclear))

    def test_hr_experience_range_5_to_7_does_not_create_experience_rejection(self):
        result = evaluate("Requires 5-7 years of HR experience.")
        self.assertFalse(has_experience_rejection(result))

    def test_hr_experience_dash_separator(self):
        result = evaluate("HR experience - 5-7 years.")
        self.assertFalse(has_experience_rejection(result))

    def test_hr_experience_parenthesis_range(self):
        result = evaluate("HR experience (5-7 years).")
        self.assertFalse(has_experience_rejection(result))

    def test_hr_experience_minimum_range(self):
        result = evaluate("HR experience: minimum 5-7 years.")
        self.assertFalse(has_experience_rejection(result))

    def test_hr_experience_at_least_range(self):
        result = evaluate("HR experience: at least 5-7 years.")
        self.assertFalse(has_experience_rejection(result))

    def test_hr_experience_required_range(self):
        result = evaluate("HR experience required: 5-7 years.")
        self.assertFalse(has_experience_rejection(result))

    def test_seven_year_hr_requirement_is_not_hidden_by_management_years(self):
        result = evaluate("Requires 7 years of HR experience, including 5 years of management experience.")
        self.assertTrue(has_experience_rejection(result))

    def test_preferred_hr_experience_does_not_trigger_rejection(self):
        result = evaluate("7 years of HR experience preferred.")
        self.assertFalse(has_experience_rejection(result))

    def test_range_with_straight_apostrophe(self):
        result = evaluate("HR experience: 5-7 years' experience.")
        self.assertFalse(has_experience_rejection(result))

    def test_range_with_curly_apostrophe(self):
        result = evaluate("HR experience: 5-7 years\u2019 experience.")
        self.assertFalse(has_experience_rejection(result))

if __name__ == "__main__":
    unittest.main(verbosity=2)
'''


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write(path, content):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def restore_and_verify(pre_sha, backup_file):
    if not backup_file.exists():
        print("ROLLBACK FAILURE: backup missing.")
        return False
    atomic_write(TARGET, backup_file.read_text(encoding="utf-8"))
    restored = sha256(TARGET)
    if restored == pre_sha:
        print(f"ROLLBACK OK: restored sha256 {pre_sha}")
        return True
    print(f"ROLLBACK FAILURE: restored sha256 {restored} != {pre_sha}")
    return False


def main():
    if not TARGET.exists():
        sys.exit(f"STOP: {TARGET} not found. Run from the project root.")

    pre_sha = sha256(TARGET)
    if pre_sha != EXPECTED_SHA:
        sys.exit(f"STOP: qualification.py sha256 is {pre_sha}, expected {EXPECTED_SHA}. Not applying.")

    source = TARGET.read_text(encoding="utf-8")
    if source.count(OLD) != 1:
        sys.exit(f"STOP: exact OLD block appears {source.count(OLD)} times, expected exactly 1. Not applying.")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_file = BACKUP_DIR / "qualification.py"
    shutil.copy2(TARGET, backup_file)
    if sha256(backup_file) != pre_sha:
        sys.exit("STOP: backup hash does not match source. Not applying.")

    manifest = {
        "target": str(TARGET.relative_to(ROOT)),
        "pre_sha256": pre_sha,
        "pre_mtime": TARGET.stat().st_mtime,
        "backup": str(backup_file.relative_to(ROOT)),
    }
    (BACKUP_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"Backup verified: {backup_file.relative_to(ROOT)} sha256 {pre_sha}")

    patched = source.replace(OLD, NEW, 1)

    try:
        atomic_write(TARGET, patched)
        manifest["post_sha256"] = sha256(TARGET)
        (BACKUP_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
        print(f"Patched {TARGET.relative_to(ROOT)} (post sha256 {manifest['post_sha256']})")

        with tempfile.TemporaryDirectory() as tmpdir:
            stage = Path(tmpdir) / "project"
            ignore = shutil.ignore_patterns("*.db", "*.sqlite", "backups", "__pycache__", ".git", ".env*", "*.pyc", "*.log")
            shutil.copytree(ROOT, stage, ignore=ignore, dirs_exist_ok=True)
            (stage / "qualification.py").write_text(patched, encoding="utf-8")
            tools = stage / "tools"
            tools.mkdir(exist_ok=True)
            (tools / TEST_FILE_NAME).write_text(TEST_SRC, encoding="utf-8")

            env = os.environ.copy()
            env["PYTHONPATH"] = str(stage)
            result = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", str(tools), "-p", TEST_FILE_NAME, "-v"],
                cwd=str(stage), capture_output=True, text=True, env=env,
            )
            print(result.stdout)
            print(result.stderr)
            if result.returncode != 0:
                raise RuntimeError(f"test exit code {result.returncode}")
    except BaseException as exc:
        print(f"\nFAILURE AFTER REPLACEMENT: {exc!r}")
        traceback.print_exc()
        if restore_and_verify(pre_sha, backup_file):
            return 1
        return 2

    print("\nPATCH APPLIED AND TESTS PASSED.")
    print(f"Backup: {backup_file.relative_to(ROOT)}")
    print(f"To undo: cp {backup_file.relative_to(ROOT)} qualification.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
