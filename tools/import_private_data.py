#!/usr/bin/env python3
"""Safely import a private Job Hunter SQLite snapshot and resume archive."""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("APP_DATA_DIR", "/workspaces/.midwest-hr-job-hunter-data")).expanduser()
MAX_ARCHIVE_BYTES = 500 * 1024 * 1024
MAX_DATABASE_BYTES = 100 * 1024 * 1024


def _safe_member_name(name: str) -> str:
    path = PurePosixPath(name)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("Archive contains an unsafe path.")
    normalized = path.as_posix()
    if normalized not in ("jobs.db", "private_resumes") and not normalized.startswith("private_resumes/"):
        raise ValueError("Archive contains an unexpected file.")
    return normalized


def inspect_archive(archive: Path, staging: Path) -> tuple[int, int]:
    total = 0
    resume_count = 0
    seen: set[str] = set()
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        for member in members:
            name = _safe_member_name(member.name.rstrip("/"))
            if name in seen:
                raise ValueError("Archive contains duplicate paths.")
            seen.add(name)
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise ValueError("Archive contains a link or unsupported file type.")
            if name == "private_resumes" and not member.isdir():
                raise ValueError("Resume storage root must be a directory.")
            if member.isfile():
                total += member.size
                if total > MAX_ARCHIVE_BYTES:
                    raise ValueError("Unpacked private data exceeds the 500 MB safety limit.")
                if name == "jobs.db" and member.size > MAX_DATABASE_BYTES:
                    raise ValueError("Database exceeds the 100 MB safety limit.")
                if name.startswith("private_resumes/"):
                    resume_count += 1

        if "jobs.db" not in seen:
            raise ValueError("Archive does not contain jobs.db.")

        for member in members:
            name = _safe_member_name(member.name.rstrip("/"))
            target = staging.joinpath(*PurePosixPath(name).parts)
            if member.isdir():
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
                continue
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            source = tar.extractfile(member)
            if source is None:
                raise ValueError("Could not read an archive member.")
            with source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
            os.chmod(target, 0o600)

    db_path = staging / "jobs.db"
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        check = connection.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise ValueError("SQLite integrity check failed.")
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "jobs" not in tables:
            raise ValueError("Database is missing its jobs table.")
        if "resumes" in tables:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(resumes)")
            }
            if "stored_filename" in columns:
                for (stored_name,) in connection.execute(
                    "SELECT stored_filename FROM resumes WHERE stored_filename IS NOT NULL"
                ):
                    if Path(stored_name).name != stored_name or stored_name in ("", ".", ".."):
                        raise ValueError("Database contains an unsafe resume filename.")
                    if not (staging / "private_resumes" / stored_name).is_file():
                        raise ValueError("A resume referenced by the database is missing.")
    finally:
        connection.close()
    return total, resume_count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--remove-source", action="store_true")
    args = parser.parse_args()
    archive = args.archive.expanduser().resolve()
    if not archive.is_file() or archive.stat().st_size > MAX_ARCHIVE_BYTES:
        print("Import archive is missing or exceeds the 500 MB limit.", file=sys.stderr)
        return 2

    if (DATA_DIR / "jobs.db").exists() or (DATA_DIR / "private_resumes").exists():
        print("Destination already contains private data. Refusing to overwrite it.", file=sys.stderr)
        return 3

    DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(DATA_DIR, 0o700)
    staging = Path(tempfile.mkdtemp(prefix=".private-import-", dir=DATA_DIR))
    try:
        total, resume_count = inspect_archive(archive, staging)
        if args.dry_run:
            print(f"Validated private archive: database integrity OK, {resume_count} resume files, {total} bytes.")
            return 0

        staged_resumes = staging / "private_resumes"
        if not staged_resumes.exists():
            staged_resumes.mkdir(mode=0o700)
        os.chmod(staged_resumes, 0o700)
        os.replace(staged_resumes, DATA_DIR / "private_resumes")
        os.replace(staging / "jobs.db", DATA_DIR / "jobs.db")
        try:
            os.chmod(DATA_DIR / "jobs.db", 0o600)
        except OSError:
            pass
        print(f"Private data imported: SQLite integrity OK, {resume_count} resume files, {total} bytes.")
        if args.remove_source:
            archive.unlink()
            print("Temporary transfer archive removed.")
        return 0
    except (OSError, sqlite3.Error, tarfile.TarError, ValueError) as exc:
        print(f"Private data import failed: {exc}", file=sys.stderr)
        return 4
    finally:
        shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
