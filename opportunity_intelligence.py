from __future__ import annotations

import re
from datetime import datetime, timedelta


def _posting_now(now=None):
    if now is None:
        return datetime.now().astimezone()
    if now.tzinfo is None:
        return now.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return now


def _parse_posting_datetime(value, now=None):
    if not value:
        return None
    current = _posting_now(now)
    text = str(value).strip()
    folded = text.casefold()
    if folded in {"just now", "just posted", "today"}:
        return current
    if folded == "yesterday":
        return current - timedelta(days=1)
    relative = re.search(r"(\d+)\+?\s*(minute|min|hour|hr|day|week|month)s?\s+ago", folded)
    if relative:
        amount, unit = int(relative.group(1)), relative.group(2)
        multipliers = {"minute": 1, "min": 1, "hour": 60, "hr": 60, "day": 1440, "week": 10080, "month": 43200}
        return current - timedelta(minutes=amount * multipliers[unit])
    parsed = None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=current.tzinfo)
    if parsed > current + timedelta(days=1):
        return None
    return parsed


def posting_age_days(value, now=None):
    current = _posting_now(now)
    posted = _parse_posting_datetime(value, current)
    if posted is None:
        return None
    age = (current - posted).total_seconds() / 86400
    return None if age < -1 else max(0.0, age)


def freshness_assessment(posted_date, refreshed_date=None, now=None):
    posted_age = posting_age_days(posted_date, now)
    refreshed_age = posting_age_days(refreshed_date, now)
    if refreshed_age is not None and (posted_age is None or refreshed_age + 0.01 < posted_age):
        age, basis, prefix = refreshed_age, "refreshed", "Updated"
    elif posted_age is not None:
        age, basis, prefix = posted_age, "posted", "Posted"
    else:
        return {"score": 30, "age_days": None, "basis": "unknown", "confidence": "unknown", "label": "Posting date not verified"}
    score = 100 if age <= 7 else 85 if age <= 14 else 65 if age <= 30 else 45 if age <= 45 else 25 if age <= 60 else 10 if age <= 90 else 0
    days = int(age)
    label = "today" if days == 0 else "1 day ago" if days == 1 else f"{days} days ago"
    return {"score": score, "age_days": age, "basis": basis, "confidence": "source_reported", "label": f"{prefix} {label}"}


def merge_posting_dates(existing_posted, incoming_posted, existing_refreshed=None, incoming_refreshed=None, now=None):
    posted = str(existing_posted or "").strip()
    refreshed = str(existing_refreshed or "").strip()
    repost_detected = False
    if incoming_posted:
        incoming = str(incoming_posted).strip()
        old_age, new_age = posting_age_days(posted, now), posting_age_days(incoming, now)
        if not posted or (new_age is not None and old_age is None):
            posted = incoming
        elif new_age is not None and old_age is not None:
            if new_age > old_age + 1:
                posted = incoming
            elif new_age + 1 < old_age:
                repost_detected = True
    if incoming_refreshed:
        incoming = str(incoming_refreshed).strip()
        old_age, new_age = posting_age_days(refreshed, now), posting_age_days(incoming, now)
        if not refreshed or (new_age is not None and (old_age is None or new_age < old_age)):
            refreshed = incoming
    return {"posted_date": posted, "refreshed_date": refreshed, "repost_detected": repost_detected}


def score_resume_match(comparison):
    if not isinstance(comparison, dict):
        return {"score": None, "requirements": [], "counts": {}, "reason": "Resume comparison is unavailable.", "confidence": "none"}
    requirements = comparison.get("requirements")
    if not isinstance(requirements, list) or not requirements:
        return {"score": None, "requirements": [], "counts": {}, "reason": comparison.get("reason", "No recognizable job requirements were available."), "confidence": "none"}
    preferred = ("preferred", "preferably", "desired", "ideally", "a plus", "nice to have", "bonus")
    required_re = re.compile(r"\b(required|must(?:\s+have|\s+be)?|minimum|at least|essential)\b", re.I)
    weights = {"required": 2.0, "standard": 1.0, "preferred": 0.5}
    values = {"supported": 1.0, "partially_supported": 0.5, "not_evidenced": 0.0}
    enriched, weighted, total_weight = [], 0.0, 0.0
    counts = {"supported": 0, "partially_supported": 0, "not_evidenced": 0, "required": 0, "preferred": 0}
    for raw in requirements:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        evidence = " ".join(str(value) for value in item.get("job_evidence", [])).casefold()
        level = "required" if required_re.search(evidence) else "preferred" if any(term in evidence for term in preferred) else "standard"
        status = str(item.get("status") or "not_evidenced").casefold()
        if status not in values:
            status = "not_evidenced"
        item.update(level=level, status=status)
        enriched.append(item)
        weighted += values[status] * weights[level]
        total_weight += weights[level]
        counts[status] += 1
        if level in ("required", "preferred"):
            counts[level] += 1
    if not total_weight:
        return {"score": None, "requirements": enriched, "counts": counts, "reason": "No classifiable requirements were available.", "confidence": "none"}
    n = len(enriched)
    return {"score": round(100 * weighted / total_weight), "requirements": enriched, "counts": counts, "reason": "", "confidence": "higher" if n >= 5 else "moderate" if n >= 3 else "limited"}


def employer_response_history(application_rows, now=None):
    outcomes = {}
    for row in application_rows:
        company = str(row.get("company") or "").strip()
        if not company:
            continue
        key = company.casefold()
        status = str(row.get("application_status") or "").strip().casefold()
        if status in {"interviewing", "offer", "rejected"}:
            outcomes.setdefault(key, []).append(True)
        elif status == "applied":
            age = posting_age_days(row.get("application_date"), now)
            if age is not None and age >= 30:
                outcomes.setdefault(key, []).append(False)
    result = {}
    for company, events in outcomes.items():
        n, responded = len(events), sum(events)
        rate = round(100 * responded / n) if n >= 2 else None
        if rate is None:
            label = f"Insufficient history ({n} mature application)"
        elif rate >= 70:
            label = f"Strong response history ({responded}/{n})"
        elif rate >= 40:
            label = f"Mixed response history ({responded}/{n})"
        else:
            label = f"Limited response history ({responded}/{n})"
        result[company] = {"rate": rate, "sample_size": n, "responded": responded, "label": label}
    return result


def calculate_opportunity_score(compatibility_score, qualification_score, freshness_score, response_history_score):
    components = ((compatibility_score, 0.50), (qualification_score, 0.25), (freshness_score, 0.15), (response_history_score, 0.10))
    weighted = []
    for value, weight in components:
        if value is None:
            continue
        try:
            numeric = max(0.0, min(100.0, float(value)))
        except (TypeError, ValueError):
            continue
        weighted.append((numeric, weight))
    if not weighted:
        return None
    total_weight = sum(weight for _, weight in weighted)
    return round(sum(value * weight for value, weight in weighted) / total_weight)
