"""Actionable-shortlist classification for the Midwest HR Job Hunter dashboard.

Every job record maps to exactly one primary queue, so queue counts always
reconcile with the records they describe. Nothing here writes to the database.
"""

import json
from datetime import timedelta

ACTIONABLE_MAX_AGE_DAYS = 45

# Primary queues partition the tracker: each record belongs to exactly one.
PARTITION_QUEUES = (
    (
        "actionable", "Actionable",
        "Fresh, qualified, active jobs with compensation that meets the "
        "$70,000 floor and an acceptable location. Employer-board presence "
        "is shown on each card but does not prove the employer is still "
        "accepting applications.",
    ),
    (
        "salary", "Verify salary",
        "Compensation is undisclosed, uninterpretable, or its range starts "
        "below $70,000. Confirm base pay before applying.",
    ),
    (
        "review", "Qualification review",
        "Needs individual review: a qualification gap, an unconfirmed "
        "remote-work eligibility, or an unrecognized evaluation result.",
    ),
    (
        "unverified", "Date unverified",
        "The posting date is missing or unreadable, so the listing age "
        "cannot be verified.",
    ),
    (
        "stale", "Stale",
        "Posted more than 45 days ago.",
    ),
    (
        "rejected", "Rejected / excluded",
        "Failed a qualification, compensation, or location requirement.",
    ),
    (
        "inactive", "Inactive",
        "No longer found on the employer board after two successful scans.",
    ),
    (
        "tracked", "In application pipeline",
        "Applied, interviewing, offer, rejected, or withdrawn. Application "
        "history is always kept visible here.",
    ),
)
PARTITION_KEYS = tuple(item[0] for item in PARTITION_QUEUES)

# Views that overlay the partition rather than splitting it.
OVERLAY_QUEUES = (
    ("saved", "Saved", "Every saved job, whatever queue it belongs to."),
    ("all", "All records", "Every record, including historical ones."),
)
ALL_QUEUE_KEYS = PARTITION_KEYS + tuple(item[0] for item in OVERLAY_QUEUES)

TRACKED_APPLICATION_STATUSES = frozenset(
    {"Applied", "Interviewing", "Offer", "Rejected", "Withdrawn"}
)


def queue_definitions():
    return [
        {"key": key, "label": label, "description": description}
        for key, label, description in PARTITION_QUEUES + OVERLAY_QUEUES
    ]


def queue_labels():
    return {item["key"]: item["label"] for item in queue_definitions()}


def reconcile_queue_with_stage(queue, application_filter):
    """Keep an explicit application-stage filter compatible with the queue."""
    if not queue or not application_filter:
        return queue
    if application_filter in TRACKED_APPLICATION_STATUSES:
        return queue if queue in ("tracked", "all", "saved") else "tracked"
    return "all" if queue == "tracked" else queue


def calendar_age_days(posted_datetime, now):
    """Whole calendar days between the posting date and today."""
    posted_day = posted_datetime.astimezone(now.tzinfo).date()
    return max(0, (now.date() - posted_day).days)


def _gaps(job):
    parsed = job.get("gaps_parsed")
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item).strip()]
    try:
        raw = json.loads(job.get("gaps") or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item).strip()]


def board_presence_label(job):
    """Describe employer-board presence without claiming the job is open."""
    platform = str(job.get("discovery_platform") or "").strip()
    seen = str(job.get("last_seen_at") or "").strip()
    if platform and seen:
        return (
            f"Listed on the {platform.capitalize()} employer board as of "
            f"{seen[:10]}. Board presence does not confirm the employer is "
            "still accepting applications."
        )
    if platform:
        return (
            f"Linked to the {platform.capitalize()} employer board, but no "
            "successful scan time is recorded. Listing status is unverified."
        )
    return (
        "Not linked to an employer board scan; listing status is unverified."
    )


def classify_job(job, now, age_days_fn, location_label_fn):
    """Return {'queue', 'reason', 'age_days'} for one job record.

    age_days_fn(posted_date, now) -> whole days or None when unverifiable.
    location_label_fn(job) -> location-priority label string.
    Precedence is deliberate: application history first, then listing state,
    then evaluation, then freshness, then location, compensation and fit.
    Anything unrecognized fails closed into review, never into actionable.
    """
    status = job.get("application_status") or "Interested"
    if status in TRACKED_APPLICATION_STATUSES:
        return {
            "queue": "tracked",
            "reason": f"Application stage: {status}.",
            "age_days": None,
        }

    if job.get("is_active") == 0:
        return {
            "queue": "inactive",
            "reason": "No longer found on the employer board after two "
                      "successful scans.",
            "age_days": None,
        }

    decision = job.get("decision")
    salary_status = job.get("salary_status")
    gaps = _gaps(job)

    if salary_status == "reject":
        return {
            "queue": "rejected",
            "reason": "Compensation does not meet the salary requirements.",
            "age_days": None,
        }
    if decision == "reject":
        reason = "Does not meet qualification rules."
        if gaps:
            reason += " " + gaps[0]
        return {"queue": "rejected", "reason": reason, "age_days": None}

    age = age_days_fn(job.get("posted_date"), now)
    if age is None:
        return {
            "queue": "unverified",
            "reason": "Posting date is missing or unreadable, so the listing "
                      "age is unverified.",
            "age_days": None,
        }
    if age > ACTIONABLE_MAX_AGE_DAYS:
        return {
            "queue": "stale",
            "reason": f"Posted {age} days ago, over the "
                      f"{ACTIONABLE_MAX_AGE_DAYS}-day limit.",
            "age_days": age,
        }

    # Discovery-linked records must have been observed in a successful
    # employer-board scan recently. A scan error never refreshes this value;
    # add_job() updates last_seen_at only for listings returned by a feed.
    # This is evidence of current board presence, not proof that applications
    # are still being accepted (see board_presence_label()).
    if str(job.get("discovery_platform") or "").strip():
        verification_age = age_days_fn(job.get("last_seen_at"), now)
        if (
            verification_age is None
            or verification_age > ACTIONABLE_MAX_AGE_DAYS
        ):
            return {
                "queue": "unverified",
                "reason": (
                    "No successful employer-board observation within the "
                    f"last {ACTIONABLE_MAX_AGE_DAYS} days; verify the listing "
                    "before applying."
                ),
                "age_days": age,
            }

    location_label = str(location_label_fn(job) or "")
    if location_label.startswith("Exclude:"):
        return {"queue": "rejected", "reason": location_label, "age_days": age}

    if salary_status == "verify":
        return {
            "queue": "salary",
            "reason": "Compensation is undisclosed or could not be "
                      "interpreted; verify before applying.",
            "age_days": age,
        }
    if salary_status == "overlap":
        return {
            "queue": "salary",
            "reason": "Salary range overlaps $70,000 but starts below it; "
                      "confirm base salary.",
            "age_days": age,
        }
    if salary_status != "pass":
        return {
            "queue": "review",
            "reason": "Compensation status is unrecognized; verify before "
                      "applying.",
            "age_days": age,
        }

    if location_label.startswith("Hold:"):
        return {"queue": "review", "reason": location_label, "age_days": age}

    if decision in ("strong_match", "qualified"):
        return {
            "queue": "actionable",
            "reason": "Meets current qualification, compensation, freshness "
                      "and location checks.",
            "age_days": age,
        }
    if decision == "review":
        reason = "Qualification needs individual review."
        if gaps:
            reason += " " + gaps[0]
        return {"queue": "review", "reason": reason, "age_days": age}

    return {
        "queue": "review",
        "reason": "Evaluation result is unrecognized; review manually.",
        "age_days": age,
    }
