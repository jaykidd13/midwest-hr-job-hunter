# Operating Rules

Standing rules for any AI or human contributor. Docs only; does not change code behavior.

## 1. Inspect before coding
- Never write code against assumed file names, schema, column headers, or function signatures.
- If the exact current source, schema, or file is not in hand, request ALL missing dependencies in one batched request before writing code.

## 2. Data integrity and type safety
- Join on immutable system IDs first. No fuzzy or name-only matching when IDs exist.
- Read IDs and codes as strings (display values / dtype=str). Format destination cells as plain text before writing so leading zeros survive.
- Never use locale-dependent date parsing. Normalize calendar dates deterministically, with no timezone shifts.
- Fail closed: every mutation script defaults to read-only DRY_RUN. Any write must revalidate live preconditions, lock the resource, verify read-back values, support rollback (values and formatting), and write an itemized audit log.

## 3. Single source of truth
- Do not re-audit or rewrite already-verified logic unless a specific defect is identified.
- Separate facts verified in the current session from reported claims or assumptions.
- Handoff status blocks are produced only when requested, and must be PII-sanitized.

## 4. Platform realism
- Verify native platform constraints (triggers, quotas, permissions) before proposing automation. Prefer the simplest native trigger over external infrastructure.

## 5. Delivery format
- Every response ends with a labeled action section: WHO / WHAT (numbered steps, or "No action needed") / WHERE / WHEN / HOW.

## Repo hygiene
- One focused patch at a time, each with a behavioral test using isolated temporary databases, never production data.
- Do not edit the same files concurrently with another contributor.
