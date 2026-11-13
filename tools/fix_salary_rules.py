import sys
import re
import json
import sqlite3
import shutil
import ast
import importlib
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app
import qualification

SOURCE = Path(qualification.__file__).resolve()
DB = ROOT / "jobs.db"
BACKUPS = ROOT / "backups"
BACKUPS.mkdir(exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

src_backup = BACKUPS / f"qualification_salary_{stamp}.py"
db_backup = BACKUPS / f"jobs_salary_{stamp}.db"

source = SOURCE.read_text()
tree = ast.parse(source)

def function_node(name):
    matches = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {name} function, found {len(matches)}")
    return matches[0]

parser_node = function_node("extract_description_salary")
parser_start = parser_node.lineno - 1
parser_end = parser_node.end_lineno

parser_code = '''def extract_description_salary(description):
    """Extract explicitly labeled salary and hourly pay figures."""
    text = str(description or "")
    if not text:
        return ""

    amount = r"\\\\$?\\\\s*\\\\d[\\\\d,]*(?:\\\\.\\\\d+)?\\\\s*k?"
    labels = (
        r"compensation\\\\s+information|compensation\\\\s+range|"
        r"base\\\\s+salary|salary\\\\s+range|annual\\\\s+salary|"
        r"base\\\\s+pay|pay\\\\s+range|hourly\\\\s+rate|pay\\\\s+rate|"
        r"starting\\\\s+pay|salary"
    )

    range_pattern = re.compile(
        rf"(?P<label>{labels})"
        rf"(?P<between>[^.!?\\\\n]{{0,100}}?)"
        rf"(?P<low>{amount})\\\\s*(?:-|to|through)\\\\s*(?P<high>{amount})",
        re.I
    )

    for match in range_pattern.finditer(text):
        between = match.group("between")
        if re.search(r"\\\\b(?:bonus|commission|ote|equity|incentive)\\\\b", between, re.I):
            continue
        low = match.group("low").replace("$", "").strip()
        high = match.group("high").replace("$", "").strip()
        context = text[match.start():match.end()+45]
        if re.search(r"\\\\b(?:hourly|per hour|an hour)\\\\b", context, re.I):
            return f"${low}-${high} per hour"
        return f"${low}-${high}"

    single_pattern = re.compile(
        rf"(?P<label>{labels})"
        rf"(?P<between>[^.!?\\\\n]{{0,100}}?)"
        rf"(?P<value>{amount})",
        re.I
    )

    for match in single_pattern.finditer(text):
        between = match.group("between")
        if re.search(r"\\\\b(?:bonus|commission|ote|equity|incentive)\\\\b", between, re.I):
            continue
        value = match.group("value").replace("$", "").strip()
        context = text[match.start():match.end()+45]
        if re.search(r"\\\\b(?:hourly|per hour|an hour)\\\\b", context, re.I):
            return f"${value} per hour"
        return f"${value}"

    return ""
'''

source = (
    source[:parser_node.lineno - 1]
    + parser_code
    + source[parser_end:]
)

tree = ast.parse(source)
evaluate_node = next(
    n for n in tree.body
    if isinstance(n, ast.FunctionDef) and n.name == "evaluate_job"
)
evaluate_lines = source.splitlines(keepends=True)
evaluate_source = "".join(evaluate_lines[evaluate_node.lineno - 1:evaluate_node.end_lineno])

anchor = "    # Salary verification remains independent of qualification."
if evaluate_source.count(anchor) != 1:
    raise RuntimeError("Could not uniquely locate salary decision anchor.")

replacement = '''    # A range crossing the minimum requires review, not qualification.
    # Existing hard rejections remain unchanged.
    if (
        not hard_hr_experience_reject
        and not standalone_payroll_reject
        and salary_status == 'overlap'
        and decision != 'reject'
    ):
        decision = 'review'

    # Salary verification remains independent of qualification.'''

source = source.replace(anchor, replacement, 1)
compile(source, str(SOURCE), "exec")

# Test the new parser before changing the project.
namespace = {}
# Intentional: execute the in-memory, syntax-checked source to test its parser before writing it.  # nosec B102
exec(compile(source, str(SOURCE), "exec"), namespace)
extract = namespace["extract_description_salary"]

tests = {
    "Filevine range": (
        "Compensation Information: $80,000-120,000",
        "$80,000-120,000"
    ),
    "Existing salary label": (
        "Base salary range $75,000 to $95,000",
        "$75,000-$95,000"
    ),
    "Hourly range": (
        "Hourly rate $35-$45 per hour",
        "$35-$45 per hour"
    )
}

for label, (sample, expected) in tests.items():
    actual = extract(sample)
    if actual != expected:
        raise RuntimeError(f"{label}: expected {expected}, got {actual}")
    print("PASS:", label)

# Back up database and source before committing changes.
shutil.copy2(SOURCE, src_backup)
con = sqlite3.connect(DB)
bk = sqlite3.connect(db_backup)
con.backup(bk)
bk.close()

if sqlite3.connect(db_backup).execute("PRAGMA integrity_check").fetchone()[0] != "ok":
    raise RuntimeError("Database backup integrity check failed")

try:
    SOURCE.write_text(source)
    importlib.reload(qualification)
    importlib.reload(app)

    con.row_factory = sqlite3.Row
    expected = {
        120: ("pass", "strong_match"),
        128: ("overlap", "review"),
        127: ("overlap", "review")
    }

    for job_id, target in expected.items():
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise RuntimeError(f"Missing job #{job_id}")

        result = app.evaluate_job(dict(row))
        actual = (result.salary_status, result.decision)
        if actual != target:
            raise RuntimeError(f"Job #{job_id}: expected {target}, got {actual}")

        con.execute("""
            UPDATE jobs SET score=?, decision=?, salary_status=?,
                reasons=?, gaps=? WHERE id=?
        """, (
            result.score, result.decision, result.salary_status,
            json.dumps(result.reasons),
            json.dumps(getattr(result, "missing_or_unclear", [])),
            job_id
        ))
        print(f"PASS: #{job_id} -> {actual}")

    con.commit()
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    print("PASS: Database integrity")
    print("SOURCE BACKUP:", src_backup)
    print("DATABASE BACKUP:", db_backup)
    print("SALARY RULE REPAIR PASSED")

except Exception:
    con.rollback()
    SOURCE.write_text(src_backup.read_text())
    importlib.reload(qualification)
    importlib.reload(app)
    print("FAILED: Source restored from backup.")
    raise
finally:
    con.close()
