"""Read-only source-health summary from already-persisted scan observations.

First bounded slice of issue #98. No database writes, network calls,
scheduling, or qualification decisions. It only summarizes the observations it
is given, labels inference separately from verified observation, and never
invents missing history.

Input contract (schema-neutral, with aliases for current ``employer_scan_runs``
rows): board or platform+token/company, status
(ok/success/empty/rate_limited/error/blocked), returned_count or listings_found,
checked_at or last_success, error, and optional duration_seconds. A real
``success`` row with zero listings is normalized to ``empty``. Rate limiting is
recognized only from the explicit code ``RATE_LIMITED`` — never from arbitrary
error prose. Chronology-sensitive results require unique, parseable timestamps
on every row for that board; otherwise they are reported as unavailable.
"""
from __future__ import annotations

import collections
import hashlib
import json
from datetime import datetime, timezone

STATUS_ALIASES = {
    "ok": "ok", "success": "ok", "empty": "empty",
    "rate_limited": "rate_limited", "error": "error", "blocked": "error",
}
RATE_LIMIT_CODE = "RATE_LIMITED"


def _timestamp(item):
    for key in ("checked_at", "last_success", "timestamp"):
        value = item.get(key)
        if not isinstance(value, str):
            continue
        try:
            parsed = (datetime.strptime(value, "%Y-%m-%d") if len(value) == 10
                      else datetime.fromisoformat(value.replace("Z", "+00:00")))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    return None


def _first_valid(item, keys, validator):
    for key in keys:
        value = validator(item.get(key))
        if value is not None:
            return value
    return None


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _board_name(item):
    board = _text(item.get("board"))
    if board:
        return board
    platform = _text(item.get("platform"))
    token = _text(item.get("token"))
    company = _text(item.get("company"))
    if platform and token:
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]
        return f"{platform}|{digest}"
    if platform and company:
        return f"{platform}|{company}"
    return platform or company


def _trailing_empty_streak(statuses):
    streak = 0
    for status in reversed(statuses):
        if status != "empty":
            break
        streak += 1
    return streak


def summarize_source_health(observations):
    """Summarize scan observations without changing them or inventing history."""
    if observations is None:
        observations = []
    if not isinstance(observations, (list, tuple)):
        raise TypeError("observations must be a list or tuple")
    grouped = collections.defaultdict(list)
    malformed = 0
    for item in observations:
        if not isinstance(item, dict):
            malformed += 1
            continue
        board = _board_name(item)
        raw_status = item.get("status")
        status = STATUS_ALIASES.get(raw_status) if isinstance(raw_status, str) else None
        if not board or status is None:
            malformed += 1
            continue
        count = _first_valid(item, ("returned_count", "listings_found"), _count)
        error_code = _first_valid(item, ("error_class", "error"), _text)
        duration = _first_valid(item, ("duration_seconds",), lambda value:
                                value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None)
        if status == "ok" and count == 0:
            status = "empty"
        elif status == "error" and error_code == RATE_LIMIT_CODE:
            status = "rate_limited"
        try:
            canonical = json.dumps(item, sort_keys=True, default=str)
        except (TypeError, ValueError):
            canonical = repr(item)
        grouped[board].append({
            "status": status, "count": count, "timestamp": _timestamp(item),
            "duration": duration, "error_code": error_code,
            "canonical": canonical,
        })

    summaries = []
    totals = {"boards": 0, "observations": 0, "ok": 0, "successful": 0,
              "empty": 0, "rate_limited": 0, "error": 0, "malformed": malformed}
    for board in sorted(grouped):
        rows = grouped[board]
        timestamps = [row["timestamp"] for row in rows]
        chronological = all(timestamps) and len(set(timestamps)) == len(timestamps)
        if chronological:
            rows = sorted(rows, key=lambda row: (row["timestamp"], row["canonical"]))
        ok_rows = [row for row in rows if row["status"] == "ok"]
        error_rows = [row for row in rows if row["status"] == "error"]
        counts = [row["count"] for row in ok_rows if row["count"] is not None]
        classes = collections.Counter(row["error_code"] for row in error_rows if row["error_code"])
        sample_class = sorted(classes.items(), key=lambda pair: (-pair[1], pair[0]))[0][0] if classes else None
        latest = ok_rows[-1] if chronological and ok_rows else None
        streak = _trailing_empty_streak([row["status"] for row in rows]) if chronological else None

        verified = {
            "observations": len(rows),
            "successful": len(ok_rows),
            "empty": sum(row["status"] == "empty" for row in rows),
            "rate_limited": sum(row["status"] == "rate_limited" for row in rows),
            "errors": len(error_rows),
            "last_success": latest["timestamp"] if latest else None,
            "latest_returned_count": latest["count"] if latest else None,
            "min_returned_count": min(counts) if counts else None,
            "max_returned_count": max(counts) if counts else None,
            "duration_seconds": latest["duration"] if latest else None,
            "sample_error_class": sample_class,
            "empty_streak": streak,
            "order_source": "timestamp" if chronological else "unavailable",
        }
        inferences = []
        if streak is not None and streak >= 2:
            inferences.append(
                f"{streak} consecutive empty results; possible feed issue (inferred, not proof)")
        if verified["rate_limited"]:
            inferences.append(
                f"{verified['rate_limited']} rate-limited observation(s); check access conditions (inferred)")
        if len(error_rows) >= 2:
            if sample_class and classes[sample_class] >= 2:
                inferences.append(
                    f"repeated '{sample_class}' error class; possible broken source (inferred)")
            else:
                inferences.append(
                    "repeated error observations with no single repeated class; possible source failure (inferred)")
        summaries.append({"board": board, "verified": verified, "inferences": inferences})
        totals["boards"] += 1
        totals["observations"] += len(rows)
        for key in ("ok", "empty", "rate_limited", "error"):
            totals[key] += sum(row["status"] == key for row in rows)
        totals["successful"] = totals["ok"]
    return {"boards": summaries, "totals": totals}
