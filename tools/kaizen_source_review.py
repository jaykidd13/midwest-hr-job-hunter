from pathlib import Path
import re
import subprocess

root = Path("../research/open_source_references").resolve()
project = Path(".").resolve()
out = []

def add(value=""):
    out.append(str(value))

def read(path, limit=90):
    try:
        lines = path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
        return "\n".join(lines[:limit])
    except Exception as exc:
        return f"[Unable to read: {exc}]"

def git(repo, *args):
    p = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True
    )
    return p.stdout.strip() if p.returncode == 0 else "Unavailable"

projects = [
    "ats-scrapers",
    "freehire",
    "job-forager",
    "ats-job-boards-reference",
]

add("OPEN SOURCE ENGINEERING REVIEW")
add("=" * 55)

for name in projects:
    repo = root / name
    add(f"\n\n{'=' * 55}")
    add(f"REFERENCE: {name}")

    if not (repo / ".git").exists():
        add("NOT DOWNLOADED")
        continue

    add(f"COMMIT: {git(repo, 'rev-parse', '--short', 'HEAD')}")
    add(f"DATE: {git(repo, 'log', '-1', '--format=%cs')}")

    files = [
        p for p in repo.rglob("*")
        if p.is_file()
        and not any(x in {".git", "node_modules", "vendor",
                          "__pycache__", ".venv"} for x in p.parts)
    ]

    add(f"FILE COUNT: {len(files)}")

    # Project documentation and dependency manifests.
    important = [
        "README.md", "pyproject.toml", "requirements.txt",
        "go.mod", "package.json", "LICENSE",
        "docs/architecture.md", "docs/features.md",
    ]

    for filename in important:
        path = repo / filename
        if path.is_file():
            add(f"\n--- {filename} ---")
            add(read(path, 65))

    # Identify ATS adapters, collectors, models, tests and ingestion logic.
    patterns = re.compile(
        r"(greenhouse|lever|ashby|workday|smart.?recruiters|"
        r"oracle|successfactors|icims|paycom|adp|workable|"
        r"scraper|crawler|ingest|normalize|dedup|retry|"
        r"salary|location|job.?board|adapter)",
        re.I,
    )

    candidates = []
    for path in files:
        if path.suffix.lower() not in {
            ".py", ".go", ".js", ".ts", ".md", ".json", ".toml", ".sql"
        }:
            continue
        rel = path.relative_to(repo).as_posix()
        if patterns.search(rel):
            candidates.append(rel)

    add("\nRELEVANT SOURCE FILES:")
    for filename in sorted(candidates)[:100]:
        add(f"  {filename}")

    # Print the first portion of likely Python adapter files.
    adapter_files = [
        repo / f for f in candidates
        if (repo / f).suffix == ".py"
        and re.search(
            r"(greenhouse|lever|ashby|workday|smart.?recruiters|"
            r"oracle|successfactors|icims|paycom|adp|workable)",
            f, re.I
        )
    ]

    for path in adapter_files[:5]:
        add(f"\n--- ADAPTER SOURCE: {path.relative_to(repo)} ---")
        add(read(path, 100))

# Inspect our application architecture.
add("\n\n" + "=" * 55)
add("OUR APPLICATION: CURRENT ARCHITECTURE")

for filename in [
    "discovery.py", "qualification.py", "career_discovery.py",
    "employer_research.py",
]:
    path = project / filename
    if path.is_file():
        add(f"\n--- {filename}: {path.stat().st_size} bytes ---")
        add(read(path, 110))

for filename in [
    "job_boards.json", "regional_employer_targets.json",
]:
    path = project / filename
    if path.is_file():
        add(f"\n--- {filename}: data overview ---")
        try:
            import json
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key, value in data.items():
                    if isinstance(value, list):
                        add(f"{key}: {len(value)} records")
                    else:
                        add(f"{key}: {type(value).__name__}")
            elif isinstance(data, list):
                add(f"Records: {len(data)}")
        except Exception as exc:
            add(f"Read error: {exc}")

report = "\n".join(out)
destination = root / "ENGINEERING_REVIEW.txt"
destination.write_text(report, encoding="utf-8")

print(report[:26000])
print("\nFULL REPORT:", destination)
print("REPORT CHARACTERS:", len(report))
