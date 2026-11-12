import sqlite3
import json
import re

con = sqlite3.connect("jobs.db")
con.row_factory = sqlite3.Row

rows = con.execute("""
    SELECT id, title, company, location, salary, employment_type,
           decision, salary_status, reasons, gaps, description,
           annualized_min, annualized_max, relocation_status,
           visa_sponsorship_status
    FROM jobs
    WHERE lower(decision) = 'reject'
    ORDER BY company, title
""").fetchall()

print(f"\nREJECTED JOB AUDIT: {len(rows)} records")
print("=" * 90)

for job in rows:
    print(f"\n#{job['id']} | {job['title']} | {job['company']}")
    print(f"Location: {job['location']}")
    print(f"Salary: {job['salary'] or 'Undisclosed'}")
    print(f"Employment: {job['employment_type'] or 'Unspecified'}")
    print(f"Annualized: {job['annualized_min']} to {job['annualized_max']}")
    print(f"Salary status: {job['salary_status']}")
    print(f"Relocation: {job['relocation_status']}")
    print(f"Visa: {job['visa_sponsorship_status']}")

    for label, field in (("REASONS", "reasons"), ("GAPS", "gaps")):
        try:
            values = json.loads(job[field] or "[]")
        except (ValueError, TypeError):
            values = [job[field]]
        print(f"{label}:")
        for value in values:
            print(f"  - {value}")

    description = job["description"] or ""
    matches = re.findall(
        r".{0,100}(?:\d+\s*\+?\s*(?:years?|yrs?)|"
        r"(?:bachelor|master|degree|intern|seasonal|"
        r"relocation|sponsorship|remote)).{0,130}",
        description,
        re.IGNORECASE
    )
    if matches:
        print("RELEVANT POSTING TEXT:")
        for match in matches[:12]:
            print("  " + " ".join(match.split()))

    print("-" * 90)

con.close()
