import sys
import sqlite3
import inspect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app

salary_check = app.evaluate_job.__globals__.get("salary_check")

print("\n=== ACTUAL SALARY CHECK FUNCTION ===")
if salary_check:
    print("Module:", salary_check.__module__)
    print(inspect.getsource(salary_check))
else:
    print("Could not resolve salary_check from evaluator globals.")

con = sqlite3.connect("jobs.db")
con.row_factory = sqlite3.Row

for job_id in (120, 128, 127):
    job = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        continue

    data = dict(job)
    extracted = app.extract_description_salary(data.get("description"))
    result = app.evaluate_job(data)

    print(f"\n=== JOB #{job_id}: {data['title']} ===")
    print("Stored salary:", data.get("salary"))
    print("Extracted salary:", extracted or "None")
    print("Salary status:", data.get("salary_status"))
    print("Current decision:", data.get("decision"))
    print("Fresh evaluation:", result)

con.close()
