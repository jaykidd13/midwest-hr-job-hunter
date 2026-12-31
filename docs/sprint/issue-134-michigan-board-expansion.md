# Michigan employer board expansion (Issue #134)

## Objective
Increase newly discovered relevant Michigan HR jobs, not raw API volume.

## Existing verified board catalog
Current job_boards.json has Greenhouse, Lever, Ashby, SmartRecruiters, Workable, and Workday boards. PR #129 added BorgWarner, Stryker, Stellantis, and Stoneridge Workday boards; PR #130 adds Michigan and US-remote search terms and Michigan-first detail-fetch allocation.

## Target segments
1. Tier-1 automotive suppliers and manufacturing employers across Metro Detroit, Lansing, Ann Arbor, Jackson, Battle Creek, Kalamazoo, Grand Rapids and surrounding areas.
2. Healthcare and regional hospital systems.
3. Higher education, community colleges, and public-sector employers.
4. Industrial/automation, logistics, engineering, and other employers with meaningful HR departments.
5. Verified US-remote roles only when the posting explicitly allows US-wide remote work.

## ATS discovery sequence
For each employer:
- Confirm official employer career site and ATS provider.
- Identify the actual board/tenant identifier from the canonical source.
- Probe a public endpoint within existing HTTP bounds.
- Confirm the returned company and job URL correspond to the employer.
- Add only if the endpoint returns valid listings and has a useful signal for job-family searches.
- Keep search bounded; reject guessed tenants and dead boards.

## HR-focused search terms
human resources, HR generalist, HR business partner, employee relations, recruiter, talent acquisition, HRIS, benefits, compensation, people operations.

## Acceptance
- Each new board has its own fixture tests, source provenance, and live smoke result.
- Show count of relevant Michigan HR jobs, not just raw source listings.
- Keep Michigan-first bounded detail-fetch priority and existing international record retention behavior.
- Do not mark global/unknown roles as eligible for Michigan or US work authorization.
- No production DB changes or automatic applications.
