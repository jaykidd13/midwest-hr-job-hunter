from pathlib import Path
import shutil
from datetime import datetime

root = Path(".")
installer = root / "tools/install_dashboard_ux.py"
app = root / "app.py"
template = root / "templates/index.html"

print("=== CURRENT DASHBOARD STATE ===")
for path in (app, template):
    print(f"{path}: {path.stat().st_size} bytes")

for path in (
    root / "static/js/dashboard.js",
    root / "static/css/dashboard.css",
):
    print(f"{path}: {'exists' if path.exists() else 'not installed'}")

if not installer.exists():
    raise SystemExit("Installer is missing. No application files changed.")

source = installer.read_text()
try:
    compile(source, str(installer), "exec")
except SyntaxError as exc:
    print(f"Installer syntax error at line {exc.lineno}: {exc.msg}")
    print("Leaving the working application untouched.")
    raise SystemExit(2)

print("PASS: Installer syntax is valid")
