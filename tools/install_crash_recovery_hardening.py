import ast
import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"

EXPECTED = {
    "tools/patch_runner.py":
        "ba111192b8f6787149246aa8cd3068db7e796e065d2e9e502abee796535dcd12",
    "tools/test_patch_runner_recovery.py":
        "8493c69e16f425a73aff0d51e8732b5fb95321fd73a9e5ae1377768aa2413ee6",
    "tools/test_patch_runner_recovery_preflight.py":
        "99be75bba7f2b1276062e3d2375ded7244c2e85406a8b5f9d753ef1de0eec2bf",
    "tools/test_patch_runner_crash_safety.py":
        "bd7c6eff640a6af73942c23b417767f535dc06e607bcfdbf51a93d97bbd8921b",
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one anchor, found {count}"
        )
    return source.replace(old, new, 1)

def replace_function(source, name, replacement):
    tree = ast.parse(source)
    matches = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected one top-level function {name}, found {len(matches)}"
        )
    lines = source.splitlines(keepends=True)
    node = matches[0]
    start = node.lineno - 1
    end = node.end_lineno
    replacement = replacement.rstrip() + "\n\n"
    return "".join(lines[:start]) + replacement + "".join(lines[end:])

RECOVER_FUNCTION = r'''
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
'''

COMMIT_FUNCTION = r'''
def commit_locked(patch, patch_hash, db_hash):
    run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    run_dir = JOURNAL_DIR / run_id
    run_dir.mkdir(parents=True)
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
'''

def main():
    originals = {}
    for relative, expected in EXPECTED.items():
        path = ROOT / relative
        if not path.is_file():
            raise RuntimeError(f"Required file missing: {relative}")
        data = path.read_bytes()
        actual = sha(data)
        if actual != expected:
            raise RuntimeError(
                f"SOURCE HASH MISMATCH: {relative}\n"
                f"Expected: {expected}\nActual:   {actual}"
            )
        originals[relative] = data
        print(f"SOURCE HASH VERIFIED: {relative}")

    runner = originals["tools/patch_runner.py"].decode("utf-8")
    runner = replace_function(runner, "recover_locked", RECOVER_FUNCTION)
    runner = replace_function(runner, "commit_locked", COMMIT_FUNCTION)

    recovery = originals[
        "tools/test_patch_runner_recovery.py"
    ].decode("utf-8")
    recovery = replace_once(
        recovery,
        '''                "original_sha256": hashlib.sha256(
                    b"original source\\n"
                ).hexdigest(),
''',
        '''                "original_sha256": hashlib.sha256(
                    b"original source\\n"
                ).hexdigest(),
                "patched_sha256": hashlib.sha256(
                    b"new source\\n"
                ).hexdigest(),
                "patch_temp": "app.py.run1.patch.tmp",
''',
        "recovery fixture source metadata",
    )

    preflight = originals[
        "tools/test_patch_runner_recovery_preflight.py"
    ].decode("utf-8")
    preflight = replace_once(
        preflight,
        '''                    "original_sha256": hashlib.sha256(
                        b"original source\\n"
                    ).hexdigest(),
''',
        '''                    "original_sha256": hashlib.sha256(
                        b"original source\\n"
                    ).hexdigest(),
                    "patched_sha256": hashlib.sha256(
                        b"new source\\n"
                    ).hexdigest(),
                    "patch_temp": "app.py.run1.patch.tmp",
''',
        "preflight fixture source metadata",
    )

    staged = {
        "tools/patch_runner.py": runner.encode("utf-8"),
        "tools/test_patch_runner_recovery.py": recovery.encode("utf-8"),
        "tools/test_patch_runner_recovery_preflight.py":
            preflight.encode("utf-8"),
        "tools/test_patch_runner_crash_safety.py":
            originals["tools/test_patch_runner_crash_safety.py"],
    }

    for relative, data in staged.items():
        compile(data, relative, "exec")

    journal_dir = TOOLS / "patch_journal"
    journal_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = journal_dir / (
        "crash_recovery_hardening_" + time.strftime("%Y%m%d_%H%M%S")
    )
    if backup_dir.exists():
        raise RuntimeError(f"Backup directory already exists: {backup_dir}")
    backup_dir.mkdir()

    for relative, data in originals.items():
        backup = backup_dir / Path(relative).name
        backup.write_bytes(data)
        if sha(backup.read_bytes()) != sha(data):
            raise RuntimeError(f"Backup verification failed: {backup}")

    print("BACKUPS VERIFIED:", len(originals))

    installed = []
    try:
        for relative, data in staged.items():
            path = ROOT / relative
            path.write_bytes(data)
            if path.read_bytes() != data:
                raise RuntimeError(f"Installed file verification failed: {relative}")
            installed.append(relative)
            print("INSTALLED:", relative)

        focused = [
            "tools.test_patch_runner_crash_safety",
            "tools.test_patch_runner_recovery",
            "tools.test_patch_runner_recovery_preflight",
        ]
        result = subprocess.run(
            [sys.executable, "-m", "unittest", *focused, "-v"],
            cwd=ROOT, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print("\n===== FOCUSED RECOVERY TESTS =====")
        print(result.stdout)
        if result.returncode:
            raise RuntimeError("Focused recovery tests failed")

        result = subprocess.run(
            [
                sys.executable, "-m", "unittest", "discover",
                "-s", "tools", "-p", "test_*.py", "-v",
            ],
            cwd=ROOT, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print("\n===== FULL TOOLS TEST SUITE =====")
        print(result.stdout)
        if result.returncode:
            raise RuntimeError("Full tools test suite failed")

        for relative in staged:
            compile(
                (ROOT / relative).read_bytes(),
                relative,
                "exec",
            )

        print("\nPATCH APPLIED: crash recovery hardening")
        print("FOCUSED RECOVERY TESTS: PASSED")
        print("FULL TOOLS SUITE: PASSED")
        print("BACKUP DIRECTORY:", backup_dir)
        print("RUNNER SHA256:", sha((ROOT / "tools/patch_runner.py").read_bytes()))

    except Exception as exc:
        print("\nINSTALL FAILED:", type(exc).__name__, str(exc))
        print("ROLLING BACK INSTALLED FILES")
        for relative in reversed(installed):
            backup = backup_dir / Path(relative).name
            destination = ROOT / relative
            shutil.copy2(backup, destination)
            if sha(destination.read_bytes()) != sha(originals[relative]):
                raise RuntimeError(
                    f"ROLLBACK VERIFICATION FAILED: {relative}"
                )
        print("ROLLBACK: VERIFIED")
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nINSTALLER STOPPED: {type(exc).__name__}: {exc}")
        sys.exit(1)
