"""Bounded live-source smoke test using one public board and a disposable SQLite DB.

This deliberately exercises the real discovery fetch, Flask scan route, and
scan-accounting persistence without reading or writing a user's jobs.db.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

# Make repository-root modules importable when Python runs this file by path.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

# Set a disposable database before importing the Flask application.
with tempfile.TemporaryDirectory(prefix="hr-live-source-") as temp_dir:
    database = Path(temp_dir) / "live-smoke.sqlite3"
    os.environ["HR_JOB_HUNTER_DB_PATH"] = str(database)

    import app as app_module
    import discovery

    app_module.DB = database
    app_module.app.config.update(TESTING=True)
    app_module.init_db()

    # One known public Greenhouse board: a single bounded source request.
    board = {
        "company": "HexArmor",
        "platform": "greenhouse",
        "token": "hexarmor",
        "active": True,
    }

    with patch.object(
        app_module, "scan_boards",
        side_effect=lambda: discovery.scan_boards(boards=[board]),
    ):
        response = app_module.app.test_client().post("/discover/scan")

    if response.status_code != 302:
        raise SystemExit(f"Live scan route returned HTTP {response.status_code}")

    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        scan = connection.execute(
            "SELECT * FROM scan_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        board_row = connection.execute(
            "SELECT * FROM scan_board_results ORDER BY id DESC LIMIT 1"
        ).fetchone()
        saved_jobs = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    if scan is None or board_row is None:
        raise SystemExit("Live scan did not persist scan and board accounting.")
    if scan["boards_configured"] != 1 or scan["boards_attempted"] != 1:
        raise SystemExit("Live scan accounting did not record exactly one attempted board.")
    if scan["state"] == "failure" or board_row["status"] == "failure":
        raise SystemExit(
            f"Live source request failed: {board_row['error_code']} "
            f"{board_row['error_detail'] or ''}"
        )
    if scan["listings_received"] is None or board_row["listings_received"] is None:
        raise SystemExit("Successful live source response did not record listing totals.")
    if scan["eligible_after_normalization"] != board_row["eligible_after_normalization"]:
        raise SystemExit("Scan and per-board normalization totals do not reconcile.")
    if scan["inserted_new"] != board_row["inserted_new"]:
        raise SystemExit("Scan and per-board insert totals do not reconcile.")
    if saved_jobs != scan["inserted_new"]:
        raise SystemExit(
            "Disposable database job count does not reconcile with scan insert totals."
        )

    print("LIVE_SOURCE_SMOKE=PASS")
    print(f"SOURCE=Greenhouse/HexArmor")
    print(f"SCAN_STATE={scan['state']}")
    print(f"LISTINGS_RECEIVED={scan['listings_received']}")
    print(f"ELIGIBLE_AFTER_NORMALIZATION={scan['eligible_after_normalization']}")
    print(f"RELEVANCE_ACCEPTED={scan['relevance_accepted']}")
    print(f"INSERTED_NEW={scan['inserted_new']}")
    print(f"SAVED_JOBS_IN_DISPOSABLE_DB={saved_jobs}")
    print("PRODUCTION_DATABASE=UNTOUCHED")
