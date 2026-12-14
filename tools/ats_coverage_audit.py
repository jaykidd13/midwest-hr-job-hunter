"""Report configured ATS coverage without making network requests."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

SUPPORTED_PLATFORMS = {
    "greenhouse", "lever", "ashby", "smartrecruiters",
    "workable", "phenom", "workday",
}

# Platforms surfaced by the MIT Stapply/ATS Scrapers project for possible
# future reuse. Availability in that project is not proof an employer feed
# is public, compatible, or enabled in this application.
REUSE_CANDIDATES = {
    "adp", "isolved", "oracle", "icims", "bamboohr",
    "breezyhr", "jazzhr", "jobvite", "recruitee",
    "rippling", "successfactors", "taleo", "ukg",
}


def build_report(boards):
    active = [
        item for item in boards
        if isinstance(item, dict) and item.get("active", True)
    ]
    counts = Counter(
        str(item.get("platform") or "").strip().lower()
        for item in active
    )
    configured = sorted(platform for platform in counts if platform)
    return {
        "active_board_count": len(active),
        "supported_platforms": sorted(SUPPORTED_PLATFORMS),
        "configured_platforms": configured,
        "unsupported_configured": sorted(
            platform for platform in configured
            if platform not in SUPPORTED_PLATFORMS
        ),
        "configured_board_counts": dict(sorted(counts.items())),
        "reuse_candidates_not_yet_implemented": sorted(
            REUSE_CANDIDATES - SUPPORTED_PLATFORMS
        ),
    }


def load_report(path=None):
    source = Path(path) if path else Path(__file__).resolve().parents[1] / "job_boards.json"
    with source.open("r", encoding="utf-8") as handle:
        boards = json.load(handle)
    if not isinstance(boards, list):
        raise ValueError("Job board catalog must be a JSON list.")
    return build_report(boards)


if __name__ == "__main__":
    print(json.dumps(load_report(), indent=2, sort_keys=True))
