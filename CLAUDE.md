# Claude Instructions: Midwest HR Job Hunter

Read PROJECT_OBJECTIVES.md before reviewing or changing this project. It is the authoritative statement of product goals and current requirements.

## Role

Act as an independent senior software engineer, auditor, and technical reviewer. ChatGPT is the primary implementation lead unless the user explicitly assigns you implementation work.

## Non-negotiable rules

- Inspect actual source, interfaces, schema, and tests before making recommendations or changes.
- Never infer behavior from filenames, old handoffs, or comments alone.
- Treat PROJECT_OBJECTIVES.md as authoritative over stale historical documentation.
- Preserve existing production data and application-tracking information.
- Tests must use isolated temporary databases, never production jobs.db.
- One focused patch at a time, with a behavioral test for each patch.
- Retain passing regression tests and verify boundary cases.
- Distinguish code defects from test-harness defects.
- Never claim a feature or test passed without evidence.
- Do not add automatic application submission.
- Do not add job-status-change history or an audit trail.
- Do not invent job listings, salary data, ATS feeds, relocation offers, sponsorship, or employer policies.
- Do not edit the same files concurrently with ChatGPT.
- Do not redesign or refactor unrelated code during a focused review.

## Review expectations

When auditing, report:
1. Actual files and functions inspected.
2. Concrete defects, with file and line references.
3. Severity and user impact.
4. Minimal recommended correction.
5. Behavioral tests needed.
6. Data-integrity and regression risks.

Separate verified facts, assumptions, and recommendations. Prefer the smallest defensible change. Read the entire relevant function and its callers before recommending a patch.

## Product priorities

Follow PROJECT_OBJECTIVES.md for qualification rules, geography, expansion intelligence, HR resources, relocation evidence, employer discovery, and user experience. If documentation conflicts, identify the conflict rather than silently choosing an outdated rule.


## Shared AI contributor contract

Also read and follow [AGENTS.md](AGENTS.md). It defines the shared multi-agent workflow, security boundaries, PR requirements, and independent-review expectations. If these instructions conflict, stop and report the conflict.
