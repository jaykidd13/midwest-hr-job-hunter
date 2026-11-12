from pathlib import Path
import ast, json, sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

passed, failed = [], []

def check(label, fn):
    try:
        fn()
        passed.append(label)
    except Exception as exc:
        failed.append((label, str(exc)))

def python_syntax():
    for p in Path(".").rglob("*.py"):
        if any(x in p.parts for x in ("backups", ".git", "__pycache__", ".venv", "venv")):
            continue
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p))

def json_files():
    for p in Path(".").glob("*.json"):
        json.loads(p.read_text(encoding="utf-8"))

def templates():
    from app import app
    for p in Path("templates").glob("*.html"):
        app.jinja_env.get_template(p.name)

def navigation():
    for name in ("index.html", "detail.html", "regional_employers.html"):
        s = Path("templates", name).read_text(encoding="utf-8")
        assert 'class="app-nav"' in s, f"Navigation missing in {name}"
        assert "regional-employers" in s, f"Employer link missing in {name}"

def routes():
    from app import app
    rules = {r.rule for r in app.url_map.iter_rules()}
    required = {"/", "/regional-employers", "/regional-employers/research",
                "/regional-employers/verify", "/export.csv"}
    missing = required - rules
    assert not missing, f"Missing routes: {sorted(missing)}"

def flask_smoke():
    from app import app
    client = app.test_client()
    for route in ("/", "/regional-employers", "/static/css/app.css"):
        response = client.get(route)
        assert response.status_code == 200, f"{route}: HTTP {response.status_code}"
    css = client.get("/static/css/app.css").data
    assert b"app-nav" in css, "Navigation CSS not served"

check("Python syntax across project", python_syntax)
check("Root JSON data files parse", json_files)
check("All Jinja templates compile", templates)
check("Navigation consistent across three screens", navigation)
check("Core application routes registered", routes)
check("Flask page and stylesheet smoke tests", flask_smoke)


# AUTOMATED UNIT TEST DISCOVERY
_test_result = __import__("subprocess").run(
    [
        sys.executable,
        "-m",
        "unittest",
        "discover",
        "-s",
        "tools",
        "-p",
        "test_*.py",
    ],
    cwd=__import__("pathlib").Path(__file__).resolve().parents[1],
    capture_output=True,
    text=True,
)

if _test_result.returncode == 0:
    passed.append("Automated unit test suite")
else:
    _diagnostic = (_test_result.stdout + "\\n" + _test_result.stderr).strip()
    failed.append((
        "Automated unit test suite",
        _diagnostic[-1800:] or "Unit test runner failed without diagnostic output",
    ))

print("\n===== KAIZEN AUDIT =====")
for item in passed:
    print("PASS:", item)
for label, error in failed:
    print("FAIL:", label, "|", error)
print(f"\nRESULT: {len(passed)} passed, {len(failed)} failed")
if failed:
    sys.exit(1)
print("PROJECT HEALTH CHECK PASSED")
