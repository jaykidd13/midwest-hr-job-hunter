"""Verified, data-only patch runner for Midwest HR Job Hunter."""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
PATCH_DIR = TOOLS / "patches"
JOURNAL_DIR = TOOLS / "patch_journal"
LOCK_DIR = TOOLS / ".patch_runner.lock"
PENDING = JOURNAL_DIR / "pending.json"
RUNNER = Path(__file__).resolve()
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules",
    ".pytest_cache", ".mypy_cache", "uploads", "resumes",
    "instance", "logs", "backups", "patch_journal",
    ".patch_runner.lock",
}
EXCLUDED_FILES = {
    ".env", ".env.local", ".env.production",
    "jobs.db", "jobs.db-wal", "jobs.db-shm",
}
DB_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


class PatchError(Exception):
    pass


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest_file(path):
    return digest_bytes(Path(path).read_bytes())


def safe_path(relative):
    if not isinstance(relative, str) or not relative:
        raise PatchError("Invalid empty path")
    if "\\" in relative or "\x00" in relative:
        raise PatchError(f"Invalid path syntax: {relative!r}")
    p = Path(relative)
    if p.is_absolute() or any(x in ("", ".", "..") for x in p.parts):
        raise PatchError(f"Unsafe relative path: {relative}")
    if p.suffix.lower() in DB_SUFFIXES or p.name in EXCLUDED_FILES:
        raise PatchError(f"Database or protected file rejected: {relative}")
    target = ROOT / p
    if not target.resolve().is_relative_to(ROOT.resolve()):
        raise PatchError(f"Path escapes project: {relative}")
    cursor = ROOT
    for part in p.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise PatchError(f"Symlink target rejected: {relative}")
    return p


def validate_patch(data):
    if not isinstance(data, dict) or data.get("version") != 1:
        raise PatchError("Patch must be a version 1 JSON object")
    patch_id = data.get("id")
    if not isinstance(patch_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{3,64}", patch_id):
        raise PatchError("Invalid patch id")
    files = data.get("files")
    tests = data.get("tests")
    markers = data.get("regression_markers")
    if not isinstance(files, list) or not files:
        raise PatchError("Patch must contain at least one source file")
    if not isinstance(tests, list) or not tests:
        raise PatchError("Patch must add at least one regression test")
    if not isinstance(markers, list) or not markers or not all(
        isinstance(x, str) and x.strip() for x in markers
    ):
        raise PatchError("Explicit regression failure markers are required")

    seen = set()
    for item in files:
        if not isinstance(item, dict):
            raise PatchError("Invalid source file entry")
        rel = safe_path(item.get("path"))
        if rel.as_posix() in seen:
            raise PatchError(f"Duplicate target: {rel}")
        seen.add(rel.as_posix())
        if rel.parts[0] == "tools" and rel.name in {
            "patch_runner.py", "test_patch_runner.py"
        }:
            raise PatchError("The patch runner and its tests are protected")
        if not isinstance(item.get("expected_sha256"), str) or not re.fullmatch(
            r"[0-9a-f]{64}", item["expected_sha256"]
        ):
            raise PatchError(f"Missing valid source hash: {rel}")
        replacements = item.get("replacements")
        if not isinstance(replacements, list) or not replacements:
            raise PatchError(f"No replacements supplied for {rel}")
        for change in replacements:
            if not isinstance(change, dict):
                raise PatchError("Invalid replacement entry")
            old, new = change.get("old"), change.get("new")
            if not isinstance(old, str) or not old:
                raise PatchError("Replacement anchor must be non-empty text")
            if not isinstance(new, str):
                raise PatchError("Replacement text must be a string")

    test_paths = set()
    for item in tests:
        if not isinstance(item, dict):
            raise PatchError("Invalid regression test entry")
        rel = safe_path(item.get("path"))
        if (
            len(rel.parts) != 2
            or rel.parts[0] != "tools"
            or not re.fullmatch(r"test_[A-Za-z0-9_]+\.py", rel.name)
        ):
            raise PatchError("New tests must be tools/test_*.py files")
        if rel.as_posix() in test_paths or (ROOT / rel).exists():
            raise PatchError(f"Test file already exists or is duplicated: {rel}")
        test_paths.add(rel.as_posix())
        if not isinstance(item.get("content"), str) or not item["content"].strip():
            raise PatchError(f"Empty test content: {rel}")
    return data


def load_patch(path, expected_hash):
    patch_path = Path(path).resolve()
    raw = patch_path.read_bytes()
    actual = digest_bytes(raw)
    if actual != expected_hash:
        raise PatchError(
            f"PATCH HASH MISMATCH: expected {expected_hash}, got {actual}"
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise PatchError(f"Invalid patch JSON: {exc}") from exc
    validate_patch(data)
    return data, actual


def apply_to_copy(stage, patch):
    for item in patch["files"]:
        target = stage / safe_path(item["path"])
        if not target.is_file():
            raise PatchError(f"Source file missing: {item['path']}")
        source = target.read_text(encoding="utf-8")
        for change in item["replacements"]:
            count = source.count(change["old"])
            if count != 1:
                raise PatchError(
                    f"{item['path']}: anchor count is {count}, expected exactly 1"
                )
            source = source.replace(change["old"], change["new"], 1)
        target.write_text(source, encoding="utf-8")
    for item in patch["tests"]:
        target = stage / safe_path(item["path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item["content"], encoding="utf-8")


def ignore_copy(directory, names):
    base = Path(directory)
    ignored = []
    for name in names:
        path = base / name
        if (
            name in EXCLUDED_DIRS
            or name in EXCLUDED_FILES
            or path.is_symlink()
            or path.suffix.lower() in DB_SUFFIXES
            or name.endswith(("-wal", "-shm"))
        ):
            ignored.append(name)
    return ignored


def copy_project(destination):
    shutil.copytree(ROOT, destination, ignore=ignore_copy)


def run_command(stage, args, timeout=120):
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(stage), str(stage / "tools")]
    )
    env.pop("PYTHONHOME", None)
    return subprocess.run(
        [sys.executable, *args],
        cwd=stage,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
    )


def test_summary(output):
    match = re.search(r"Ran (\d+) tests? in ([\d.]+)s", output)
    if not match:
        raise PatchError("Test count missing from unittest output")
    return int(match.group(1)), match.group(2)


def run_structured_suite(stage, start_dir="tools", pattern="test_*.py"):
    import json
    from patch_test_results import validate_result

    helper = stage / "tools" / "patch_test_results.py"
    if not helper.is_file():
        raise PatchError("Structured test result helper is missing from stage")

    with tempfile.TemporaryDirectory(prefix="hrjh-test-result-") as temp:
        result_path = Path(temp) / "result.json"
        command = run_command(
            stage,
            [
                str(helper),
                "--start-dir", str(start_dir),
                "--pattern", str(pattern),
                "--result-file", str(result_path),
            ],
        )

        if command.returncode != 0:
            raise PatchError(
                "Structured test collector process failed:\n"
                + command.stdout[-10000:]
            )

        if not result_path.is_file():
            raise PatchError(
                "Structured test collector did not create its result file:\n"
                + command.stdout[-6000:]
            )

        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
            validate_result(payload)
        except Exception as exc:
            raise PatchError(
                f"Invalid structured test result: {type(exc).__name__}: {exc}\n"
                + command.stdout[-6000:]
            ) from exc

        return payload, command.stdout



def run_full_suite(stage):
    payload, command_output = run_structured_suite(stage)
    count, duration = test_summary(payload["output"])

    bad = [
        record for record in payload["records"]
        if record["outcome"] != "success"
    ]
    if bad:
        details = "\n".join(
            f"{record['outcome'].upper()}: {record['id']}\n"
            f"{record['detail']}"
            for record in bad
        )
        raise PatchError(
            "Full suite contained non-success outcomes "
            f"({len(bad)} of {count}):\n{details}\n"
            + payload["output"][-8000:]
        )

    outcomes = {
        record["id"]: record["outcome"]
        for record in payload["records"]
    }
    return count, duration, payload["output"], outcomes



def run_regressions(stage, patch, expect_failure):
    collected_ids = set()

    for item in patch["tests"]:
        test_path = stage / safe_path(item["path"])
        if not test_path.is_file():
            raise PatchError(
                f"Regression test file is missing: {item['path']}"
            )

        start_dir = str(test_path.parent.relative_to(stage))
        payload, command_output = run_structured_suite(
            stage,
            start_dir=start_dir,
            pattern=test_path.name,
        )

        count, duration = test_summary(payload["output"])
        records = payload["records"]

        if count < 1:
            raise PatchError(
                f"No tests discovered in {item['path']}"
            )

        ids = {record["id"] for record in records}
        if len(ids) != len(records):
            raise PatchError(
                f"Duplicate regression test IDs in {item['path']}"
            )
        collected_ids.update(ids)

        if expect_failure:
            invalid = [
                record for record in records
                if record["outcome"] not in {"success", "failure"}
            ]
            if invalid:
                details = "\n".join(
                    f"{record['outcome'].upper()}: {record['id']}\n"
                    f"{record['detail']}"
                    for record in invalid
                )
                raise PatchError(
                    "Original-source regression run had an invalid "
                    f"outcome in {item['path']}:\n{details}"
                )

            failures = [
                record for record in records
                if record["outcome"] == "failure"
            ]
            if not failures:
                raise PatchError(
                    "Regression tests did not produce an actual "
                    f"assertion failure on original source: {item['path']}"
                )

            markers = patch["regression_markers"]
            if not markers:
                raise PatchError("No regression markers were declared")

            for failure in failures:
                if not any(
                    marker in failure["detail"] for marker in markers
                ):
                    raise PatchError(
                        "An assertion failure did not contain a declared "
                        f"regression marker: {failure['id']}\n"
                        f"{failure['detail']}"
                    )

            for marker in markers:
                if not any(
                    marker in failure["detail"] for failure in failures
                ):
                    raise PatchError(
                        "Expected marker was not found in an actual "
                        f"assertion traceback: {marker!r}"
                    )

        else:
            bad = [
                record for record in records
                if record["outcome"] != "success"
            ]
            if bad:
                details = "\n".join(
                    f"{record['outcome'].upper()}: {record['id']}\n"
                    f"{record['detail']}"
                    for record in bad
                )
                raise PatchError(
                    f"Regression tests failed after patch: {item['path']}\n"
                    f"{details}\n"
                    + payload["output"][-6000:]
                )

    return collected_ids



def fsync_file(path):
    with open(path, "rb") as stream:
        os.fsync(stream.fileno())


def write_json_atomic(path, data):
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    encoded = json.dumps(data, indent=2, sort_keys=True).encode("utf-8")
    with open(temp, "wb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def acquire_lock():
    LOCK_DIR.parent.mkdir(parents=True, exist_ok=True)
    try:
        LOCK_DIR.mkdir()
    except FileExistsError:
        owner_path = LOCK_DIR / "owner.json"
        try:
            owner = json.loads(owner_path.read_text())
            pid = int(owner["pid"])
            age = time.time() - float(owner["created"])
        except Exception:
            raise PatchError(
                "Lock exists but owner cannot be verified. Inspect "
                f"{LOCK_DIR} and remove it manually only if no runner is active."
            )
        if age < 60:
            raise PatchError(f"Patch lock is active or too recent (PID {pid})")
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            shutil.rmtree(LOCK_DIR)
            LOCK_DIR.mkdir()
        except PermissionError:
            raise PatchError("Cannot verify lock owner. Refusing stale-lock removal.")
        else:
            raise PatchError(f"Lock owner PID {pid} still exists. Refusing removal.")
    write_json_atomic(
        LOCK_DIR / "owner.json",
        {"pid": os.getpid(), "created": time.time()},
    )


def release_lock():
    if LOCK_DIR.exists():
        shutil.rmtree(LOCK_DIR)



def recover_locked():
    if not PENDING.exists():
        return "No interrupted patch to recover"

    try:
        journal = json.loads(PENDING.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PatchError(f"Pending journal cannot be read: {exc}")

    if not isinstance(journal, dict):
        raise PatchError("Pending journal must be an object")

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

    if state != "prepared":
        raise PatchError(f"Unsupported pending journal state: {state!r}")

    if journal.get("version") not in (1, 2):
        raise PatchError("Unsupported pending journal version")

    files = journal.get("files")
    tests = journal.get("tests")
    if not isinstance(files, list) or not files:
        raise PatchError("Pending journal has no valid source records")
    if not isinstance(tests, list):
        raise PatchError("Pending journal test records are invalid")

    archive = JOURNAL_DIR / f"recovered_{run_id}.json"
    if archive.exists() or archive.is_symlink():
        raise PatchError(f"Recovery archive already exists: {archive}")

    # Phase one is read-only. Every source, backup, temporary path,
    # and newly created test is checked before recovery changes anything.
    source_records = []
    seen_sources = set()
    seen_temps = set()

    for item in files:
        if not isinstance(item, dict):
            raise PatchError("Invalid source recovery record")

        required = (
            "path", "backup", "backup_sha256",
            "original_sha256", "patched_sha256", "patch_temp",
        )
        if any(key not in item for key in required):
            raise PatchError(
                "Incomplete source journal metadata. "
                "Refusing unsafe legacy recovery."
            )

        target_rel = safe_path(item["path"])
        if target_rel.as_posix() in seen_sources:
            raise PatchError(f"Duplicate recovery source: {target_rel}")
        seen_sources.add(target_rel.as_posix())
        target = ROOT / target_rel

        original_hash = item["original_sha256"]
        patched_hash = item["patched_sha256"]
        backup_hash = item["backup_sha256"]

        for label, value in (
            ("original", original_hash),
            ("patched", patched_hash),
            ("backup", backup_hash),
        ):
            if not isinstance(value, str) or not re.fullmatch(
                r"[0-9a-f]{64}", value
            ):
                raise PatchError(
                    f"Invalid {label} hash in journal for {target_rel}"
                )

        if backup_hash != original_hash:
            raise PatchError(
                f"Backup and original hashes disagree: {target_rel}"
            )

        backup_rel = Path(item["backup"])
        if (
            backup_rel.is_absolute()
            or "\\" in item["backup"]
            or any(part in ("", ".", "..") for part in backup_rel.parts)
        ):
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
        if digest_file(backup) != backup_hash:
            raise PatchError(f"Backup hash mismatch: {backup}")

        if target.is_symlink() or not target.is_file():
            raise PatchError(
                f"Recovery source is missing or unsafe: {target}"
            )

        live_hash = digest_file(target)
        if live_hash not in {original_hash, patched_hash}:
            raise PatchError(
                f"Source changed outside this patch. Refusing to overwrite: "
                f"{target}\n"
                f"Original: {original_hash}\n"
                f"Patched:  {patched_hash}\n"
                f"Current:  {live_hash}"
            )

        expected_temp = target.with_name(
            target.name + "." + run_id + ".patch.tmp"
        )
        expected_temp_rel = expected_temp.relative_to(ROOT).as_posix()
        patch_temp_rel = safe_path(item["patch_temp"])

        if patch_temp_rel.as_posix() != expected_temp_rel:
            raise PatchError(
                f"Unrecognized source temporary path: {patch_temp_rel}"
            )

        patch_temp = ROOT / patch_temp_rel
        if patch_temp_rel.as_posix() in seen_temps:
            raise PatchError(
                f"Duplicate recovery temporary path: {patch_temp_rel}"
            )
        seen_temps.add(patch_temp_rel.as_posix())

        if patch_temp.is_symlink() or (
            patch_temp.exists() and not patch_temp.is_file()
        ):
            raise PatchError(
                f"Source patch temporary path is unsafe: {patch_temp}"
            )

        restore_temp = target.with_name(target.name + ".restore.tmp")
        if restore_temp.is_symlink():
            raise PatchError(
                f"Unsafe restore temporary file: {restore_temp}"
            )
        if restore_temp.exists():
            if not restore_temp.is_file() or (
                digest_file(restore_temp) != original_hash
            ):
                raise PatchError(
                    f"Unexpected restore temporary content: {restore_temp}"
                )

        source_records.append((
            target, backup, restore_temp, original_hash, patch_temp
        ))

    test_records = []
    seen_test_paths = set()

    for item in tests:
        if not isinstance(item, dict):
            raise PatchError("Invalid test recovery record")

        target = ROOT / safe_path(item["path"])
        temp = ROOT / safe_path(item["temp"])
        expected = item["expected_sha256"]

        if not isinstance(expected, str) or not re.fullmatch(
            r"[0-9a-f]{64}", expected
        ):
            raise PatchError(f"Invalid expected test hash: {target}")

        for path in (target, temp):
            rel = path.relative_to(ROOT).as_posix()
            if rel in seen_test_paths:
                raise PatchError(f"Duplicate test recovery path: {rel}")
            seen_test_paths.add(rel)

            if path.is_symlink() or (
                path.exists() and not path.is_file()
            ):
                raise PatchError(f"Test recovery path is unsafe: {path}")

            if path.exists() and digest_file(path) != expected:
                raise PatchError(
                    f"Refusing to remove unexpected test content: {path}"
                )

        test_records.append((target, temp, expected))

    # Phase two begins only after every record passes preflight.
    for target, backup, restore_temp, original_hash, patch_temp in reversed(
        source_records
    ):
        if not restore_temp.exists():
            shutil.copy2(backup, restore_temp)

        if digest_file(restore_temp) != original_hash:
            raise PatchError(
                f"Recovery temporary verification failed: {restore_temp}"
            )

        os.replace(restore_temp, target)

        if digest_file(target) != original_hash:
            raise PatchError(f"Recovery verification failed: {target}")

        if patch_temp.exists():
            patch_temp.unlink()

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






def commit_locked(patch, patch_hash, db_hash):
    run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    run_dir = JOURNAL_DIR / run_id
    run_dir_created = False
    pending_preexisting = PENDING.exists() or PENDING.is_symlink()
    try:
        run_dir.mkdir(parents=True)
        run_dir_created = True
        entries = []
        test_entries = []

        # Calculate the exact bytes that will be committed before writing
        # the prepared journal. Recovery therefore knows both valid states.
        for index, item in enumerate(patch["files"]):
            target = ROOT / safe_path(item["path"])
            if not target.is_file():
                raise PatchError(f"Source missing before commit: {target}")

            original = target.read_bytes()
            actual = digest_bytes(original)
            if actual != item["expected_sha256"]:
                raise PatchError(f"Source changed before commit: {item['path']}")

            content = target.read_text(encoding="utf-8")
            for change in item["replacements"]:
                if content.count(change["old"]) != 1:
                    raise PatchError(
                        f"Live anchor drift detected in {item['path']}"
                    )
                content = content.replace(change["old"], change["new"], 1)

            patched_bytes = content.encode("utf-8")
            patched_hash = digest_bytes(patched_bytes)

            temp = target.with_name(
                target.name + "." + run_id + ".patch.tmp"
            )
            if temp.exists() or temp.is_symlink():
                raise PatchError(f"Temporary patch file already exists: {temp}")

            backup_name = f"{index:03d}.backup"
            backup = run_dir / backup_name
            backup.write_bytes(original)
            fsync_file(backup)

            entries.append({
                "path": item["path"],
                "backup": f"{run_id}/{backup_name}",
                "backup_sha256": digest_file(backup),
                "original_sha256": actual,
                "patched_sha256": patched_hash,
                "patch_temp": temp.relative_to(ROOT).as_posix(),
            })

        for index, item in enumerate(patch["tests"]):
            target = ROOT / safe_path(item["path"])
            if target.exists() or target.is_symlink():
                raise PatchError(
                    f"Regression test appeared during commit: {target}"
                )

            temp = target.with_name(
                target.name + "." + run_id + ".patch.tmp"
            )
            if temp.exists() or temp.is_symlink():
                raise PatchError(f"Temporary test file already exists: {temp}")

            test_entries.append({
                "path": item["path"],
                "temp": temp.relative_to(ROOT).as_posix(),
                "expected_sha256": digest_bytes(
                    item["content"].encode("utf-8")
                ),
            })

        journal = {
            "version": 2,
            "run_id": run_id,
            "patch_id": patch["id"],
            "patch_sha256": patch_hash,
            "state": "prepared",
            "created": time.time(),
            "files": entries,
            "tests": test_entries,
        }
        write_json_atomic(PENDING, journal)
    except Exception as preparation_error:
        if (
            run_dir_created
            and not pending_preexisting
            and not PENDING.exists()
            and not PENDING.is_symlink()
        ):
            try:
                if run_dir.is_dir() and not run_dir.is_symlink():
                    shutil.rmtree(run_dir)
                elif run_dir.exists() or run_dir.is_symlink():
                    raise PatchError(
                        f"Run directory changed during cleanup: {run_dir}"
                    )
            except Exception as cleanup_error:
                if hasattr(preparation_error, "add_note"):
                    preparation_error.add_note(
                        f"Run directory cleanup also failed: {cleanup_error!r}"
                    )
        raise


    try:
        for item, record in zip(patch["files"], entries):
            target = ROOT / safe_path(item["path"])
            if digest_file(target) != record["original_sha256"]:
                raise PatchError(
                    f"Source changed after journal preparation: {item['path']}"
                )

            content = target.read_text(encoding="utf-8")
            for change in item["replacements"]:
                if content.count(change["old"]) != 1:
                    raise PatchError(
                        f"Live anchor drift detected in {item['path']}"
                    )
                content = content.replace(change["old"], change["new"], 1)

            encoded = content.encode("utf-8")
            if digest_bytes(encoded) != record["patched_sha256"]:
                raise PatchError(
                    f"Prepared patched hash mismatch: {item['path']}"
                )

            temp = ROOT / safe_path(record["patch_temp"])
            with open(temp, "wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())

            os.replace(temp, target)

            if digest_file(target) != record["patched_sha256"]:
                raise PatchError(
                    f"Committed source verification failed: {target}"
                )

        for item, record in zip(patch["tests"], test_entries):
            target = ROOT / safe_path(item["path"])
            temp = ROOT / safe_path(record["temp"])
            encoded = item["content"].encode("utf-8")

            with open(temp, "wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())

            os.replace(temp, target)

            if digest_file(target) != record["expected_sha256"]:
                raise PatchError(
                    f"Created test verification failed: {target}"
                )

        for item, record in zip(patch["files"], entries):
            target = ROOT / safe_path(item["path"])
            if (
                not target.is_file()
                or digest_file(target) != record["patched_sha256"]
            ):
                raise PatchError(
                    f"Committed file missing or changed: {target}"
                )

        db = ROOT / "jobs.db"
        current_db_hash = digest_file(db) if db.is_file() else "MISSING"
        if current_db_hash != db_hash:
            raise PatchError(
                "Production database changed during patch. "
                "Code changes and created tests will be rolled back."
            )

        journal["state"] = "committed"
        write_json_atomic(PENDING, journal)
        archive = JOURNAL_DIR / f"committed_{run_id}.json"
        os.replace(PENDING, archive)
        return run_id

    except Exception:
        recover_locked()
        raise




def status():
    print(f"PROJECT: {ROOT}")
    print(f"RUNNER SHA256: {digest_file(RUNNER)}")
    print(f"PATCH DIRECTORY: {PATCH_DIR}")
    print(f"JOURNAL DIRECTORY: {JOURNAL_DIR}")
    print(f"INTERRUPTED JOURNAL: {'YES' if PENDING.exists() else 'NO'}")
    print(f"LOCK PRESENT: {'YES' if LOCK_DIR.exists() else 'NO'}")
    print(f"PATCH FILES: {len(list(PATCH_DIR.glob('*.json')))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("recover")
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("patch")
    validate_parser.add_argument("--sha256", required=True)
    apply_parser = sub.add_parser("apply")
    apply_parser.add_argument("patch")
    apply_parser.add_argument("--sha256", required=True)
    args = parser.parse_args()

    if args.command == "status":
        status()
        return 0

    acquire_lock()
    try:
        recovery = recover_locked()
        print("RECOVERY:", recovery)
        if args.command == "recover":
            return 0

        patch, patch_hash = load_patch(args.patch, args.sha256)
        print("PATCH:", patch["id"])
        print("PATCH SHA256:", patch_hash)
        print("RUNNER SHA256:", digest_file(RUNNER))

        for item in patch["files"]:
            target = ROOT / safe_path(item["path"])
            if not target.is_file():
                raise PatchError(f"Source missing: {item['path']}")
            actual = digest_file(target)
            if actual != item["expected_sha256"]:
                raise PatchError(
                    f"SOURCE HASH MISMATCH: {item['path']}\n"
                    f"Expected: {item['expected_sha256']}\n"
                    f"Actual:   {actual}"
                )

        if args.command == "validate":
            print("VALIDATION: structure and source hashes passed")
            return 0

        db = ROOT / "jobs.db"
        db_hash = digest_file(db) if db.is_file() else "MISSING"

        with tempfile.TemporaryDirectory(prefix="hrjh-patch-") as temp:
            original_stage = Path(temp) / "original"
            patched_stage = Path(temp) / "patched"
            copy_project(original_stage)
            copy_project(patched_stage)

            baseline_count, baseline_time, _, baseline_outcomes = (
                run_full_suite(original_stage)
            )
            baseline_ids = set(baseline_outcomes)
            print(
                f"BASELINE SUITE: {baseline_count} passed, "
                f"{baseline_time}s"
            )

            regression_ids = set()
            for item in patch["tests"]:
                target = original_stage / safe_path(item["path"])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(item["content"], encoding="utf-8")

            regression_ids = run_regressions(
                original_stage, patch, expect_failure=True
            )
            print(
                "REGRESSION GATE: actual assertion failures confirmed "
                "on original source"
            )

            apply_to_copy(patched_stage, patch)

            patched_regression_ids = run_regressions(
                patched_stage, patch, expect_failure=False
            )
            if patched_regression_ids != regression_ids:
                raise PatchError(
                    "Regression test identities changed between "
                    "original and patched stages"
                )
            print("REGRESSION GATE: all regression tests passed")

            (
                patched_count,
                patched_time,
                _,
                patched_outcomes,
            ) = run_full_suite(patched_stage)

            patched_ids = set(patched_outcomes)
            if not baseline_ids.issubset(patched_ids):
                missing = sorted(baseline_ids - patched_ids)
                raise PatchError(
                    "Patched suite lost baseline tests:\n"
                    + "\n".join(missing)
                )

            expected_new_ids = regression_ids - baseline_ids
            actual_new_ids = patched_ids - baseline_ids
            if actual_new_ids != expected_new_ids:
                raise PatchError(
                    "Patched suite test identity mismatch.\n"
                    f"Expected new IDs: {sorted(expected_new_ids)}\n"
                    f"Actual new IDs:   {sorted(actual_new_ids)}"
                )

            print(
                f"PATCHED SUITE: {patched_count} passed, "
                f"{patched_time}s"
            )
            print(
                "TEST IDENTITY CHECK: baseline preserved and "
                "all added regression tests included"
            )

        for item in patch["files"]:
            target = ROOT / safe_path(item["path"])
            if digest_file(target) != item["expected_sha256"]:
                raise PatchError(
                    f"Live source changed during testing: {item['path']}"
                )

        for item in patch["tests"]:
            if (ROOT / safe_path(item["path"])).exists():
                raise PatchError(
                    f"Test target appeared during testing: {item['path']}"
                )

        run_id = commit_locked(patch, patch_hash, db_hash)
        print("PATCH APPLIED:", run_id)
        print("DATABASE HASH VERIFIED BEFORE COMMIT: True")
        print("RESULT: PATCH APPLIED AND ALL STAGED TESTS PASSED")
        return 0

    except Exception as exc:
        print(
            f"PATCH RUNNER ERROR: {type(exc).__name__}: {exc}"
        )
        return 1
    finally:
        release_lock()



if __name__ == "__main__":
    raise SystemExit(main())
