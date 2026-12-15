# ATS adapter reuse prototype (Issue #133)

## Candidate upstreams to evaluate
- https://github.com/kalil0321/ats-scrapers (MIT): unified Job model and maintained ATS adapters, including Workday, Greenhouse, Lever, Ashby and others.
- https://github.com/jobspipe/ats-job-apis: documented public ATS endpoint reference and request caveats, including Workday and common ATS vendors.
- https://github.com/mherzog4/job-boards (MIT): focused public Ashby, Greenhouse and Lever integrations.

## Current local architecture
discovery.py already contains bounded direct API adapters for Greenhouse, Lever, Ashby, Workable, SmartRecruiters and Workday. It has bounded HTTP retries, response size limits, a 40-board cap, and Workday-specific bounded pagination/detail fetching. The goal is to identify actual uncovered platforms or correctness gaps, not duplicate existing adapters.

## Evaluation matrix
For each upstream adapter, compare:
- Public endpoint and employer board identifier requirements
- Pagination and maximum result behavior
- Rate limits, retry behavior, timeout and response-size limits
- Posting descriptions, location normalization, remote flags, employment type
- Salary and currency data, posting dates/timestamps
- Stable external IDs and canonical job URLs for deduplication
- Source attribution, license, dependency footprint, Python compatibility
- Termux/Android suitability and maintenance activity

## Prototype constraints
- Choose one platform not already adequately covered by local code.
- Place it behind the current bounded discovery interface and canonical job schema.
- Keep source provenance and upstream license/attribution notices.
- No new runtime dependency until its necessity is demonstrated.
- Do not import a broad framework just to gain one endpoint.
- No unbounded global crawl or production DB writes.

## Acceptance
- A compatibility matrix citing concrete upstream files and license information.
- One isolated adapter or shim, fixture-driven tests, and bounded HTTP behavior.
- Validate deduplication and preserve existing board readers.
- Explicit adopt/adapt/reject recommendation.
