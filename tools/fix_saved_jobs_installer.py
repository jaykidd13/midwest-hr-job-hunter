from pathlib import Path
import subprocess
import sys

installer = Path("tools/install_saved_jobs.py")
source = installer.read_text()

old = "' {% if j.url %}<a href="
new = "'{% if j.url %}<a href="

count = source.count(old)
if count != 2:
    raise SystemExit(
        f"STOP: Expected 2 incorrect anchors in installer, found {count}. "
        "No changes made."
    )

source = source.replace(old, new)
installer.write_text(source)

print("PASS: Both installer anchors now match the actual template.")

result = subprocess.run(
    [sys.executable, str(installer)],
    check=False
)

if result.returncode:
    raise SystemExit("INSTALLATION FAILED. Review the installer output.")

print("PASS: Saved-jobs installer completed.")
