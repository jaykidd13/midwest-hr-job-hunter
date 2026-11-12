import ast
import hashlib
import re
import sys
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent
MODE = sys.argv[1] if len(sys.argv) > 1 else "detail"
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else (35000 if MODE == "audit" else 18000)
parts = []

def add(value=""):
    parts.append(str(value))

def read(relative):
    path = ROOT / relative
    return path.read_text(errors="replace") if path.is_file() else ""

def digest(relative):
    path = ROOT / relative
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "MISSING"

def functions(relative, predicate):
    source = read(relative)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        add(f"SYNTAX ERROR {relative}: {exc}")
        return
    lines = source.splitlines()
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = "\n".join(lines[node.lineno - 1:node.end_lineno])
            decorators = " ".join(
                ast.get_source_segment(source, d) or ""
                for d in node.decorator_list
            )
            if predicate(node.name, decorators, body):
                found.append((node.lineno, node.end_lineno, node.name, body))
    for start, end, name, body in sorted(found):
        add(f"\n--- {relative}: {name}, lines {start}-{end} ---")
        add(body)

def template(relative):
    path = ROOT / relative
    add(f"\n========== {relative} ==========")
    if not path.is_file():
        add("MISSING")
        return
    for number, line in enumerate(read(relative).splitlines(), 1):
        add(f"{number:4}: {line}")

def css_rules():
    terms = ("detail", "job", "reason", "gap", "salary",
             "decision", "badge", "card", "button")
    for relative in ("static/css/app.css", "static/css/dashboard.css"):
        source = read(relative)
        add(f"\n========== RELEVANT CSS: {relative} ==========")
        count = 0
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", source):
            selector = " ".join(selector.split())
            if any(term in selector.lower() for term in terms):
                add(f"{selector} {{ {body.strip()} }}")
                count += 1
                if count >= 35:
                    add("[CSS selector output capped at 35 rules]")
                    break

def test_references(terms, max_lines=45):
    add("\n========== RELEVANT TEST REFERENCES ==========")
    count = 0
    folder = ROOT / "tools"
    for path in sorted(folder.glob("test_*.py")):
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if any(term in line.lower() for term in terms):
                add(f"{path.name}:{number}: {line.strip()[:200]}")
                count += 1
                if count >= max_lines:
                    add("[test reference output capped]")
                    return

def inventory():
    add("\n========== TEST INVENTORY ==========")
    for path in sorted((ROOT / "tools").glob("test_*.py")):
        add(path.name)



def copy_to_clipboard(report):
    executable = shutil.which("termux-clipboard-set")
    if not executable:
        return False, "termux-clipboard-set not found"
    try:
        subprocess.run(
            [executable],
            input=report + "\n",
            text=True,
            check=True,
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return True, "copied"


def _audit_mask(value):
    value = str(value or "")
    if not value:
        return "[empty]"
    return "[REDACTED]#" + hashlib.sha256(value.encode()).hexdigest()[:8]


def _audit_json_records(relative):
    import json
    try:
        data = json.loads(read(relative))
    except Exception as exc:
        add(f"{relative}: unavailable ({type(exc).__name__})")
        return []
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("targets", "employers", "boards", "items"):
            if isinstance(data.get(key), list):
                return [x for x in data[key] if isinstance(x, dict)]
        return [data]
    return []


def _audit_safe_text(value):
    import re
    value = str(value or "")
    value = re.sub(
        r'(?i)\b(token|password|secret|api[_-]?key)\b\s*[:=]\s*[\'"][^\'"]+[\'"]',
        r'\1=[REDACTED]', value
    )
    value = re.sub(r'https?://[^\s\'"]+', lambda m: re.sub(
        r'\?.*$', '?[REDACTED]', m.group(0)
    ), value)
    return value


def _audit_source_functions(relative, names=None, all_functions=False):
    source = read(relative)
    if not source:
        add(f"\n--- {relative}: MISSING ---")
        return
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        add(f"\n--- {relative}: SYNTAX ERROR {exc} ---")
        return
    lines = source.splitlines()
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if all_functions or node.name in (names or set()):
                body = "\n".join(lines[node.lineno - 1:node.end_lineno])
                found.append((node.lineno, node.end_lineno, node.name, body))
    for start, end, name, body in sorted(found):
        add(f"\n--- {relative}: {name}, lines {start}-{end} ---")
        add(_audit_safe_text(body))
    if not found:
        add(f"\n--- {relative}: no requested functions found ---")


def _audit_json_summary():
    boards = _audit_json_records("job_boards.json")
    targets = _audit_json_records("regional_employer_targets.json")

    add("\n========== BOARD CONFIGURATION ==========")
    add(f"Configured board records: {len(boards)}")
    platform_counts = {}
    for board in boards:
        platform = str(board.get("platform") or board.get("discovery_platform") or "unknown").lower()
        platform_counts[platform] = platform_counts.get(platform, 0) + 1
    add(f"Platform counts: {platform_counts}")
    for board in boards:
        company = board.get("company") or board.get("name") or "Unknown"
        platform = board.get("platform") or board.get("discovery_platform") or "unknown"
        token = board.get("token") or board.get("board_token") or board.get("discovery_token") or ""
        active = board.get("active", board.get("is_active", "unspecified"))
        add(f"Board: {company} | platform={platform} | token={_audit_mask(token)} | active={active}")

    add("\n========== EMPLOYER TARGET SUMMARY ==========")
    add(f"Target records: {len(targets)}")
    statuses = {}
    industries = {}
    groups = {}
    normalized = {}
    for target in targets:
        status = str(target.get("status") or "unknown")
        industry = str(target.get("industry") or "unknown")
        group = str(target.get("group") or target.get("region") or "unknown")
        statuses[status] = statuses.get(status, 0) + 1
        industries[industry] = industries.get(industry, 0) + 1
        groups[group] = groups.get(group, 0) + 1
        name = " ".join(str(target.get("company") or target.get("name") or "").casefold().split())
        if name:
            normalized.setdefault(name, []).append(target)
    add(f"Statuses: {statuses}")
    add(f"Industries: {industries}")
    add(f"Regions/groups: {groups}")
    for name, records in sorted(normalized.items()):
        if len(records) > 1:
            add(f"POSSIBLE DUPLICATE TARGET: {name} ({len(records)} records)")
    for target in targets:
        company = target.get("company") or target.get("name") or "Unknown"
        add(
            f"Target: {company} | city={target.get('city', '')} "
            f"| group={target.get('group', target.get('region', ''))} "
            f"| industry={target.get('industry', '')} "
            f"| status={target.get('status', '')} "
            f"| ATS={target.get('ats_platform', '')} "
            f"| verification={target.get('verification_result', 'not recorded')} "
            f"| career_candidate={target.get('career_url_candidate', 'not recorded')} "
            f"| checked={target.get('research_checked_at', '')}"
        )


def _audit_database():
    import sqlite3
    db_path = ROOT / "jobs.db"
    add("\n========== READ-ONLY DATABASE AUDIT ==========")
    if not db_path.is_file():
        add(f"Database missing: {db_path}")
        return
    add(f"Database: {db_path}")
    try:
        uri = db_path.resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=5)
        con.row_factory = sqlite3.Row
    except Exception as exc:
        add(f"Database open failed: {type(exc).__name__}: {exc}")
        return

    try:
        tables = {
            row["name"] for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        add(f"Tables: {', '.join(sorted(tables))}")
        required = {
            "jobs": {
                "company", "title", "location", "decision", "salary_status",
                "is_active", "discovery_platform", "discovery_token",
                "source_type", "canonical_url"
            },
            "employer_scan_history": {
                "platform", "token", "company", "last_checked",
                "status", "listings_found", "error"
            },
            "employer_scan_runs": {
                "id", "platform", "token", "company", "checked_at",
                "status", "listings_found", "error"
            },
        }
        columns = {}
        for table, expected_columns in required.items():
            if table not in tables:
                add(f"MISSING TABLE: {table}")
                continue
            columns[table] = {
                row["name"] for row in con.execute(f"PRAGMA table_info({table})")
            }
            missing = expected_columns - columns[table]
            add(f"{table} columns: {len(columns[table])}; missing expected: {sorted(missing)}")

        job_cols = columns.get("jobs", set())
        yield_fields = {
            "company", "title", "location", "decision", "salary_status",
            "is_active", "discovery_platform", "discovery_token", "source_type"
        }
        if "jobs" in tables and yield_fields <= job_cols:
            query = """
                SELECT discovery_platform, discovery_token,
                       COUNT(*) AS discovered,
                       SUM(CASE WHEN is_active=1 THEN 1 ELSE 0 END) AS active,
                       SUM(CASE WHEN is_active=0 THEN 1 ELSE 0 END) AS inactive,
                       SUM(CASE WHEN decision IN ('strong_match','qualified') THEN 1 ELSE 0 END) AS good,
                       SUM(CASE WHEN decision='review' THEN 1 ELSE 0 END) AS review_count,
                       SUM(CASE WHEN decision='salary_verification' THEN 1 ELSE 0 END) AS salary_verification,
                       SUM(CASE WHEN decision='reject' THEN 1 ELSE 0 END) AS rejected,
                       SUM(CASE WHEN salary_status='pass' THEN 1 ELSE 0 END) AS salary_pass,
                       SUM(CASE WHEN salary_status='verify' THEN 1 ELSE 0 END) AS salary_missing,
                       SUM(CASE WHEN salary_status='overlap' THEN 1 ELSE 0 END) AS salary_overlap
                FROM jobs
                WHERE source_type='Direct employer API'
                GROUP BY discovery_platform, discovery_token
                ORDER BY discovered DESC
            """
            add("\n========== PER-BOARD JOB YIELD ==========")
            for row in con.execute(query):
                token = row["discovery_token"] or ""
                add(
                    f"{row['discovery_platform']} token={_audit_mask(token)} "
                    f"discovered={row['discovered']} active={row['active']} "
                    f"inactive={row['inactive']} good={row['good']} "
                    f"review={row['review_count']} salary_verify={row['salary_verification']} "
                    f"rejected={row['rejected']} salary_pass={row['salary_pass']} "
                    f"salary_missing={row['salary_missing']} "
                    f"salary_overlap={row['salary_overlap']}"
                )
        else:
            add("Per-board yield unavailable: jobs table lacks required columns")

        if "jobs" in tables and "canonical_url" in job_cols:
            add("\n========== DUPLICATE CANONICAL URLS ==========")
            duplicates = con.execute("""
                SELECT canonical_url, COUNT(*) AS n
                FROM jobs
                WHERE canonical_url IS NOT NULL AND canonical_url <> ''
                GROUP BY canonical_url HAVING COUNT(*) > 1
                ORDER BY n DESC LIMIT 30
            """)
            count = 0
            for row in duplicates:
                count += 1
                add(f"Duplicate URL: {_audit_safe_text(row['canonical_url'])} | rows={row['n']}")
            if not count:
                add("No duplicate canonical URLs found")

        if "employer_scan_runs" in tables:
            add("\n========== RECENT SCAN RUNS ==========")
            run_cols = columns.get("employer_scan_runs", set())
            if {"platform", "token", "company", "checked_at", "status",
                "listings_found", "error"} <= run_cols:
                rows = con.execute("""
                    SELECT platform, token, company, checked_at, status,
                           listings_found, error
                    FROM employer_scan_runs
                    ORDER BY id DESC LIMIT 30
                """)
                for row in rows:
                    add(
                        f"{row['checked_at']} | {row['company']} | {row['platform']} "
                        f"| token={_audit_mask(row['token'])} | {row['status']} "
                        f"| listings={row['listings_found']} "
                        f"| error={_audit_safe_text(row['error'])[:180]}"
                    )
            else:
                add("Scan-run table exists but expected columns are missing")
    except Exception as exc:
        add(f"Database audit query failed: {type(exc).__name__}: {exc}")
    finally:
        con.close()


def _audit_ui_and_country_references():
    add("\n========== EMPLOYER RESEARCH TEMPLATE ==========")
    relative = "templates/regional_employers.html"
    source = read(relative)
    if not source:
        add(f"{relative}: MISSING")
    else:
        terms = ("select", "option", "industry", "status", "platform",
                 "region", "search", "verify", "research")
        lines = source.splitlines()
        for number, line in enumerate(lines, 1):
            if any(term in line.lower() for term in terms):
                add(f"{relative}:{number}: {line.strip()[:240]}")

    add("\n========== UI JAVASCRIPT ==========")
    _audit_source_functions("static/js/ui.js", all_functions=True)
    if not read("static/js/ui.js"):
        add(read("static/js/ui.js"))

    add("\n========== COUNTRY / INTERNATIONAL REFERENCES ==========")
    terms = ("country", "international", "visa", "sponsor", "relocation",
             "remote", "work_location", "foreign", "canada", "china")
    found = 0
    for folder in ("templates", "static", "tools"):
        base = ROOT / folder
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix not in {".py", ".html", ".js", ".json"}:
                continue
            try:
                lines = path.read_text(errors="replace").splitlines()
            except OSError:
                continue
            for number, line in enumerate(lines, 1):
                if any(term in line.lower() for term in terms):
                    add(f"{path.relative_to(ROOT)}:{number}: {line.strip()[:220]}")
                    found += 1
                    if found >= 80:
                        add("[country reference output capped at 80 lines]")
                        return
    if not found:
        add("No country or international preference controls found in scanned files")


def build_audit_report():
    global parts
    parts = []
    add("HANDOFF REPORT: EMPLOYER RESEARCH AUDIT")
    add(f"PROJECT: {ROOT}")
    tracked = [
        "app.py", "discovery.py", "employer_research.py",
        "career_discovery.py", "job_boards.json",
        "regional_employer_targets.json",
        "templates/regional_employers.html", "templates/index.html",
        "static/js/ui.js", "tools/handoff.py",
    ]
    add("\n========== SOURCE HASHES ==========")
    for relative in tracked:
        add(f"{relative}: {digest(relative)}")

    add("\n========== LIVE APPLICATION FUNCTIONS ==========")
    _audit_source_functions("app.py", {
        "init_db", "regional_employers",
        "batch_research_regional_employers",
        "batch_verify_regional_employers",
        "update_regional_employer", "run_live_discovery",
        "location_priority",
    })
    add("\n========== DISCOVERY FUNCTIONS ==========")
    _audit_source_functions("discovery.py", {
        "load_boards", "verify_board_feed", "fetch_phenom",
        "scan_boards", "fetch_board",
    })
    _audit_source_functions("employer_research.py", all_functions=True)
    _audit_source_functions("career_discovery.py", all_functions=True)

    _audit_json_summary()
    _audit_database()
    _audit_ui_and_country_references()

    add("\n========== RELEVANT TEST REFERENCES ==========")
    test_references((
        "regional_employer", "verify_board_feed", "scan_boards",
        "discovery_platform", "phenom", "country", "international",
    ), max_lines=70)

    report = "\n".join(parts)
    return report


def main():
    add(f"HANDOFF REPORT: {MODE}")
    add(f"PROJECT: {ROOT}")
    add(f"REPORT LIMIT: {LIMIT} characters")

    tracked = [
        "app.py", "qualification.py", "resume_job_match.py",
        "templates/detail.html", "static/css/app.css",
        "static/css/dashboard.css"
    ]
    add("\n========== SOURCE HASHES ==========")
    for relative in tracked:
        add(f"{relative}: {digest(relative)}")

    if MODE == "detail":
        add("\n========== DETAIL ROUTE ==========")
        functions("app.py", lambda n, d, b:
                  n == "detail" or "detail.html" in b)
        template("templates/detail.html")
        css_rules()
        test_references(("detail.html", "why it matched",
                         "gaps or items", "job_detail", "render_template"))
    elif MODE == "qualification":
        add("\n========== QUALIFICATION FUNCTIONS ==========")
        functions("qualification.py", lambda n, d, b:
                  n in {"evaluate_job", "salary_check", "experience_context"})
        test_references(("salary_check", "evaluate_job",
                         "experience", "salary_status"))
    elif MODE == "matcher":
        add("\n========== MATCHER FUNCTIONS ==========")
        functions("resume_job_match.py", lambda n, d, b:
                  n in {"compare_resume_to_job", "_is_hr_role",
                        "_requirement_job_text", "_looks_truncated",
                        "_matches", "_evidence"})
        test_references(("compare_resume_to_job", "_is_hr_role",
                         "truncat", "recruiting"))
    elif MODE == "audit":
        report = build_audit_report()
        destination = ROOT / "handoff_audit.txt"
        destination.write_text(report + "\n")
        copied, clipboard_message = copy_to_clipboard(report)
        print(report[:LIMIT])
        if len(report) > LIMIT:
            print(f"\n[OUTPUT TRUNCATED. Complete report saved to {destination}]")
        else:
            print(f"\n[COMPLETE REPORT SAVED TO {destination}]")
        print(f"[REPORT CHARACTERS: {len(report)}]")
        print("[CLIPBOARD COPIED: complete report]" if copied else
              f"[CLIPBOARD NOT COPIED: {clipboard_message}]")
        return
    elif MODE == "inventory":
        inventory()
        test_references(("assert", "def test_"))
    else:
        add("Unknown mode. Use: detail, qualification, matcher, inventory, audit")
        return

    report = "\n".join(parts)
    destination = ROOT / f"handoff_{MODE}.txt"
    destination.write_text(report + "\n")
    copied, clipboard_message = copy_to_clipboard(report)
    print(report[:LIMIT])
    if len(report) > LIMIT:
        print(f"\n[OUTPUT TRUNCATED. Complete report saved to {destination}]")
    else:
        print(f"\n[COMPLETE REPORT SAVED TO {destination}]")
    print(f"[REPORT CHARACTERS: {len(report)}]")
    if copied:
        print("[CLIPBOARD COPIED: complete report]")
    else:
        print(f"[CLIPBOARD NOT COPIED: {clipboard_message}]")

if __name__ == "__main__":
    main()
