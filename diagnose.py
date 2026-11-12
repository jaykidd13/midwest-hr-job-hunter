import ast
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = []
def p(s=""): OUT.append(str(s))
def read(path):
    try: return path.read_text(encoding="utf-8", errors="replace")
    except Exception: return None
def block(path, node, label=""):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    start, end = node.lineno, getattr(node, "end_lineno", node.lineno)
    p(f"\n--- {label or getattr(node, 'name', 'SOURCE')} | {path.name}:{start}-{end} ---")
    for n in range(start, end + 1): p(f"{n:5}: {lines[n-1]}")
def parse(name):
    path = ROOT / name
    if not path.is_file(): p(f"\nNOT FOUND: {name}"); return None, None
    try:
        tree = ast.parse(read(path), filename=name)
        p(f"\nAST OK: {name}")
        return path, tree
    except SyntaxError as e:
        p(f"\nAST ERROR {name}:{e.lineno}: {e.msg}")
        return path, None
def funcs(tree):
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

p("MIDWEST HR JOB HUNTER DIAGNOSTIC REPORT")
p(f"Project: {ROOT}")
p("Read-only diagnostics. No application files modified.")

p("\n" + "="*70 + "\n1. COMPLETE DETAILS TEST LOG")
log = read(ROOT / "details_fix_run.log")
p(log if log is not None else "details_fix_run.log NOT FOUND")

p("\n" + "="*70 + "\n2. SAVE FORM TAGS IN TEMPLATE")
path = ROOT / "templates/index.html"
html = read(path)
if html is None:
    p("templates/index.html NOT FOUND")
else:
    lines = html.splitlines()
    matches = list(re.finditer(r"<form\b[^>]*>", html, re.I | re.S))
    count = 0
    for m in matches:
        tag = m.group()
        if not re.search(r'action\s*=\s*["\'][^"\']*/save[^"\']*["\']', tag, re.I):
            continue
        count += 1
        ln = html.count("\n", 0, m.start()) + 1
        p(f"\nSAVE FORM {count}, line {ln}")
        for n in range(max(1, ln-3), min(len(lines), ln+3)+1):
            p(f"{n:5}: {lines[n-1]}")
    p(f"Total matching save forms: {count}")

p("\n" + "="*70 + "\n3. APPLICATION TRACKING FUNCTIONS")
path, tree = parse("app.py")
if tree:
    source = read(path)
    found = 0
    for n in sorted(funcs(tree), key=lambda x: x.lineno):
        body = ast.get_source_segment(source, n) or ""
        if "application_status" in n.name or "application_status" in body or "/application" in body:
            block(path, n); found += 1
    if not found: p("No matching functions found.")

p("\n" + "="*70 + "\n4. POSTING AGE AND DATABASE INITIALIZATION")
if tree:
    found = set()
    for n in sorted(funcs(tree), key=lambda x: x.lineno):
        if n.name in {"posting_age_minutes", "init_db"}:
            block(path, n); found.add(n.name)
    for name in {"posting_age_minutes", "init_db"} - found: p(f"NOT FOUND: {name}")

p("\n" + "="*70 + "\n5. QUALIFICATION EVALUATION")
path, tree = parse("qualification.py")
if tree:
    found = False
    for n in funcs(tree):
        if n.name == "evaluate_job": block(path, n); found = True
    if not found: p("evaluate_job NOT FOUND")

p("\n" + "="*70 + "\n6. DISCOVERY RELEVANCE AND EXCLUDED PATTERNS")
path, tree = parse("discovery.py")
if tree:
    source = read(path)
    found = False
    for n in funcs(tree):
        if n.name == "is_relevant_job": block(path, n); found = True
    if not found: p("is_relevant_job NOT FOUND")
    found = False
    for n in ast.walk(tree):
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and t.id == "excluded_title_patterns" for t in targets):
                block(path, n, "excluded_title_patterns assignment"); found = True
    if not found: p("excluded_title_patterns assignment NOT FOUND")

p("\n" + "="*70 + "\n7. BACKUP INVENTORY AND TEXT CONTENT")
backup = ROOT / "backups"
extensions = {".py", ".html", ".txt", ".log", ".json", ".md"}
files = sorted(x for x in backup.rglob("*") if x.is_file()) if backup.is_dir() else []
p(f"Backup files found: {len(files)}")
for f in files:
    p(f"\nFILE: {f.relative_to(ROOT)} | {f.stat().st_size} bytes")
    if f.suffix.lower() in extensions:
        try:
            with f.open(encoding="utf-8", errors="replace") as stream:
                for i, line in enumerate(stream, 1):
                    if i > 200:
                        p("... truncated after 200 lines ...")
                        break
                    p(f"{i:5}: {line.rstrip()}")
        except Exception as e: p(f"READ ERROR: {e}")

p("\n" + "="*70 + "\n8. SHA-256 SOURCE HASHES")
for name in ("app.py", "qualification.py", "discovery.py", "templates/index.html"):
    f = ROOT / name
    p(f"{name}: {hashlib.sha256(f.read_bytes()).hexdigest()}" if f.is_file() else f"{name}: NOT FOUND")

report = ROOT / "diagnose_report.txt"
report.write_text("\n".join(OUT) + "\n", encoding="utf-8")
print(f"Wrote diagnose_report.txt ({report.stat().st_size} bytes)")
