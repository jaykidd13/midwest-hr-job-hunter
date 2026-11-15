#!/usr/bin/env python3
"""Start the Job Hunter in Codespaces only after private data is restored."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("APP_DATA_DIR", "/workspaces/.midwest-hr-job-hunter-data"))
DB_PATH = DATA_DIR / "jobs.db"
LOG_PATH = Path(tempfile.gettempdir()) / "midwest-hr-job-hunter.log"
HOST = os.environ.get("HOST", "0.0.0.0")  # nosec B104: Codespaces port forwarding requires interface binding
PORT = int(os.environ.get("PORT", "5055"))


def main() -> int:
    if not DB_PATH.is_file() or DB_PATH.stat().st_size == 0:
        print(
            f"Private database not found at {DB_PATH}. "
            "The app was not started to avoid creating an empty replacement.",
            file=sys.stderr,
        )
        return 2

    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            print(f"Job Hunter is already listening on port {PORT}.")
            return 0
    except OSError:
        pass

    env = os.environ.copy()
    env["APP_DATA_DIR"] = str(DATA_DIR)
    env["HOST"] = HOST
    env["PORT"] = str(PORT)
    with LOG_PATH.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    time.sleep(2)
    if process.poll() is not None:
        print(
            f"Job Hunter exited during startup (code {process.returncode}). "
            f"See {LOG_PATH}.",
            file=sys.stderr,
        )
        return 1
    print(f"Job Hunter started on port {PORT}; log: {LOG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
