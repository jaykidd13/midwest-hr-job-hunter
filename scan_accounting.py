"""Additive scan accounting schema and pure classification helpers."""

import json
import re
import sqlite3
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError

SCAN_STATES = ("success", "partial_failure", "failure")
BOARD_STATUSES = ("success", "empty", "partial_failure", "failure", "skipped")
MAX_ERROR_CODE = 64
MAX_ERROR_DETAIL = 200

_URL_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)([^/\s@]+)@")
_SECRET_QUERY = re.compile(
    r"(?i)([?&](?:access_token|api[_-]?key|apikey|token|secret|"
    r"client_secret|password|passwd|pwd|auth|authorization|key)=)[^&\s]+"
)
_AUTH_HEADER = re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer\s+)?[^\s,;]+")


def sanitize_error_detail(value, limit=MAX_ERROR_DETAIL):
    """Return a bounded error detail with obvious secrets/credentials removed."""
    text = str(value or "").strip()
    text = _URL_USERINFO.sub(r"\1[redacted]@", text)
    text = _SECRET_QUERY.sub(r"\1[redacted]", text)
    text = _AUTH_HEADER.sub(r"\1[redacted]", text)
    return text[:limit]


def bounded_error_code(value):
    if value is None:
        return None
    text = str(value).strip()[:MAX_ERROR_CODE]
    return text or None


def bounded_error_detail(value):
    if value is None:
        return None
    text = sanitize_error_detail(value)
    return text or None


def classify_error(exc):
    """Return a bounded, explicit error code and detail for a board failure."""
    detail = sanitize_error_detail(exc)

    if isinstance(exc, HTTPError):
        status = int(getattr(exc, "code", 0) or 0)
        code = "RATE_LIMITED" if status == 429 else "HTTP_" + str(status)
    elif isinstance(exc, TimeoutError):
        code = "TIMEOUT"
    elif isinstance(exc, URLError):
        reason = getattr(exc, "reason", None)
        code = (
            "TIMEOUT"
            if isinstance(reason, TimeoutError)
            or "timed out" in str(reason).lower()
            else "NETWORK_ERROR"
        )
    elif isinstance(exc, IncompleteRead):
        code = "INCOMPLETE_RESPONSE"
    elif isinstance(exc, json.JSONDecodeError):
        code = "INVALID_JSON"
    elif isinstance(exc, (ValueError, KeyError, TypeError)):
        code = "INVALID_RESPONSE"
    elif isinstance(exc, OSError):
        code = "NETWORK_ERROR"
    elif exc is None:
        code = "UNKNOWN"
    else:
        code = type(exc).__name__

    return code[:MAX_ERROR_CODE], detail


def determine_scan_state(boards_configured, boards_attempted, boards_failed,
                         boards_skipped=0):
    """Classify a scan without reporting partial work as a full success."""
    configured = max(0, int(boards_configured or 0))
    attempted = max(0, int(boards_attempted or 0))
    failed = max(0, int(boards_failed or 0))
    skipped = max(0, int(boards_skipped or 0))

    if configured == 0:
        return (
            "success"
            if attempted == 0 and failed == 0 and skipped == 0
            else "failure"
        )
    if attempted == 0:
        # Skipped boards were not attempted and are not failed attempts.
        return "partial_failure" if skipped > 0 else "failure"
    if attempted > configured or failed > attempted:
        return "failure"
    if failed >= attempted:
        return "failure"
    if failed > 0 or skipped > 0 or attempted < configured:
        return "partial_failure"
    return "success"


def init_scan_accounting_schema(connection):
    """Create additive scan summary tables without altering legacy tables."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_id TEXT NOT NULL UNIQUE,
            started_at TEXT,
            finished_at TEXT,
            duration_ms INTEGER,
            state TEXT NOT NULL,
            boards_configured INTEGER NOT NULL DEFAULT 0,
            boards_attempted INTEGER NOT NULL DEFAULT 0,
            boards_succeeded INTEGER NOT NULL DEFAULT 0,
            boards_empty INTEGER NOT NULL DEFAULT 0,
            boards_failed INTEGER NOT NULL DEFAULT 0,
            boards_skipped INTEGER NOT NULL DEFAULT 0,
            listings_received INTEGER,
            eligible_after_normalization INTEGER,
            relevance_accepted INTEGER NOT NULL DEFAULT 0,
            rejected_relevance INTEGER NOT NULL DEFAULT 0,
            rejected_validation INTEGER NOT NULL DEFAULT 0,
            missing_required_fields INTEGER NOT NULL DEFAULT 0,
            inserted_new INTEGER NOT NULL DEFAULT 0,
            updated_existing INTEGER NOT NULL DEFAULT 0,
            unchanged_duplicate INTEGER NOT NULL DEFAULT 0,
            lifecycle_deactivated INTEGER NOT NULL DEFAULT 0,
            lifecycle_boards_checked INTEGER NOT NULL DEFAULT 0,
            error_code TEXT,
            error_detail TEXT
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS scan_board_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            token TEXT NOT NULL,
            company TEXT,
            status TEXT NOT NULL,
            attempted INTEGER NOT NULL DEFAULT 1,
            started_at TEXT,
            finished_at TEXT,
            duration_ms INTEGER,
            listings_received INTEGER,
            eligible_after_normalization INTEGER,
            relevance_accepted INTEGER NOT NULL DEFAULT 0,
            rejected_relevance INTEGER NOT NULL DEFAULT 0,
            rejected_validation INTEGER NOT NULL DEFAULT 0,
            missing_required_fields INTEGER NOT NULL DEFAULT 0,
            inserted_new INTEGER NOT NULL DEFAULT 0,
            updated_existing INTEGER NOT NULL DEFAULT 0,
            unchanged_duplicate INTEGER NOT NULL DEFAULT 0,
            lifecycle_deactivated INTEGER,
            error_code TEXT,
            error_detail TEXT,
            last_success_at TEXT,
            last_attempt_at TEXT
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_scan_board_results_scan
        ON scan_board_results(scan_id, id)
    """)
    try:
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_scan_board_results_identity
            ON scan_board_results(scan_id, platform, token)
        """)
    except sqlite3.IntegrityError:
        # Preserve pre-existing duplicate history rows without blocking startup.
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_scan_board_results_identity_legacy
            ON scan_board_results(scan_id, platform, token)
        """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_scan_runs_started
        ON scan_runs(id DESC)
    """)


SCAN_RUN_COLUMNS = (
    "scan_id", "started_at", "finished_at", "duration_ms", "state",
    "boards_configured", "boards_attempted", "boards_succeeded",
    "boards_empty", "boards_failed", "boards_skipped", "listings_received",
    "eligible_after_normalization", "relevance_accepted",
    "rejected_relevance", "rejected_validation", "missing_required_fields",
    "inserted_new", "updated_existing", "unchanged_duplicate",
    "lifecycle_deactivated", "lifecycle_boards_checked", "error_code",
    "error_detail",
)

SCAN_BOARD_COLUMNS = (
    "scan_id", "platform", "token", "company", "status", "attempted",
    "started_at", "finished_at", "duration_ms", "listings_received",
    "eligible_after_normalization", "relevance_accepted",
    "rejected_relevance", "rejected_validation", "missing_required_fields",
    "inserted_new", "updated_existing", "unchanged_duplicate",
    "lifecycle_deactivated", "error_code", "error_detail",
    "last_success_at", "last_attempt_at",
)


def save_scan_accounting(connection, scan_summary, board_rows):
    """Persist one scan summary and its per-board result rows."""
    summary = dict(scan_summary)
    summary["error_code"] = bounded_error_code(summary.get("error_code"))
    summary["error_detail"] = bounded_error_detail(summary.get("error_detail"))
    connection.execute(
        "INSERT INTO scan_runs ("
        + ", ".join(SCAN_RUN_COLUMNS)
        + ") VALUES ("
        + ", ".join("?" for _ in SCAN_RUN_COLUMNS)
        + ")",
        tuple(summary.get(column) for column in SCAN_RUN_COLUMNS),
    )
    for board in board_rows:
        row = dict(board)
        row["platform"] = str(row.get("platform") or "").strip().lower()
        row["token"] = str(row.get("token") or "").strip()
        row["error_code"] = bounded_error_code(row.get("error_code"))
        row["error_detail"] = bounded_error_detail(row.get("error_detail"))
        connection.execute(
            "INSERT INTO scan_board_results ("
            + ", ".join(SCAN_BOARD_COLUMNS)
            + ") VALUES ("
            + ", ".join("?" for _ in SCAN_BOARD_COLUMNS)
            + ")",
            tuple(row.get(column) for column in SCAN_BOARD_COLUMNS),
        )
