# Open-Source Reuse Playbook

> Portfolio-wide source selection, license/security review, and porting rules now live in [PORTFOLIO_REUSE_PROCESS.md](PORTFOLIO_REUSE_PROCESS.md). The current cross-project candidate audit and ranked backlog are in [PORTFOLIO_REUSE_AUDIT_2027-01-01.md](PORTFOLIO_REUSE_AUDIT_2027-01-01.md). This file retains the HR-specific ATS reuse decisions.

Date: 2026-12-09

## Purpose

Accelerate employer-board coverage and source reliability by reusing small, auditable patterns from existing projects. This is an integration guide, not permission to import an entire aggregator or change this application's data model.

The product contract in `PROJECT_OBJECTIVES.md` remains authoritative: direct employer sources, explicit unknown values, no invented compensation or eligibility evidence, no automatic applications, and unverified boards remain inactive.

## Candidate projects and reuse boundaries

| Project | License status for this review | Inspect / reuse | Do not do |
|---|---|---|---|
| [kalil0321/ats-scrapers](https://github.com/kalil0321/ats-scrapers) | MIT (verify current LICENSE file at import time) | Small ATS request/parsing patterns, company inventory leads, retry boundaries, normalized field mapping | Copy its whole scraper framework or assume its tenant inventory is current |
| [strelov1/freehire](https://github.com/strelov1/freehire) | MIT (verify current LICENSE file at import time) | Board registry structure, provider separation, crawl-stage boundaries, stable source identity | Port its Go application or database model wholesale |
| [SammyUrfen/JobAggregator](https://github.com/SammyUrfen/JobAggregator) | MIT (verify current LICENSE file at import time) | Per-source error isolation, URL normalization, duplicate candidate handling | Adopt destructive stale-job deletion or merge behavior without provenance review |
| [hawkesj12/job-radar](https://github.com/hawkesj12/job-radar) | Apache-2.0 reported; verify repository LICENSE before copying | Compensation normalization, explicit unknowns, direct apply URL handling, posting-date provenance | Treat a third-party salary or date as verified without source evidence |
| [nipunsomani/job-forager](https://github.com/nipunsomani/job-forager) | NOT CLEARED — license must be checked | Research only: discovery, platform coverage, company list leads | Copy or adapt code until a compatible license is confirmed |

License labels above are research leads, not a substitute for checking the exact upstream revision and license text at the time code is imported. Preserve copyright notices and comply with attribution/NOTICE requirements.

## Integration priorities

### P0 — Provider adapters

1. Map upstream ATS implementations to our existing adapter interface before copying anything.
2. Prefer a small provider-specific parser and focused fixtures over a new framework.
3. Preserve provider-native requisition IDs, direct employer posting URLs, source board identity, and raw fields needed for later audit.
4. Normalize dates and compensation only when source values and units are explicit.
5. Handle empty boards, malformed payloads, rate limits, retry-after, pagination, and non-200 responses deterministically.
6. Keep every newly discovered board inactive until its real public endpoint and pagination are independently checked.

Current live evidence already recorded by the project owner: Franklin Electric Pinpoint returned 84 postings; EMCOR/Shambaugh iCIMS returned 50 cards on page 0 and 50 additional unique IDs on page 1. These are USER-REPORTED live checks, not a substitute for repeatable adapter integration tests.

### P1 — Source identity and deduplication

Use this conservative order:

1. Exact provider + tenant/board + provider requisition ID.
2. Exact canonical direct-employer posting URL.
3. Cross-source match candidate using employer, normalized title, location, and corroborating description signals.

Fuzzy matches must not silently merge or delete records. Keep source observations and all direct application URLs. Reposts and changed requisition IDs require a separate lifecycle decision; do not equate similar titles with the same vacancy.

### P1 — Board inventory expansion

Use upstream company inventories as leads only. Each candidate must have:
- Employer's official career-page URL.
- ATS provider confirmed from the live site or public endpoint.
- Exact tenant/board identifier confirmed from page/API evidence.
- Evidence URL and checked date.
- Duplicate check against the existing employer/board catalog.
- Inactive state until an independent smoke test passes.

Prioritize Michigan, Grand Rapids, Metro Detroit, Lansing, Toledo, and Fort Wayne, then nearby Midwest employers with practical regional relevance. Manufacturing, healthcare, logistics, education, and public-sector employers are high-value sectors. Do not add generic national catalogs without regional evidence.

### P2 — Scan reliability

Reuse per-source failure isolation and bounded concurrency patterns only after inspecting current scan orchestration. Keep concurrency bounded, preserve deterministic output ordering, and avoid retry storms. A single board's rate limit or parser failure must not abort unrelated boards.

### P2 — Quality and health measurement

Maintain a labeled fixture corpus for relevant HR families and false positives. Keep role relevance separate from candidate fit, compensation eligibility, geography, and freshness. Source health reporting must describe only persisted observations; missing history is unknown, not proof of a broken feed.

## Required upstream audit before copying code

For every imported code fragment, record:
- Upstream repository URL and exact commit SHA.
- Exact file/function copied or adapted.
- License and required copyright/NOTICE attribution.
- Local modifications and rationale.
- Existing project interface it implements.
- Focused tests added and their command/output.
- Security review for URL handling, redirects, HTML parsing, and untrusted source content.

No dependency is added merely to reuse a small function. Prefer a direct, minimal adaptation with no new runtime dependency.

## Acceptance checklist for each reuse PR

- [ ] Upstream LICENSE checked at exact revision.
- [ ] No secrets, tokens, personal data, or unrelated upstream files imported.
- [ ] Existing schema and product rules preserved.
- [ ] Source IDs and direct application URLs retained.
- [ ] Empty, malformed, paginated, throttled, and failure cases covered where relevant.
- [ ] New boards remain inactive until independently verified.
- [ ] No production database writes or automatic applications.
- [ ] Provenance and attribution documented.
- [ ] Focused tests and full relevant regression suite reported honestly.

## Suggested work split

| Track | Deliverable | File ownership boundary |
|---|---|---|
| ATS adapter research | Provider-to-existing-interface mapping + minimal implementation proposal | Adapter modules and adapter tests |
| Employer inventory | Evidence-backed candidate manifest; separate inactive config additions | Employer/board catalog and research manifest |
| Relevance benchmark | De-identified fixtures, labels, reproducible metrics | Fixture and benchmark files |
| Dedup/provenance | Current behavior audit, synthetic corpus, conservative design | Dedup module/tests; schema changes require separate approval |
| Parallel scanning | Bounded concurrency and deterministic ordering tests | Scan orchestration only |
| Dashboard performance | Read-only query-count/profile baseline and minimal fixes | Dashboard queries/routes |
| Source health | Read-only board-level report using existing persisted observations | Reporting tool/tests |

Parallel work must use separate branches/worktrees and non-overlapping file ownership. A ticket or branch is QUEUED until an executor has actually started; do not report issue creation as an active agent.
