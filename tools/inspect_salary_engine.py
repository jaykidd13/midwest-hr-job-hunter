import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
import inspect

print("\n=== SALARY AND QUALIFICATION FUNCTIONS ===")

for name, obj in inspect.getmembers(app, inspect.isfunction):
    if any(term in name.lower() for term in ("salary", "compensation", "evaluate", "qualif")):
        print(f"\n--- {name}{inspect.signature(obj)} ---")
        try:
            print(inspect.getsource(obj)[:14000])
        except (OSError, TypeError):
            print("Source unavailable")

print("\n=== NOX RECRUITER EVALUATION ===")
for name in ("evaluate_job", "evaluate_qualification"):
    fn = getattr(app, name, None)
    if fn:
        print(name, inspect.signature(fn))
