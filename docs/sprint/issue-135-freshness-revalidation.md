# Job freshness and stale revalidation (Issue #135)

## Objective
Do not show old or closed employer postings as fresh actionable leads; preserve useful history.

## Data semantics
Keep separate:
- employer publication date (source-provided)
- first-seen timestamp (when this system discovered the record)
- last-seen timestamp (most recent successful observation)
- last successful source scan
- last direct posting validation timestamp
- date confidence / provenance
- posting state: open, closed, unknown
- application state: saved, interested, applied, interview, offer, etc.

Do not overwrite original publication dates with first-seen or last-seen dates.

## Validation design
- Revalidate only candidates relevant to actionable/strong-match queues.
- Use bounded requests and existing source adapter; no arbitrary URL fetch.
- Use employer ATS canonical posting URLs and source identifiers where possible.
- HTTP 404/410 may support closed status only when the URL is known canonical and the source response is authoritative.
- HTTP 200 means only that a page responded; inspect job-specific state, not just board health.
- Timeout, 403, 429, parser error, and transient 5xx must produce unknown/needs retry, not closed.
- Use a conservative TTL and bounded retries; do not cause a full crawl every dashboard view.

## UI
Show labels that explain whether date is employer-posted, first seen, or last verified. Distinguish stale, closed, unknown date, and confirmed open. Keep the application history visible.

## Acceptance
- Tests cover old dates, absent dates, recent first/last-seen, canonical 404/410, open posting, board healthy/job expired, and transient errors.
- Confirmed closed jobs excluded from actionable queue.
- Uncertain validation does not incorrectly reject a job.
- Historical jobs and saved/applied states are preserved.
- No production DB mutation or automatic deletion.
