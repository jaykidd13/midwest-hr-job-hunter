# Scan reconciliation and source health (Issue #132)

## Existing behavior
- discovery.py reads public employer ATS endpoints; board scan cap is 40.
- HTTP requests are bounded by a 5 MiB response cap, 15-second timeout, and bounded retries.
- The schema has employer_scan_runs. The current preview scan launcher reads company, status, listings_found, and error for rows created after a baseline.
- Source listing totals are distinct from saved job-row delta.

## Required board metrics
- attempted, started_at, finished_at, duration_ms
- status: success, empty, partial_failure, failure, skipped
- listings_received, eligible_after_normalization
- inserted_new, updated_existing, unchanged_duplicate
- rejected_relevance, rejected_validation, missing_required_fields
- bounded error_code/error_detail, last_success_at, last_attempt_at

## Required scan metrics
- scan_id, started_at, finished_at, duration_ms
- boards_configured, boards_attempted, boards_succeeded, boards_empty, boards_failed, boards_skipped
- listing totals and persisted job deltas reported separately
- top-level state: success, partial_failure, failure

## Compatibility and safety
- Inspect existing schema and writers before migration.
- Prefer a new summary table or additive nullable columns with defaults.
- Preserve employer_scan_runs readers and existing DB compatibility.
- Test migrations only on disposable DB copies.
- HTTP 200 does not prove that a job posting remains open.
- No production DB mutations, applications, or destructive historical-job deletion.

## Acceptance
1. Fixtures cover all-success, empty, one-board failure, total outage, validation/relevance rejection, duplicate-only, and update-only scans.
2. Dashboard shows latest scan summary and per-board health.
3. Partial failures are visible and never reported as unqualified success.
4. Source listing totals are not described as newly saved jobs.
5. Existing suite and migration compatibility tests pass.
6. Include screenshot/evidence in PR.
