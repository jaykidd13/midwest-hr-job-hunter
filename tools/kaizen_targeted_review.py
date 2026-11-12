from pathlib import Path
import re

ROOT = Path.cwd()
REF = ROOT.parent / "research" / "open_source_references"
OUT = REF / "ENGINEERING_DECISION_REVIEW.txt"

TARGETS = {
    "ats-scrapers": [
        "LICENSE", "pyproject.toml",
        "src/ats_scrapers/fetch.py",
        "src/ats_scrapers/client.py",
        "src/ats_scrapers/models.py",
        "src/ats_scrapers/scrapers/base.py",
        "src/ats_scrapers/scrapers/greenhouse.py",
        "src/ats_scrapers/scrapers/lever.py",
        "src/ats_scrapers/scrapers/ashby.py",
        "src/ats_scrapers/scrapers/workday.py",
    ],
    "job-forager": [
        "LICENSE", "pyproject.toml", "requirements.txt",
        "src/jobforager/normalize/job_normalizer.py",
        "src/jobforager/normalize/dedupe.py",
        "src/jobforager/normalize/location_resolver.py",
        "src/jobforager/normalize/ats_detector.py",
        "src/jobforager/normalize/job_filter.py",
        "src/jobforager/search/greenhouse.py",
        "src/jobforager/search/lever.py",
        "src/jobforager/search/ashby.py",
        "src/jobforager/search/workday.py",
    ],
    "freehire": [
        "LICENSE", "go.mod",
        "cmd/ingest/board_health.go",
        "cmd/ingest/crawl_order.go",
        "cmd/ingest/store.go",
        "cmd/ingest/coverage.go",
        "cmd/ingest/crawled.go",
        "cmd/harvest-boards/adapter_prober.go",
        "cmd/harvest-boards/workday_discover.go",
        "docs/superpowers/specs/2026-08-15-ingest-observability-design.md",
    ],
}

OURS = [
    "discovery.py", "qualification.py", "career_discovery.py",
    "employer_research.py", "app.py", "tools/kaizen_check.py",
]

def read(path, limit=9000):
    try:
        data = path.read_text(errors="replace")
        return data[:limit] + (
            f"\n...[TRUNCATED, {len(data)} total characters]..."
            if len(data) > limit else ""
        )
    except Exception as exc:
        return f"[READ ERROR: {exc}]"

def summarize(path):
    data = read(path, 50000)
    lines = data.splitlines()
    patterns = re.compile(
        r"^\s*(async\s+)?(def|class|func)\s+|"
        r"retry|backoff|timeout|rate.?limit|pagination|dedup|"
        r"normalize|salary|compensation|location|remote|"
        r"health|stale|yield|coverage|concurr|"
        r"greenhouse|lever|ashby|workday|smartrecruiters",
        re.I,
    )
    hits = [(i + 1, line[:220]) for i, line in enumerate(lines)
            if patterns.search(line)]
    return "\n".join(f"{n}: {line}" for n, line in hits[:85])

def main():
    if not REF.exists():
        raise SystemExit(f"Reference directory missing: {REF}")

    report = []
    report.append("TARGETED ENGINEERING DECISION REVIEW")
    report.append("=" * 72)
    report.append(f"Project: {ROOT}")
    report.append(f"References: {REF}")

    for repo, files in TARGETS.items():
        base = REF / repo
        report.extend(["", "=" * 72, f"REFERENCE: {repo}", "=" * 72])
        if not base.exists():
            report.append(f"MISSING REPOSITORY: {base}")
            continue

        for rel in files:
            path = base / rel
            report.extend(["", f"--- {rel} ---"])
            if not path.exists():
                report.append("[FILE NOT PRESENT]")
                continue

            if rel in ("LICENSE", "go.mod", "pyproject.toml",
                       "requirements.txt"):
                report.append(read(path, 3500))
            else:
                report.append("[IMPLEMENTATION SIGNALS]")
                report.append(summarize(path))
                report.append("[SOURCE EXCERPT]")
                report.append(read(path, 6500))

    report.extend(["", "=" * 72, "OUR APPLICATION", "=" * 72])
    for rel in OURS:
        path = ROOT / rel
        report.extend(["", f"--- {rel} ---"])
        if not path.exists():
            report.append("[FILE NOT PRESENT]")
            continue
        report.append("[FUNCTIONS / IMPLEMENTATION SIGNALS]")
        report.append(summarize(path))
        if rel != "app.py":
            report.append("[SOURCE EXCERPT]")
            report.append(read(path, 7000))
        else:
            report.append("[ROUTES / PIPELINE REFERENCES]")
            lines = read(path, 100000).splitlines()
            hits = [(i + 1, line[:220]) for i, line in enumerate(lines)
                    if re.search(
                        r"@app\.route|def .*job|def .*discover|"
                        r"def .*research|def .*verify|CONFIGS|qualification|"
                        r"discovery|regional-employers",
                        line, re.I
                    )]
            report.extend(f"{n}: {line}" for n, line in hits[:150])

    OUT.write_text("\n".join(report), encoding="utf-8")
    print(f"FULL REVIEW SAVED: {OUT}")
    print(f"TOTAL CHARACTERS: {OUT.stat().st_size}")

    content = OUT.read_text(encoding="utf-8")
    print("\nDECISION REVIEW EXTRACT")
    print("=" * 72)
    print(content[:22000])
    if len(content) > 22000:
        print("\n[Remaining detail saved in the full report.]")

if __name__ == "__main__":
    main()
