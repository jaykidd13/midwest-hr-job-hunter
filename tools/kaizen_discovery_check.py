#!/usr/bin/env python3
"""Regression checks for automatic career-page rediscovery."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from career_discovery import career_discovery_due


def run():
    now = datetime.now()
    cases = [
        ("Never searched", None, True),
        ("Recently searched", (now - timedelta(days=1)).isoformat(), False),
        ("Six days old", (now - timedelta(days=6)).isoformat(), False),
        ("Seven days old", (now - timedelta(days=7)).isoformat(), True),
        ("Ten days old", (now - timedelta(days=10)).isoformat(), True),
        ("Future timestamp", (now + timedelta(days=1)).isoformat(), False),
        ("Invalid timestamp", "not-a-date", True),
        ("Empty timestamp", "", True),
        (
            "Timezone-aware old timestamp",
            (datetime.now(timezone.utc) - timedelta(days=8)).isoformat(),
            True,
        ),
        (
            "Timezone-aware recent timestamp",
            (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
            False,
        ),
    ]

    failures = []
    for label, timestamp, expected in cases:
        try:
            actual = career_discovery_due(timestamp)
            passed = actual is expected
        except Exception as exc:
            passed = False
            actual = f"{type(exc).__name__}: {exc}"

        print(f'{"PASS" if passed else "FAIL"}: {label}')
        if not passed:
            failures.append((label, expected, actual))

    print(f"\nRESULT: {len(cases) - len(failures)} passed, {len(failures)} failed")
    if failures:
        for label, expected, actual in failures:
            print(f"  {label}: expected {expected}, got {actual}")
        return 1

    print("CAREER DISCOVERY RETRY CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
