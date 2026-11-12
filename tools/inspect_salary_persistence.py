import sys
import sqlite3
import inspect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app

result = app.evaluate_job({})
print("EVALUATION TYPE:", type(result))
print("EVALUATION FIELDS:", getattr(result, "__dict__", {}))

print("\nDATABASE UPDATE REFERENCES:")
source = inspect.getsource(app.save_job)
for line_no, line in enumerate(source.splitlines(), 1):
    if any(x in line.lower() for x in ("update jobs", "salary_status", "decision", "reasons", "gaps", "score")):
        print(f"{line_no}: {line.strip()}")

con = sqlite3.connect("jobs.db")
print("\nJOB TABLE COLUMNS:")
for row in con.execute("PRAGMA table_info(jobs)"):
    print(row[1])
con.close()
