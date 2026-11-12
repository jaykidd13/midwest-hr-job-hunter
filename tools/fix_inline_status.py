from pathlib import Path
from datetime import datetime
import shutil, sys

p = Path("app.py")
s = p.read_text()
start = s.index("def update_application_tracking(job_id):")
end = s.index("\n\n# Initialize the database", start)
route = s[start:end]

branch = """    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        with db() as c:
            cursor = c.execute(
                'UPDATE jobs SET application_status=? WHERE id=?',
                (status, job_id)
            )
            if cursor.rowcount == 0:
                return {'ok': False, 'error': 'Job not found.'}, 404
        return {'ok': True, 'status': status}

"""

if branch not in route:
    sys.exit("STOP: Expected AJAX branch not found. No files changed.")

route = route.replace(branch, "", 1)
anchor = "    with db() as c:"
if anchor not in route:
    sys.exit("STOP: Existing database update not found. No files changed.")

route = route.replace(anchor, branch + anchor, 1)
s = s[:start] + route + s[end:]

backup = Path("backups") / ("inline_status_route_fix_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
shutil.copy2(p, backup / p.name)
p.write_text(s)
print("PASS: AJAX branch now runs before full-form update.")
print("Backup:", backup)
