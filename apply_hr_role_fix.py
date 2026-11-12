#!/usr/bin/env python3
"""Add Benefits, Compensation, Total Rewards, and HRIS title patterns to _is_hr_role.

Regression gate compares the pre-patch and post-patch set of failing tests in
the resume_match suite. The recruiting context failure is pre-existing and
known; it is not caused by this patch and does not fail the gate.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, traceback
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd().resolve()
TARGET = ROOT / "resume_job_match.py"
EXPECTED_SHA = "a4d484725298a831d49a9df93961e8cd2d2643c0baa8f73743effbd6685f0c7c"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_DIR = ROOT / "backups" / ("hr_role_" + STAMP)

ANCHOR_OLD = '''        r"\\bpeople\\s+(?:and|&)\\s+culture\\s+(?:manager|specialist|partner|"
        r"director|coordinator)\\b",
    )

    if any(re.search(pattern, title, re.I) for pattern in title_patterns):
'''

ANCHOR_NEW = '''        r"\\bpeople\\s+(?:and|&)\\s+culture\\s+(?:manager|specialist|partner|"
        r"director|coordinator)\\b",
        r"\\b(?:benefits|compensation|total rewards)\\s+(?:specialist|analyst|"
        r"manager|administrator|coordinator|director)\\b",
        r"\\bhr ?is\\s+(?:specialist|analyst|manager|administrator|"
        r"coordinator|director)\\b",
    )

    if any(re.search(pattern, title, re.I) for pattern in title_patterns):
'''

TEST_FILE_NAME = "test_hr_role_classification.py"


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
        print("ROLLBACK FAILURE: backup missing.")
        return False
    atomic_write(TARGET, backup.read_text(encoding="utf-8"))
    if sha256(TARGET) == pre_sha:
        print(f"ROLLBACK OK: restored sha256 {pre_sha}")
        return True
    print("ROLLBACK FAILURE: restored hash mismatch.")
    return False


def run_tests(pattern):
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", "tools", "-p", pattern, "-v"],
        cwd=str(ROOT), capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    return result.returncode == 0, (result.stdout + result.stderr)


def parse_summary(output):
    m = re.search(r"Ran\s+(\d+)\s+tests?", output)
    ran = int(m.group(1)) if m else -1
    fail_m = re.search(r"failures=(\d+)", output)
    err_m = re.search(r"errors=(\d+)", output)
    return (ran,
            int(fail_m.group(1)) if fail_m else 0,
            int(err_m.group(1)) if err_m else 0)


def parse_failing_tests(output):
    """Return a set of fully-qualified names of failing tests."""
    names = set()
    for m in re.finditer(r"^(?:FAIL|ERROR): (\S+)", output, re.MULTILINE):
        names.add(m.group(1))
    return names


def main():
    if not TARGET.exists():
        sys.exit(f"STOP: {TARGET} not found.")

    current_sha = sha256(TARGET)
    if current_sha != EXPECTED_SHA:
        sys.exit(f"STOP: resume_job_match.py sha256 is {current_sha}, "
                 f"expected {EXPECTED_SHA}. Not applying.")
    print(f"Preflight: source sha256 matches ({current_sha})")

    source = TARGET.read_text(encoding="utf-8")
    anchor_count = source.count(ANCHOR_OLD)
    if anchor_count != 1:
        sys.exit(f"STOP: anchor appears {anchor_count} times, expected 1. Not applying.")
    print("Preflight: anchor count = 1")

    # Baseline: hr_role tests must show exactly 4 failures.
    print("\nPreflight: running baseline hr_role suite against UNPATCHED source...")
    ok, output = run_tests(TEST_FILE_NAME)
    print(output)
    ran, failures, errors = parse_summary(output)
    if ran != 5:
        sys.exit(f"STOP: baseline ran {ran} tests, expected 5. Not applying.")
    if failures != 4 or errors != 0:
        sys.exit(f"STOP: baseline had {failures} failures, {errors} errors, "
                 "expected 4 and 0. Not applying.")
    print("Preflight: baseline shows exactly 4 failures, 0 errors.")

    # Baseline: record which resume_match tests currently fail.
    print("\nPreflight: capturing pre-existing failing set in resume_match suite...")
    ok, output = run_tests("test_resume_match_*.py")
    print(output)
    pre_failing = parse_failing_tests(output)
    if not ok and not pre_failing:
        sys.exit("STOP: resume_match suite returned nonzero without parseable "
                 "FAIL/ERROR lines. Cannot establish a baseline set.")
    print(f"Preflight: pre-existing failing tests in resume_match suite: "
          f"{len(pre_failing)}")
    for name in sorted(pre_failing):
        print(f"  - {name}")

    # Backup and apply.
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / "resume_job_match.py"
    shutil.copy2(TARGET, backup)
    if sha256(backup) != current_sha:
        sys.exit("STOP: backup hash mismatch.")
    (BACKUP_DIR / "manifest.json").write_text(json.dumps({
        "target": "resume_job_match.py",
        "pre_sha256": current_sha,
        "pre_mtime": TARGET.stat().st_mtime,
        "backup": str(backup.relative_to(ROOT)),
        "pre_existing_failures": sorted(pre_failing),
    }, indent=2))
    print(f"\nBackup verified: {backup.relative_to(ROOT)}")

    patched = source.replace(ANCHOR_OLD, ANCHOR_NEW, 1)

    try:
        atomic_write(TARGET, patched)
        print("PATCH APPLIED to resume_job_match.py")

        print("\nPost-patch: running hr_role suite...")
        ok, output = run_tests(TEST_FILE_NAME)
        print(output)
        if not ok:
            raise RuntimeError("hr_role suite failed after patch")

        print("\nPost-patch: running resume_match suite...")
        ok, output = run_tests("test_resume_match_*.py")
        print(output)
        post_failing = parse_failing_tests(output)
        new_failures = post_failing - pre_failing
        fixed_failures = pre_failing - post_failing
        print(f"\nPost-patch: {len(post_failing)} failing tests. "
              f"Pre-existing: {len(pre_failing)}. "
              f"New regressions: {len(new_failures)}. "
              f"Previously failing now passing: {len(fixed_failures)}.")
        if new_failures:
            print("\nNEW REGRESSIONS:")
            for name in sorted(new_failures):
                print(f"  - {name}")
            raise RuntimeError("new regressions introduced by patch")
    except BaseException as exc:
        print(f"\nFAILURE: {exc!r}")
        traceback.print_exc()
        if restore_and_verify(current_sha, backup):
            print("Live file restored. Exit code 1 (patch failed, rollback OK).")
            return 1
        print("ROLLBACK FAILED. Exit code 2.")
        return 2

    print("\nPATCH APPLIED AND TESTS PASSED.")
    print("Verification boundary: Python classifier now returns True for")
    print("Benefits, Compensation, Total Rewards, and HRIS titles.")
    print("USER VERIFIED requires the dashboard to show such jobs after a scan.")
    print(f"\nBackup: {backup.relative_to(ROOT)}")
    print(f"To undo: cp {backup.relative_to(ROOT)} resume_job_match.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
