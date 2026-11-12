from pathlib import Path
import subprocess
import sys

root = Path("../research/open_source_references").resolve()

repos = {
    "ats-scrapers": "https://github.com/kalil0321/ats-scrapers.git",
    "freehire": "https://github.com/strelov1/freehire.git",
    "job-forager": "https://github.com/nipunsomani/job-forager.git",
    "ats-job-boards-reference":
        "https://github.com/GregoryBolshakov/ats-job-boards-reference.git",
}

failures = []

for name, url in repos.items():
    dest = root / name
    if (dest / ".git").is_dir():
        print(f"EXISTS: {name}")
        continue

    print(f"DOWNLOADING: {name}")
    result = subprocess.run(
        ["git", "clone", "--quiet", "--depth", "1", url, str(dest)],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        failures.append(name)
        print(f"FAILED: {name}: {result.stderr.strip()[:300]}")
    else:
        print(f"DOWNLOADED: {name}")

terms = (
    "greenhouse", "lever", "ashby", "workday",
    "smartrecruiters", "oracle", "successfactors",
    "normalize", "dedup", "retry", "fetch", "job",
    "salary", "filter", "source", "ingest", "career",
)

report = ["OPEN SOURCE REFERENCE INVENTORY", "=" * 42]

for name in repos:
    repo = root / name
    report.extend(["", f"PROJECT: {name}"])

    if not (repo / ".git").is_dir():
        report.append("STATUS: Not downloaded")
        continue

    def git(*args):
        p = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True
        )
        return p.stdout.strip() if p.returncode == 0 else "Unavailable"

    report.append(f"COMMIT: {git('rev-parse', '--short', 'HEAD')}")
    report.append(f"UPDATED: {git('log', '-1', '--format=%cs')}")

    license_file = next(
        (repo / n for n in ("LICENSE", "LICENSE.md", "COPYING")
         if (repo / n).is_file()),
        None,
    )
    report.append(
        "LICENSE: " + (
            license_file.read_text(encoding="utf-8", errors="replace")
            [:350].replace("\n", " ")
            if license_file else "No root license file found"
        )
    )

    files = []
    for path in repo.rglob("*"):
        if not path.is_file():
            continue
        if any(x in {".git", "node_modules", "vendor", "__pycache__"}
               for x in path.parts):
            continue
        if path.suffix.lower() not in {
            ".py", ".go", ".md", ".toml", ".json", ".sql", ".yml", ".yaml"
        }:
            continue
        rel = path.relative_to(repo).as_posix()
        if any(term in rel.lower() for term in terms):
            files.append(rel)

    report.append("RELEVANT FILES:")
    report.extend(f"  {f}" for f in sorted(files)[:60])
    if len(files) > 60:
        report.append(f"  ... plus {len(files) - 60} more")

output = root / "REFERENCE_INVENTORY.txt"
output.write_text("\n".join(report) + "\n", encoding="utf-8")

print("\n" + "\n".join(report))
print(f"\nINVENTORY: {output}")

if failures:
    print(f"\nINCOMPLETE: {len(failures)} repositories failed.")
    sys.exit(1)

print("\nSUCCESS: All four reference repositories inventoried.")
