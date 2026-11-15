# Midwest HR Job Hunter: Project Objectives

Last updated: 2026-11-09

## 1. Product purpose

Build a polished, mobile-first HR job discovery and tracking application using Python and Flask. Indeed is the minimum acceptable usability benchmark. The application discovers, evaluates, ranks, saves, and tracks opportunities. It must not submit applications automatically.

## 2. Job qualification rules

- Minimum annualized base salary: $70,000.
- No upper salary-range ceiling. The starting salary or lower endpoint must not exceed $140,000.
- A range beginning at or below $140,000 can qualify even when its upper endpoint exceeds $140,000.
- A fixed starting salary above $140,000 is rejected.
- Bonus, commission, and OTE do not count as base salary.
- A salary range crossing the $70,000 threshold requires review. A maximum below $70,000 is rejected.
- Reversed or internally inconsistent salary-range endpoints require verification. Do not silently reorder malformed compensation figures.
- Hourly roles must annualize to at least $70,000 using explicitly stated weekly hours. If weekly hours are missing, send compensation to verification rather than assuming a 40-hour schedule.
- Part-time roles must annualize using scheduled hours. Missing hours require review.
- Contract roles can qualify when annualized compensation meets the threshold. Preserve contract duration, weekly hours, annualized compensation, and total contract value separately.
- Required HR experience below six years can qualify. Exactly six years requires review. Seven or more years is rejected.
- For experience ranges, use the lower endpoint. Preferred experience alone does not trigger rejection.
- Distinguish required HR experience from general experience.
- Exclude internships, co-ops, and seasonal positions.
- Exclude standalone payroll positions, but do not automatically exclude legitimate HR coordinator, HR analyst, or HR management roles.
- Recruiting-only roles remain eligible when otherwise qualified.
- Relevant families include HR Generalist, HR Specialist, HR Business Partner, Employee Relations, Talent Acquisition, recruiting, People Operations, HR Operations, Benefits, Compensation, HR Manager, and HR Director.
- Do not invent salary, experience, relocation, sponsorship, or work-eligibility evidence.

## 3. Geography and relocation

- Prioritize Michigan, especially Grand Rapids and Metro Detroit.
- Also prioritize Toledo and Fort Wayne.
- Expand into employers and cities with practical rail access to Chicago, without misrepresenting distance or commute feasibility.
- Preserve existing geographic groups. Add separate groups rather than distorting existing definitions.
- Preferred Michigan markets include Grand Rapids, Lansing, Ann Arbor, Ypsilanti, Howell, Metro Detroit, Battle Creek, and Kalamazoo.
- Relocation support is a valuable priority signal.
- Distinguish posting-specific relocation offers, employer-level policies, unverified information, and explicit denial.
- Never infer that relocation is unavailable from silence.
- Never represent a general employer policy as proof that a particular job qualifies.
- International roles require explicit visa or work-permit sponsorship.
- Remote U.S. roles require verification of U.S. work eligibility and geographic availability.
- Do not silently apply an outdated geographic exclusion rule. Any hard relocation gate must be explicitly reconciled with current user direction.

## 4. Discovery strategy

Maintain independent discovery channels:
- Employer career pages and verified ATS feeds.
- General job boards and professional association job boards.
- HR professional resources, certifications, associations, local chapters, and networking.
- Corporate expansion and economic development intelligence.
- Acquisitions, mergers, ownership changes, private equity, facility takeovers, and consolidation.
- New facilities, site selection, land purchases, permits, construction, equipment installation, production lines, new shifts, and hiring ramps.
- Suppliers, logistics companies, contractors, and service providers benefiting from major investments.
- Small and medium companies reaching the scale where dedicated HR staffing becomes likely.
- Existing directory employers experiencing growth, not only new market entrants.

## 5. Expansion Intelligence

Build a separate expansion pipeline. Do not mix expansion projects with job postings, ATS feeds, or the employer directory.

Capture where available:
- Company, parent company, subsidiary, and operating name.
- Project and location.
- Project type and lifecycle stage.
- Announcement, construction, opening, and hiring dates.
- Investment and projected jobs.
- Evidence URLs, publication dates, and confidence.
- Local workforce and supplier implications.
- Career page and ATS information.
- HR hiring signals and likely hiring windows.
- Relocation evidence and last-checked date.

Track stages such as announcement, site selection, permitting, construction, equipment installation, initial hiring, ramp-up, steady-state operations, delay, cancellation, and completion.

Distinguish an expansion announcement from an actual job listing. Never invent a job from an announcement.

Monitor economic development agencies, local governments, planning and zoning records, building permits, incentives, company announcements, investor materials, and credible trade publications.

Assess likely workforce scale and HR hiring potential. Large capital investment does not necessarily mean large headcount.

## 6. HR professional resources

Create a distinct HR Resources directory for professional associations, certifications, chapters, job boards, networking, and career resources. Include SHRM, HRCI, ASE, MISHRM, and relevant local and state chapters. Verify links before marking resources verified. Keep this directory separate from employer ATS feeds.

## 7. Employer directory

Keep employer targets separate from job boards, HR resources, and expansion projects. Verify official career pages before adding employers. Do not invent ATS platforms, board tokens, feed URLs, or verification status. Do not activate unverified feeds.

## 8. User experience

- Mobile-first, polished, modern interface.
- Indeed is the minimum acceptable usability benchmark.
- Strong search, filtering, sorting, pagination, saved jobs, and application tracking.
- Keep saved jobs accessible near the top.
- Compact job cards with qualification information visible.
- Clear counts, understandable controls, and useful empty states.
- Minimize scrolling and unnecessary navigation.
- AJAX actions should avoid full-page reloads where practical.
- Preserve filter state where practical.
- Never sacrifice qualification accuracy for visual simplicity.

## 9. Engineering rules

- Inspect actual source, interfaces, schema, and tests before changing code.
- Never assume route behavior, object attributes, database columns, or template anchors.
- Make one focused patch at a time.
- Every code change requires a descriptive behavioral test.
- Test positive, negative, boundary, and failure cases where applicable.
- Preserve passing regression tests.
- Distinguish application failures from test-harness failures.
- Use isolated temporary databases for tests. Verify isolation before importing or initializing the application.
- Never use production jobs.db as a test fixture.
- Preserve existing job, saved-job, application, and follow-up data.
- Prefer append-safe changes and migrations that do not destroy existing records.
- Do not add a job-status-change history or audit trail.
- Back up files before modification.
- Use concise, reproducible commands with clear PASS/FAIL output and actionable errors.
- Do not claim implementation or test success without evidence.
- Keep permanent helper tools small and focused, preferably under 100 lines each.
- Avoid giant all-in-one runners and unnecessary overengineering.
- For Termux instructions, specify the exact directory, command, paste order, and expected results.

## 10. Collaboration and handoff

ChatGPT is the primary implementation lead and continuity keeper. Claude is an independent auditor for difficult reviews, architecture, test design, and visual design decisions. Do not have multiple models edit the same files concurrently.

The authoritative documents are PROJECT_OBJECTIVES.md and CLAUDE.md. Keep the generated LLM handoff synchronized with them. Clearly distinguish:
1. Current requirements.
2. Implemented and verified behavior.
3. Implemented but not yet verified behavior.
4. Planned work.
5. Superseded requirements and historical decisions.

Never describe historical test results as current test results without rerunning the tests.

## 11. Immediate roadmap

1. Establish and maintain authoritative project documentation and an accurate LLM handoff.
2. Add the HR professional resources directory.
3. Build the separate Expansion Intelligence pipeline.
4. Improve relocation evidence capture and job-level workflow.
5. Expand and verify employer targets and independent discovery sources.
6. Continue qualification accuracy, regression testing, and mobile UX improvements.
