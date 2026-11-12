import sqlite3
import re

con = sqlite3.connect("jobs.db")
con.row_factory = sqlite3.Row

rows = con.execute("""
    SELECT id, title, company, location, salary, salary_status,
           decision, employment_type, description
    FROM jobs
    WHERE lower(coalesce(salary_status,'')) IN ('verify','overlap','review')
       OR lower(coalesce(decision,'')) = 'salary_overlap_review'
       OR lower(coalesce(decision,'')) = 'salary_verification'
    ORDER BY company, title
""").fetchall()

pattern = re.compile(
    r'(\$[\d,]+(?:\.\d{2})?\s*(?:-|to|–|through)\s*\$?[\d,]+'
    r'|\$[\d,]+(?:\.\d{2})?\s*(?:per hour|/hour|hourly|annually|per year)'
    r'|salary range|compensation range|base salary|pay range'
    r'|annual compensation|hourly rate)',
    re.I
)

print(f"\nSALARY REVIEW AUDIT: {len(rows)} jobs")
print("=" * 85)

for row in rows:
    print(f"\n#{row['id']} | {row['title']} | {row['company']}")
    print(f"Location: {row['location']}")
    print(f"Salary field: {row['salary'] or 'Not disclosed'}")
    print(f"Salary status: {row['salary_status']}")
    print(f"Decision: {row['decision']}")
    print(f"Employment: {row['employment_type'] or 'Unspecified'}")

    description = row['description'] or ''
    matches = list(pattern.finditer(description))

    if not matches:
        print("DESCRIPTION CHECK: No obvious compensation language found.")
    else:
        print("COMPENSATION EVIDENCE:")
        seen = set()
        for match in matches[:10]:
            excerpt = description[max(0, match.start()-100):min(len(description), match.end()+140)]
            excerpt = " ".join(excerpt.split())
            if excerpt not in seen:
                print(" -", excerpt)
                seen.add(excerpt)

print("\nNo records modified.")
con.close()
