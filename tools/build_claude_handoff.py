from pathlib import Path
import zipfile
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "CLAUDE_HANDOFF.zip"

BRIEF = """# Midwest HR Job Hunter: Independent Engineering Audit

## Assignment

Act as an independent senior software engineer and quality auditor.
ChatGPT is the project lead and primary implementer. Do not make
uncoordinated edits. Your job is to identify defects, challenge
assumptions, find missing tests, and review proposed changes.

Inspect the actual attached source. Never assume an interface,
database schema, route, or function behavior.

## Engineering rules

1. Inspect source, interfaces, schema, and tests before recommending changes.
2. Every proposed change needs a focused behavioral test.
3. Use isolated temporary databases for tests.
4. Never use the production jobs.db as a test fixture.
5. Protect all saved jobs, applications, dates, notes, and resume files.
6. Recommend one focused change at a time.
7. Distinguish verified defects from suspicions.
8. Give exact file names and line references.
9. Do not claim tests were run unless you actually ran them.
10. Do not edit files unless explicitly authorized.
11. Do not create a status-change history or audit-trail feature.
12. Avoid speculative rewrites and unnecessary refactoring.

## Project

Local-first Flask application running in Android Termux.
Project directory: ~/Midwest-HR-Job-Hunter/midwest_hr_job_hunter
Local address: 127.0.0.1:5055
Database: SQLite, jobs.db
Python version last verified: 3.13.13
There is no Git repository.

## Career qualification rules

Salary:
- $70,000 annual base minimum.
- $140,000 is a threshold for the lower endpoint or fixed starting salary,
  NOT the upper endpoint of a salary range.
- $140K-$160K is eligible.
- $120K-$160K is eligible.
- $139,999-$160K is eligible.
- $140,001-$170K is rejected.
- Fixed $145K is rejected.
- A range crossing $70K is Review, not Reject.
- Entirely below $70K is Reject.
- Missing salary requires review.

Experience:
- Required experience below 6 years is eligible.
- Exactly 6 years is Review.
- 7 or more years is Reject.
- Use the lower endpoint for ranges.
- Preferred experience alone does not trigger rejection.

Include HR Generalist, HRBP, Employee Relations, Talent Acquisition,
recruiting, People Operations, HR Manager, HR Director, HR Operations,
Benefits, Compensation, and HR Specialist roles.
Recruiting-only roles must remain eligible.
Exclude internships, co-ops, seasonal jobs, standalone payroll,
and clearly unrelated administrative roles.

TSA and Amtrak are important target employers. Include transportation,
hospitality, restaurants, manufacturing, healthcare, and logistics.

Relocation assistance is a priority signal. Distinguish explicit
posting-specific evidence from employer-level policy and unverified
information. Silence is not proof that relocation is unavailable.

## Resume matcher audit

The deterministic resume matcher must not overstate qualifications.

Known examples requiring careful treatment:
- Generic candidate workflows do not prove full-cycle recruiting.
- Generic compliance language does not prove employment compliance.
- Generic use of the word built does not prove policy development.
- Attending training does not prove training delivery.
- Fleet driver records do not prove OSHA experience.
- Benefits deductions or COBRA notifications alone do not prove
  full benefits administration.
- A job collaborating with Talent Acquisition is not necessarily
  a recruiting job.
- Equal-opportunity and accommodation boilerplate must not turn a
  non-HR position into an HR position.

Saved jobs previously reviewed:
- Job 127: Nox Metals People Operations Generalist. Legitimate HR role.
  Do not overstate hands-on payroll processing or OSHA experience.
- Job 128: Nox Metals Recruiter. Legitimate recruiting role.
  Resume supports manufacturing recruiting and 75+ hires, but does not
  establish daily AI use, Ashby, LinkedIn Recruiter, or defense/ITAR.
- Job 129: Mercy Health HR Service Delivery Partner. Description was
  truncated. Treat as incomplete, not as a complete comparison.
- Job 131: Munson Healthcare HR Specialist. Legitimate HR operations.
  Talent Acquisition is a collaborator, not necessarily a job duty.
- Job 132: fairlife Warehouse Operator. Non-HR despite incidental
  references to Talent Acquisition and accommodation boilerplate.

## Current known state

The last verified full test suite result was 84 passing tests on
November 9, 2026. This predates the latest attempted role-classification
patch. Do not assume that patch passed.

The first attempt stopped safely because an insertion point did not
match. The corrected patch was supplied, but its execution result
has not yet been confirmed.

Resume storage and analysis features exist. The application uses a
separate resumes table. Do not casually alter the jobs schema.

Known risks to inspect in current source:
- Resume deletion removes the database row before attempting file unlink.
- Deleting the master resume may leave no other resume promoted.
- The app-wide 413 handler redirects to /resumes even for other routes.
- The upload limit may affect CSV import.
- Two SQLite ResourceWarnings appeared in resume upload tests.

These are investigation leads, not confirmed current defects.

## Your first assignment

Audit the resume matcher and its tests first.

Check:
1. HR role classification precision and recall.
2. Boilerplate filtering.
3. Whether requirements are actual duties or qualifications.
4. Evidence strength and false positives.
5. Incomplete descriptions.
6. Recruiting and HR title recognition.
7. Whether the output distinguishes supported, partially supported,
   not evidenced, and needs attention.

Then review salary and experience boundary tests.

After that, inspect resume storage and database lifecycle.

Review mobile UX only after correctness risks are addressed.

## Required response format

### Verdict
Brief overall assessment.

### Verified findings
For each finding:
- Severity: Critical, High, Medium, or Low.
- Exact file and line/function.
- Observed behavior.
- Practical consequence.
- Reproduction or supporting test.

### False positives and false negatives
Use concrete examples.

### Missing tests
Name the test and expected behavior.

### Minimal recommendations
Order by risk reduction and implementation effort.

### Top three actions
Finish with the three most valuable next steps.

Be concise. Do not repeat this brief back to the project lead.
"""

PROMPT = """Read CLAUDE_ENGINEERING_BRIEF.md first.

You are the independent engineering auditor, not the primary implementer.
Inspect the actual source and tests in this package.

Start with the resume matcher. Verify whether the latest role-classification
patch is present and whether its tests exist. Do not assume it passed.

Then audit qualification boundaries and resume/database data integrity.

Return:
1. Overall verdict.
2. Five highest-value verified findings, severity-ranked.
3. Exact source locations and evidence.
4. False positives and false negatives.
5. Missing behavioral tests.
6. Minimal patch sequence for ChatGPT.
7. Three highest-value next actions.

Do not edit files. Do not claim tests were run unless you ran them.
Do not invent source lines or infer behavior from filenames.
"""

# Explicit source allowlist. Sensitive files and production data are excluded.
root_files = [
    "app.py",
    "qualification.py",
    "resume_analysis.py",
    "resume_job_match.py",
    "discovery.py",
    "sources.py",
    "career_discovery.py",
    "employer_research.py",
    "regional_employer_targets.json",
    "job_boards.json",
    "requirements.txt",
    "README.md",
]

test_files = [
    "test_resume_job_match.py",
    "test_resume_match_precision.py",
    "test_resume_match_classification.py",
    "test_qualification_experience_ranges.py",
    "test_salary_abbreviated_ranges.py",
    "test_salary_extraction_safety.py",
    "test_app_import_safety.py",
    "test_db_connection_lifecycle.py",
    "test_resume_storage_schema.py",
    "test_duplicate_handling.py",
]

files = []
for name in root_files:
    p = ROOT / name
    if p.is_file():
        files.append(p)

for folder in ("templates", "static"):
    directory = ROOT / folder
    if directory.is_dir():
        for p in directory.rglob("*"):
            if p.is_file() and p.suffix.lower() in {
                ".html", ".css", ".js", ".json", ".svg"
            }:
                files.append(p)

for name in test_files:
    p = ROOT / "tools" / name
    if p.is_file():
        files.append(p)

# Include only small, non-sensitive project documentation.
for name in ("CODING_STANDARD.md", "PROJECT_STATUS.md", "README.md"):
    p = ROOT / name
    if p.is_file():
        files.append(p)

# Deduplicate and reject sensitive paths, databases, backups, and generated files.
selected = []
seen = set()
excluded = re.compile(
    r"(^|/)(\.git|\.venv|venv|__pycache__|private_resumes|backups?)(/|$)"
    r"|(^|/)\.env($|\.)"
    r"|\.bak($|_)|\.backup($|_)|\.before_|\.old$|\.orig$|~$",
    re.I,
)

for p in files:
    rel = p.relative_to(ROOT).as_posix()
    if rel in seen or excluded.search(rel):
        continue
    if p.name in {"jobs.db", "LLM_HANDOFF.txt", "CLAUDE_HANDOFF.zip"}:
        continue
    if p.suffix.lower() not in {
        ".py", ".html", ".css", ".js", ".json", ".md", ".txt", ".svg"
    }:
        continue
    seen.add(rel)
    selected.append((p, rel))

if not selected:
    raise SystemExit("STOP: no project files selected.")

OUTPUT.unlink(missing_ok=True)

with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as z:
    z.writestr("CLAUDE_ENGINEERING_BRIEF.md", BRIEF)
    z.writestr("CLAUDE_AUDIT_PROMPT.txt", PROMPT)
    for p, rel in selected:
        z.write(p, "project/" + rel)

    manifest = "\n".join("project/" + rel for _, rel in selected)
    z.writestr("PACKAGE_MANIFEST.txt", manifest + "\n")

with zipfile.ZipFile(OUTPUT) as z:
    bad = z.testzip()
    if bad:
        OUTPUT.unlink(missing_ok=True)
        raise SystemExit("STOP: ZIP integrity check failed at " + bad)
    names = z.namelist()

print("\nCLAUDE PACKAGE CREATED")
print("File:", OUTPUT)
print("Source files:", len(selected))
print("ZIP size:", f"{OUTPUT.stat().st_size:,}", "bytes")
print("\nIncluded files:")
for _, rel in selected:
    print(" ", rel)

print("\nExcluded by design:")
print("  Production database and backups")
print("  Private resumes and personal documents")
print("  Environment files and credentials")
print("  Virtual environments and Python caches")
print("  Old handoff exports")

print("\nZIP integrity: PASS")
print("Upload CLAUDE_HANDOFF.zip to Claude.")
