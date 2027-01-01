# Portfolio-wide source reuse process

**Owner:** portfolio engineering workflow  
**Canonical audit:** [PORTFOLIO_REUSE_AUDIT_2027-01-01.md](PORTFOLIO_REUSE_AUDIT_2027-01-01.md)

This process applies to pod2m4b, Midwest HR Job Hunter, The Comedy Lab, IPTV-Discovery, Fli.cx TV, and the AI Collaboration OS. It is a common review process, not a shared runtime library. Projects remain independent.

## 1. Candidate intake

For every candidate, record:

- Project and concrete problem to solve.
- Upstream repository URL and default branch.
- Exact commit SHA inspected (never rely on a moving branch name).
- Candidate type: code, fixture/test, architecture pattern, design reference, documentation/skill, or data lead.
- Exact files/modules that appear relevant.
- What measurable improvement is expected.

A screenshot, README feature list, generated demo, or star count is not implementation evidence.

## 2. Source inspection

Read the implementation and its call sites, not just its public interface.

Trace:

1. Inputs and validation.
2. Parsing/normalization and error handling.
3. Storage and persistence.
4. Network/process boundaries.
5. Security-sensitive operations.
6. Output contract and downstream consumers.
7. Tests and fixtures that exercise those behaviors.

Record exact repository paths and relevant line ranges/commit pins. If source code cannot be inspected, classify the candidate as **reference-only**.

## 3. License gate

Before copying or adapting any code, test, prompt, fixture, asset, or documentation:

- Read the repository's actual LICENSE file at the pinned commit.
- Check file-level or directory-level license exceptions and third-party notices.
- Check the license of any dependency or embedded asset that would also be imported.
- Record required copyright notices, NOTICE files, attribution, source-offer, or reciprocal obligations.
- Do not infer permission from public visibility, lack of a license badge, or a README claim.
- No-license material is **not cleared for copying**; ideas and unprotected functional concepts may be independently implemented.
- Copyleft is not automatically prohibited for a private project, but obligations must be understood before copying or exposing modified software to other users.
- For private-only IPTV-Discovery, retain the user's no-redistribution intent in the decision record; it does not erase upstream license terms.

Allowed outcomes: **CLEAR**, **CLEAR WITH CONDITIONS**, **REFERENCE ONLY**, or **REJECT**. No code is ported while status is unresolved.

## 4. Maintenance and security gate

Record the audit date and inspect:

- Last meaningful commit and commit activity over time.
- Archived status, maintainer activity, release cadence, and open issue/PR backlog.
- Current CI/test results, not just the presence of a workflow badge.
- CodeQL, Trivy, OSV, Dependabot, or equivalent results where accessible.
- Lockfiles/manifests, runtime/toolchain versions, dependency count, abandoned packages, and known advisories.
- Build provenance and whether workflows depend on self-hosted runners or unavailable secrets.
- Open security reports and unresolved high-impact defects.

If a security-alert API is unavailable, record **NOT VERIFIED**. Never convert missing evidence into a clean bill of health.

## 5. Compare against the receiving project

Before proposing a port, inspect the receiving project's current branch and map:

- Existing modules and public interfaces.
- Existing behavior and tests.
- Existing dependencies and platform constraints.
- Current bug reports and measured baseline.
- Product rules that must not change.

Write a short overlap statement: **already exists / missing / partial / incompatible**. Reject duplicate implementations. Preserve the receiving project's architecture and data contracts unless a separate, evidence-backed change is approved.

## 6. Choose the smallest useful reuse

Prefer in this order:

1. A missing regression test or fixture.
2. A small pure function or isolated algorithm.
3. A provider-specific adapter pattern.
4. A bounded workflow/skill/checklist.
5. A UI interaction pattern implemented in the receiving stack.
6. A library dependency only when a measured benefit outweighs its maintenance and security cost.
7. A whole application/framework only as a last resort.

Keep unrelated projects independent. A common pattern does not justify a common runtime package. A shared component is allowed only when it has a stable contract, multiple real consumers, compatible dependencies/licenses, and independent tests.

## 7. Port and verify

Each port gets a separate commit or PR in the receiving project's existing branch.

Required sequence:

1. Preserve the current baseline and working behavior.
2. Add a failing test or measurable acceptance check first.
3. Port the smallest implementation that satisfies it.
4. Add upstream attribution/license notices where required.
5. Run focused tests, full relevant project tests, lint/build, and security checks.
6. Compare before/after results.
7. Inspect the diff for unrelated changes, new dependencies, secret leakage, and weakened safety gates.
8. Keep the PR unmerged until the user authorizes merge.

No paid APIs, subscriptions, trials, or new services are introduced as part of reuse without separate approval.

## 8. Measure outcomes

Every accepted port must state one or more measurable outcomes, for example:

- More parser fixtures passing.
- Fewer malformed listings or duplicate records.
- Better source coverage with live verification.
- Lower conversion time or memory use.
- Better chapter timeline validation.
- Improved remote-control navigation success.
- Fewer CI failures or faster recovery.
- Reduced manual steps without weakening approval gates.

A copied file, dependency added, or number of lines changed is not an outcome.

## 9. Required audit record

Use this compact record for each candidate:

| Field | Required value |
|---|---|
| Candidate | Repository and URL |
| Pin | Full commit SHA and audit date |
| License | SPDX identifier, exceptions, attribution/conditions |
| Source | Exact paths and functions/classes |
| Tests | Exact test paths and latest observed CI result |
| Maintenance | Last commit, open issues, archived/release status |
| Dependencies | Manifest/lockfile, runtime, notable risk |
| Security | CodeQL/Trivy/OSV/Dependabot result or NOT VERIFIED |
| Existing overlap | Current receiving-project paths/tests |
| Decision | CLEAR / CONDITIONAL / REFERENCE ONLY / REJECT |
| Port | Smallest proposed change and receiving branch |
| Acceptance | Test command and before/after metric |

## 10. Portfolio operating rule

The audit is refreshed when a candidate is about to be used, not on a calendar merely for appearances. Recheck the pinned source, license, security, and maintenance state before every new import. Keep a changelog of accepted/rejected decisions and close out each backlog item with the receiving PR, tests, measured result, and any remaining risk.
