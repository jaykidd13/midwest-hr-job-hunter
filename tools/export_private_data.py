#!/usr/bin/env python3
"""Create a consistent, private Job Hunter database and resume transfer archive."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    source_db = project / "jobs.db"
    source_resumes = project / "private_resumes"
    output = args.output.expanduser().resolve()

    if not source_db.is_file() or source_db.is_symlink():
        print("The Job Hunter jobs.db file is missing or is a symlink.", file=sys.stderr)
        return 2
    if source_resumes.is_symlink() or (source_resumes.exists() and not source_resumes.is_dir()):
        print("The private_resumes path is not a safe directory.", file=sys.stderr)
        return 2

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="job-hunter-private-export-") as temp:
        staging = Path(temp)
        snapshot = staging / "jobs.db"
        source = sqlite3.connect(f"file:{source_db}?mode=ro", uri=True, timeout=30)
        destination = sqlite3.connect(snapshot)
        try:
            source.backup(destination)
            result = destination.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError("The SQLite snapshot failed its integrity check.")
            tables = {
                row[0] for row in destination.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "jobs" not in tables:
                raise RuntimeError("The database is missing its jobs table.")
            referenced = set()
            if "resumes" in tables:
                columns = {
                    row[1] for row in destination.execute("PRAGMA table_info(resumes)")
                }
                if "stored_filename" in columns:
                    for (filename,) in destination.execute(
                        "SELECT stored_filename FROM resumes WHERE stored_filename IS NOT NULL"
                    ):
                        if Path(filename).name != filename or filename in ("", ".", ".."):
                            raise RuntimeError("The database contains an unsafe resume filename.")
                        referenced.add(filename)
        finally:
            destination.close()
            source.close()

        copied = staging / "private_resumes"
        copied.mkdir(mode=0o700)
        resume_count = 0
        if source_resumes.exists():
            for item in source_resumes.iterdir():
                if item.is_symlink():
                    raise RuntimeError("Resume storage contains a symbolic link.")
                if item.is_dir():
                    raise RuntimeError("Unexpected nested directory in resume storage.")
                if not item.is_file():
                    raise RuntimeError("Resume storage contains a non-regular file.")
                shutil.copy2(item, copied / item.name)
                os.chmod(copied / item.name, 0o600)
                resume_count += 1

        missing = referenced - {p.name for p in copied.iterdir()}
        if missing:
            raise RuntimeError("One or more resumes referenced by the database are missing.")

        with tarfile.open(output, "w:gz", compresslevel=6) as archive:
            archive.add(snapshot, arcname="jobs.db")
            archive.add(copied, arcname="private_resumes")

    hasher = hashlib.sha256()
    with output.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    print(
        f"Private snapshot ready: SQLite integrity OK; {resume_count} resume files; "
        f"{output.stat().st_size} archive bytes; SHA256 {digest}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, sqlite3.Error, tarfile.TarError, RuntimeError) as exc:
        print(f"Private data export failed: {exc}", file=sys.stderr)
        raise SystemExit(3)
