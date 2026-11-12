from pathlib import Path
from datetime import datetime
import shutil

p = Path("app.py")
source = p.read_text()

start = source.find("def toggle_saved_job(")
if start < 0:
    raise SystemExit("STOP: Save route not found.")

end = source.find("\n@app.route", start)
if end < 0:
    end = len(source)

route = source[start:end]

if route.count("if c.rowcount == 0:") != 1:
    raise SystemExit("STOP: Expected rowcount check not found exactly once.")

if route.count("c.execute(") != 1:
    raise SystemExit("STOP: Unexpected save-route structure. No changes made.")

backup = Path("backups") / (
    "app_before_saved_route_fix_" +
    datetime.now().strftime("%Y%m%d_%H%M%S") + ".py"
)
backup.parent.mkdir(exist_ok=True)
shutil.copy2(p, backup)

route = route.replace("c.execute(", "cursor = c.execute(", 1)
route = route.replace("c.rowcount", "cursor.rowcount", 1)

p.write_text(source[:start] + route + source[end:])

compile(p.read_text(), str(p), "exec")
print(f"PASS: Save route corrected. Backup: {backup}")
