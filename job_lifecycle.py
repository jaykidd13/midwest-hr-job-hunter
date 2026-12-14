"""Conservative reconciliation after a complete successful employer-board scan."""
TRACKED_STATUSES = frozenset({"Applied", "Interviewing", "Offer", "Rejected", "Withdrawn"})


def reconcile_successful_board_scan(connection, platform, token, seen_canonical_urls, checked_at):
    """Only call after a complete successful scan; caller owns transaction."""
    platform = str(platform or "").strip().lower()
    token = str(token or "").strip()
    checked_at = str(checked_at or "").strip()
    if not platform or not token or not checked_at:
        raise ValueError("platform, token, and checked_at are required")
    seen = {str(url).strip() for url in (seen_canonical_urls or ()) if str(url or "").strip()}
    rows = connection.execute(
        """SELECT id, canonical_url, application_status, missing_scan_count, is_active
           FROM jobs WHERE lower(discovery_platform)=? AND discovery_token=?""",
        (platform, token),
    ).fetchall()
    present = missing = inactivated = tracked_preserved = 0
    for row in rows:
        url = str(row["canonical_url"] or "").strip()
        status = str(row["application_status"] or "Interested")
        if url and url in seen:
            connection.execute(
                """UPDATE jobs SET last_seen_at=?, missing_scan_count=0, is_active=1
                   WHERE id=?""", (checked_at, row["id"])
            )
            present += 1
        elif status in TRACKED_STATUSES:
            tracked_preserved += 1
        else:
            count = max(0, int(row["missing_scan_count"] or 0)) + 1
            inactive = bool(row["is_active"]) and count >= 2
            connection.execute(
                "UPDATE jobs SET missing_scan_count=?, is_active=? WHERE id=?",
                (count, 0 if inactive else row["is_active"], row["id"]),
            )
            missing += 1
            inactivated += int(inactive)
    return {"board_jobs": len(rows), "present": present,
            "missing_this_scan": missing, "newly_inactive": inactivated,
            "tracked_preserved": tracked_preserved}
