# First Look response window

The dashboard's First Look filter is a stricter subset of Fast Track.

A job qualifies only when all of the following are true:

- The employer feed supplies an exact, timezone-aware `posted_at` timestamp.
- The posting is no more than 12 hours old (the 12-hour boundary is inclusive).
- The job is active and already classified in the actionable queue.
- The qualification decision is `strong_match` or `qualified`.
- The posting URL is HTTPS and contains no embedded username or password.

Date-only publication dates, missing or malformed timestamps, discovery timestamps,
review-only roles, inactive jobs, and postings older than 12 hours do not qualify.
The existing 24-hour Fast Track filter remains available as the broader window.

This is a prioritization aid, not a claim that employers review applications in a
particular order or that applying within 12 hours guarantees consideration.
