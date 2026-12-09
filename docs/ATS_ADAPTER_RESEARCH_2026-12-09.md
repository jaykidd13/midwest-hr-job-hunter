# ATS Adapter Endpoint Audit — 2026-12-09

## Decision

Do not add or activate an ATS adapter in this change. The regional research supports two worthwhile candidates, but neither tenant-specific endpoint has yet passed a direct live response check from the project environment. This audit records what is established and prevents platform identification from being mistaken for feed verification.

## Current scanner coverage

The current `discovery.py` dispatch supports Greenhouse, Lever, Ashby, SmartRecruiters, Phenom, and Workday. The active `job_boards.json` contains 21 configured boards, all using those six platforms. New platforms must be added behind fixture tests and remain inactive until a live tenant check succeeds.

## Candidate assessment

| Priority | Employer / platform | Evidence | Adapter path | Current disposition |
|---|---|---|---|---|
| 1 | Franklin Electric / Pinpoint | Official careers portal is hosted at `franklin-electric.pinpointhq.com`; the employer privacy notice explicitly says it uses Pinpoint. | Public unauthenticated `GET https://{tenant}.pinpointhq.com/postings.json` is documented by the MIT-licensed `ats-scrapers` reference project. | Strongest first implementation candidate. Tenant endpoint response, pagination/complete-board behavior, requisition identity, and apply URL still require direct verification. Do not infer a tenant slug or activate a board from the portal path alone. |
| 2 | Shambaugh & Son / iCIMS | Official iCIMS posting pages resolve under `careers-emcorgroup.icims.com`; indexed employer postings show job IDs, locations, position type, and posted date. The employer has Michigan locations including Southfield, Kalamazoo, and Saginaw. | The MIT-licensed reference scraper documents public HTML listing pages at `/jobs/search?ss=1&pr={page}&in_iframe=1`, with per-job schema.org JSON-LD enrichment. This is HTML parsing, not a public JSON API. | Good second candidate. The exact listing response, pagination stop condition, and application URL need direct live verification. Preserve the canonical employer posting URL. |
| 3 | DENSO / Oracle HCM | Existing project audit identifies the Candidate Experience portal and Oracle Recruiting CE. | Existing project audit found Oracle's documented `recruitingCEJobRequisitions` resource labeled for Oracle internal use and no stable unauthenticated feed verified for this tenant. | Defer. Do not call internal-use endpoints or infer a public feed. |
| 4 | First Solar / Oracle HCM | Regional employer inventory identifies Oracle Cloud Recruiting. | No tenant-specific public endpoint verified. | Defer with DENSO until public access is established. |
| 5 | CareerPlug / Do It Best; OneRecruiter / Trelleborg; HiringThing / Detroit Thermal Systems | Existing regional inventory identifies the platforms and official portals. The previous endpoint audit found no supported unauthenticated feed for Detroit Thermal Systems' HiringThing tenant. | Reference projects contain platform-specific implementations, but a generic implementation does not establish a public endpoint for a specific employer tenant. | Research only; do not configure feeds. |

## Open-source reference review

Reference: [kalil0321/ats-scrapers](https://github.com/kalil0321/ats-scrapers) (MIT).

- Its Pinpoint scraper documents the unauthenticated `postings.json` endpoint and a `data` collection, duplicate suppression by posting ID, compensation visibility handling, employment-type mapping, and unknown-value preservation.
- Its iCIMS scraper documents HTML listing cards, 0-indexed pagination, job IDs, location/date extraction, and best-effort schema.org JSON-LD detail enrichment. It explicitly describes iCIMS as HTML-only rather than a public JSON feed.
- These are implementation references, not proof that any particular employer tenant currently exposes the endpoint. No source code was copied into this repository in this audit.

Reference: [hawkesj12/job-radar](https://github.com/hawkesj12/job-radar) (Apache-2.0), useful for normalization and provenance patterns. No code copied.

## Required verification before implementation / activation

For Franklin Electric / Pinpoint:
1. Make one bounded GET request to the exact candidate `postings.json` endpoint from the project environment.
2. Record HTTP status, content type, response size, top-level keys, number of postings, and a redacted sample of one record.
3. Confirm the tenant is the employer's public board and that every returned posting has a stable ID and employer-controlled posting URL.
4. Confirm whether the response includes all business units or only one tenant scope; avoid silently broadening or narrowing the target.
5. Add fixture tests for success, empty `data`, malformed JSON, unexpected payload, duplicate IDs, timeout, and rate-limit/server errors.
6. Map only fields supported by the existing jobs schema. Compensation must be discarded unless the employer explicitly marks it visible.

For Shambaugh & Son / iCIMS:
1. Fetch the exact first listing page and confirm the expected card structure and public access.
2. Confirm the next-page behavior and a reliable termination condition; reject a partial scan if the page guard is reached.
3. Confirm job ID uniqueness, absolute posting/apply URL, and whether listing location/date fields are consistently present.
4. Use bounded response sizes and request counts. Detail-page JSON-LD enrichment must be optional and failure-tolerant.
5. Add fixture tests for empty/malformed pages, duplicate IDs across pages, missing titles/URLs, pagination, timeout, and a closed/password-protected portal.

## Safety rules

- Do not add either employer to active `job_boards.json` in this audit.
- Do not invent a token from a hostname or careers URL.
- Do not convert an HTML page into a presumed JSON API.
- Unknown salary, date, location, and employment type remain unknown.
- Keep source URL and source platform provenance.
- Keep all tests isolated from the production database.
- Do not add dependencies, paid services, proxies, browser automation, or CI runs.

## Evidence links

- Franklin Electric official Pinpoint careers portal: https://franklin-electric.pinpointhq.com/
- Franklin Electric official North America listings page: https://franklin-electric.pinpointhq.com/north-america
- Franklin Electric privacy notice identifying Pinpoint: https://franklin-electric.pinpointhq.com/en/privacy-policy
- Shambaugh & Son iCIMS public posting example: https://careers-emcorgroup.icims.com/jobs/52311/shambaugh-%26-son%2C-l.p./job?mobile=true&needsRedirect=false
- Shambaugh & Son Michigan locations: https://www.shambaugh.com/contact/locations
- Existing project audit: `docs/ATS_ENDPOINT_VERIFICATION_2026-11-16.md`
- Reference implementations: https://github.com/kalil0321/ats-scrapers
