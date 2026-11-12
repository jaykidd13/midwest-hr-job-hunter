from pathlib import Path
from datetime import datetime
import sqlite3
import sys

database = Path("jobs.db").resolve()
backup_dir = Path("backups")
backup_dir.mkdir(exist_ok=True)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = backup_dir / f"jobs_before_saved_migration_{stamp}.db"

# Make a consistent SQLite backup.
source = sqlite3.connect(str(database))
destination = sqlite3.connect(str(backup))
source.backup(destination)
destination.close()

integrity = sqlite3.connect(str(backup)).execute(
    "PRAGMA integrity_check"
).fetchone()[0]

if integrity != "ok":
    raise SystemExit(f"STOP: Database backup failed integrity check: {integrity}")

source.close()
print(f"PASS: Database backup created: {backup}")
print("PASS: Backup integrity check")

# Activate the database migration.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as application

if hasattr(application, "init_db"):
    application.init_db()

conn = sqlite3.connect(str(database))
columns = {
    row[1] for row in conn.execute("PRAGMA table_info(jobs)")
}

if "is_saved" not in columns:
    conn.close()
    raise SystemExit("FAIL: is_saved migration was not applied.")

job = conn.execute(
    "SELECT id, is_saved FROM jobs ORDER BY id LIMIT 1"
).fetchone()

if not job:
    conn.close()
    raise SystemExit("FAIL: No job available for route testing.")

job_id, original_saved = job
conn.close()
print("PASS: Database migration verified")

# Exercise both real POST routes and restore the original value.
client = application.app.test_client()

try:
    response = client.post(
        f"/job/{job_id}/save",
        data={"saved": "1"}
    )
    if response.status_code not in (302, 303):
        raise RuntimeError(f"Save route returned HTTP {response.status_code}")

    conn = sqlite3.connect(str(database))
    saved = conn.execute(
        "SELECT is_saved FROM jobs WHERE id=?", (job_id,)
    ).fetchone()[0]
    conn.close()

    if saved != 1:
        raise RuntimeError("Save action did not persist.")

    print("PASS: Save action persisted")

    response = client.post(
        f"/job/{job_id}/save",
        data={"saved": "0"}
    )
    if response.status_code not in (302, 303):
        raise RuntimeError(f"Remove route returned HTTP {response.status_code}")

    conn = sqlite3.connect(str(database))
    removed = conn.execute(
        "SELECT is_saved FROM jobs WHERE id=?", (job_id,)
    ).fetchone()[0]
    conn.close()

    if removed != 0:
        raise RuntimeError("Remove action did not persist.")

    print("PASS: Remove action persisted")

finally:
    conn = sqlite3.connect(str(database))
    conn.execute(
        "UPDATE jobs SET is_saved=? WHERE id=?",
        (original_saved, job_id)
    )
    conn.commit()
    conn.close()
    print("PASS: Test job's original saved state restored")

response = client.get("/")
if response.status_code != 200:
    raise SystemExit(f"FAIL: Dashboard returned HTTP {response.status_code}")

saved_page = client.get("/?saved=1")
if saved_page.status_code != 200:
    raise SystemExit(
        f"FAIL: Saved-jobs filter returned HTTP {saved_page.status_code}"
    )

print("PASS: Dashboard loads")
print("PASS: Saved-jobs filter loads")
print("\nSAVED-JOBS RUNTIME VALIDATION PASSED")
print("Restart the running Flask server to load the updated application.")
