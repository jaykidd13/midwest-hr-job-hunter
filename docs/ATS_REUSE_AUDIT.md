# ATS connector reuse audit

**Purpose:** accelerate direct-employer discovery by adapting proven connector patterns while retaining this application's Flask/SQLite architecture.

## Existing verified code surface

The current `discovery.py` dispatches to seven connector families:

- Greenhouse
- Lever
- Ashby
- SmartRecruiters
- Workable
- Phenom
- Workday

The configured employer catalog is the source of truth for which boards are active. Run:

```bash
python tools/ats_coverage_audit.py
```

The report intentionally separates connector support from employer feed verification. A connector being technically supported does not establish that a particular employer has a public feed or that its token is valid.

## Reuse candidate

[Stapply ATS Scrapers](https://github.com/kalil0321/ats-scrapers) is MIT-licensed and has a broad connector catalog. Treat it as a source of implementation patterns and fixture cases, not as a runtime dependency. Review the repository's current LICENSE and individual connector code before copying or adapting any implementation. Preserve copyright and license notices.

Potential gaps to investigate include ADP, isolved Hire, iCIMS, BambooHR, JazzHR, Jobvite, Recruitee, Rippling, SAP SuccessFactors, Taleo, and UKG. These are candidates only; no feed is assumed public or usable.

## Porting rules

1. Prefer small isolated adapters over importing an entire scraping framework.
2. Map results into the existing canonical job dictionary consumed by `discovery.py`.
3. Keep source IDs, canonical posting URLs, source publication timestamps, and location data when available.
4. Use public unauthenticated endpoints only; no account/session bypass.
5. Require TLS verification, bounded timeouts and response sizes, safe redirects, and per-host pacing.
6. Do not silently invent posting dates or salary values.
7. Fixture-test pagination, empty feeds, malformed payloads, duplicate IDs, and URL validation.
8. Do not change the database schema or add runtime dependencies without a separate reviewed proposal.

## Decision

First ship the coverage report and use it to select one missing connector based on the actual Michigan employer target list. The likely next candidate should be chosen from employer ATS evidence, not popularity alone.


## Reuse applied: Michigan Workday employer boards

The MIT-licensed [Job Hunter Toolkit](https://github.com/job-hunter-toolkit/job-hunter-toolkit) maintains a broad, fixture-tested public ATS connector registry. Its Workday registry at commit `06626f6f285ee2404676ea3aa39320a4b1bbdc4e` identifies these Michigan-relevant employer board URLs:

- BorgWarner — `borgwarner.wd5.myworkdayjobs.com/BorgWarner_Careers`
- Stryker — `stryker.wd1.myworkdayjobs.com/StrykerCareers`
- Stellantis — `stellantis.wd3.myworkdayjobs.com/External_Career_Site_ID01`
- Stoneridge — `stoneridge.wd5.myworkdayjobs.com/Careers`

These public board identifiers are reused as configuration, not copied connector code. The existing local Workday adapter remains the runtime implementation. The entries are enabled so the next bounded scan can verify them through the public CXS endpoint. Their current availability and listing counts are **not yet live-verified**; a failed or empty response must be reported as such, not represented as successful discovery.

The upstream project is MIT-licensed; see its [LICENSE](https://github.com/job-hunter-toolkit/job-hunter-toolkit/blob/06626f6f285ee2404676ea3aa39320a4b1bbdc4e/LICENSE).
