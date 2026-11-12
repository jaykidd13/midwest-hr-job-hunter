import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path.cwd()
runner = ROOT / "tools/patch_runner.py"
tests = ROOT / "tools/test_patch_runner_recovery.py"
expected_runner = "101f4063de0220899ca94af5872eb35e06c6302f606e3b195ded7acb46681cd0"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args):
    result = subprocess.run(
        args, cwd=ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    print(result.stdout)
    if result.returncode:
        raise RuntimeError(f"Command failed: {' '.join(args)}")

if sha(runner) != expected_runner:
    raise SystemExit("STOP: runner hash does not match expected source")

original_runner = runner.read_bytes()
original_tests = tests.read_bytes()

journal_dir = ROOT / "tools/patch_journal"
journal_dir.mkdir(parents=True, exist_ok=True)
stamp = time.strftime("%Y%m%d_%H%M%S")
backup_runner = journal_dir / f"runner_before_recovery_preflight_{stamp}.py"
backup_tests = journal_dir / f"recovery_tests_before_preflight_{stamp}.py"

backup_runner.write_bytes(original_runner)
backup_tests.write_bytes(original_tests)

if sha(backup_runner) != expected_runner:
    raise SystemExit("STOP: runner backup verification failed")
if sha(backup_tests) != hashlib.sha256(original_tests).hexdigest():
    raise SystemExit("STOP: test backup verification failed")

replacement = '''def recover_locked():
    if not PENDING.exists():
        return "No interrupted patch to recover"

    journal = json.loads(PENDING.read_text(encoding="utf-8"))
    run_id = journal.get("run_id", "")
    if not isinstance(run_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,100}", run_id
    ):
        raise PatchError("Invalid recovery run ID")

    state = journal.get("state")
    if state == "committed":
        archive = JOURNAL_DIR / f"committed_{run_id}.json"
        if archive.exists() or archive.is_symlink():
            raise PatchError(f"Recovery archive already exists: {archive}")
        os.replace(PENDING, archive)
        return f"Completed journal archived: {archive.name}"

    archive = JOURNAL_DIR / f"recovered_{run_id}.json"
    if archive.exists() or archive.is_symlink():
        raise PatchError(f"Recovery archive already exists: {archive}")

    # Phase one: inspect every recorded path and hash before any mutation.
    source_records = []
    for item in journal.get("files", []):
        target = ROOT / safe_path(item["path"])
        backup_rel = Path(item["backup"])
        if backup_rel.is_absolute() or ".." in backup_rel.parts:
            raise PatchError(f"Unsafe backup path: {backup_rel}")

        backup = JOURNAL_DIR / backup_rel
        try:
            backup.resolve(strict=True).relative_to(
                JOURNAL_DIR.resolve(strict=True)
            )
        except (ValueError, FileNotFoundError):
            raise PatchError(f"Backup path escapes journal: {backup}")

        if backup.is_symlink() or not backup.is_file():
            raise PatchError(f"Backup is missing or unsafe: {backup}")
        if digest_file(backup) != item["backup_sha256"]:
            raise PatchError(f"Backup hash mismatch: {backup}")

        if target.is_symlink() or (
            target.exists() and not target.is_file()
        ):
            raise PatchError(f"Recovery target is unsafe: {target}")

        restore_temp = target.with_name(target.name + ".restore.tmp")
        if restore_temp.is_symlink():
            raise PatchError(f"Unsafe restore temporary file: {restore_temp}")
        if restore_temp.exists():
            if not restore_temp.is_file() or (
                digest_file(restore_temp) != item["original_sha256"]
            ):
                raise PatchError(
                    f"Unexpected restore temporary content: {restore_temp}"
                )

        patch_temp = target.with_name(target.name + ".patch.tmp")
        if patch_temp.exists() or patch_temp.is_symlink():
            raise PatchError(
                f"Refusing to remove unverified patch temporary file: {patch_temp}"
            )

        source_records.append(
            (target, backup, restore_temp, item["original_sha256"])
        )

    test_records = []
    for item in journal.get("tests", []):
        target = ROOT / safe_path(item["path"])
        temp = ROOT / safe_path(item["temp"])
        expected = item["expected_sha256"]

        for path in (target, temp):
            if path.is_symlink() or (
                path.exists() and not path.is_file()
            ):
                raise PatchError(f"Test recovery path is unsafe: {path}")
            if path.exists() and digest_file(path) != expected:
                raise PatchError(
                    f"Refusing to remove unexpected test content: {path}"
                )

        test_records.append((target, temp, expected))

    # Phase two: all records passed preflight. Perform recovery.
    for target, backup, restore_temp, original_hash in reversed(
        source_records
    ):
        target.parent.mkdir(parents=True, exist_ok=True)
        if not restore_temp.exists():
            shutil.copy2(backup, restore_temp)
        if digest_file(restore_temp) != original_hash:
            raise PatchError(
                f"Recovery temporary verification failed: {restore_temp}"
            )
        os.replace(restore_temp, target)
        if digest_file(target) != original_hash:
            raise PatchError(f"Recovery verification failed: {target}")

    for target, temp, expected in reversed(test_records):
        if target.exists():
            if digest_file(target) != expected:
                raise PatchError(
                    f"Test content changed during recovery: {target}"
                )
            target.unlink()
        if temp.exists():
            if digest_file(temp) != expected:
                raise PatchError(
                    f"Test temporary content changed during recovery: {temp}"
                )
            temp.unlink()

    os.replace(PENDING, archive)
    return f"Interrupted patch rolled back and verified: {archive.name}"
'''

def replace_function(source, name, new_text):
    tree = ast.parse(source)
    matches = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one top-level {name} function")
    node = matches[0]
    lines = source.splitlines(keepends=True)
    return (
        "".join(lines[:node.lineno - 1])
        + new_text
        + "\n"
        + "".join(lines[node.end_lineno:])
    )

try:
    source = original_runner.decode("utf-8")
    updated_runner = replace_function(source, "recover_locked", replacement)
    ast.parse(updated_runner)

    test_source = original_tests.decode("utf-8")
    old_temp = 'temp.write_text("partial temporary content")'
    new_temp = 'temp.write_text("expected test\\n")'
    if test_source.count(old_temp) != 1:
        raise RuntimeError("Temporary-file test anchor count was not one")
    test_source = test_source.replace(old_temp, new_temp, 1)

    old_assertion = (
        '            self.assertEqual(source.read_text(), "original source\\n")\n'
        '            self.assertEqual(\n'
        '                test_file.read_text(), "unexpected user content"\n'
    )
    new_assertion = (
        '            self.assertEqual(source.read_text(), "new source\\n")\n'
        '            self.assertEqual(\n'
        '                test_file.read_text(), "unexpected user content"\n'
    )
    if test_source.count(old_assertion) != 1:
        raise RuntimeError("Unexpected-content assertion anchor count was not one")
    test_source = test_source.replace(old_assertion, new_assertion, 1)

    ast.parse(updated_runner)
    runner.write_text(updated_runner, encoding="utf-8")
    tests.write_text(test_source, encoding="utf-8")

    run([sys.executable, "-m", "py_compile",
         "tools/patch_runner.py", "tools/test_patch_runner_recovery.py"])

    run([sys.executable, "-m", "unittest",
         "discover", "-s", "tools",
         "-p", "test_patch_runner_recovery*.py", "-v"])

    run([sys.executable, "-m", "unittest",
         "discover", "-s", "tools", "-p", "test_*.py"])

    print("PATCH APPLIED: recovery preflight")
    print(f"BACKUP RUNNER: {backup_runner}")
    print(f"BACKUP TESTS: {backup_tests}")
    print(f"RUNNER SHA256: {sha(runner)}")
    print("FOCUSED RECOVERY TESTS: passed")
    print("FULL SUITE: passed")

except Exception as exc:
    print(f"PATCH FAILED: {exc}")
    runner.write_bytes(original_runner)
    tests.write_bytes(original_tests)
    if sha(runner) != expected_runner:
        raise RuntimeError("CRITICAL: runner rollback verification failed")
    if sha(tests) != hashlib.sha256(original_tests).hexdigest():
        raise RuntimeError("CRITICAL: test rollback verification failed")
    print("ROLLBACK VERIFIED: both original files restored")
    raise SystemExit(1)
