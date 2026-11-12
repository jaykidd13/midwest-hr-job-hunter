from pathlib import Path
import ast
import re

ROOT = Path.cwd()
REF = ROOT.parent / "research" / "open_source_references"
OUT = REF / "ENGINEERING_DECISION_PACKET.txt"

PY_FILES = {
    "ats-scrapers": [
        "src/ats_scrapers/fetch.py",
        "src/ats_scrapers/models.py",
        "src/ats_scrapers/scrapers/base.py",
        "src/ats_scrapers/scrapers/greenhouse.py",
        "src/ats_scrapers/scrapers/lever.py",
        "src/ats_scrapers/scrapers/ashby.py",
        "src/ats_scrapers/scrapers/workday.py",
    ],
    "job-forager": [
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
    "our-application": [
        "discovery.py",
        "qualification.py",
        "career_discovery.py",
        "employer_research.py",
    ],
}

GO_FILES = [
    "cmd/ingest/board_health.go",
    "cmd/ingest/crawl_order.go",
    "cmd/ingest/coverage.go",
    "cmd/ingest/crawled.go",
    "cmd/harvest-boards/adapter_prober.go",
    "cmd/harvest-boards/workday_discover.go",
]

def read(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"[ERROR: {exc}]"

def python_functions(path, limit=5):
    source = read(path)
    if source.startswith("[ERROR:"):
        return source
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return f"[AST ERROR: {exc}]"

    lines = source.splitlines()
    nodes = [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    nodes.sort(key=lambda n: (n.lineno, -getattr(n, "end_lineno", n.lineno)))
    selected = []
    seen = set()

    keywords = re.compile(
        r"fetch|collect|parse|normal|dedup|location|salary|"
        r"filter|retry|request|board|job|remote|compensation|"
        r"health|crawl|coverage|stale|yield|discover|qualif",
        re.I,
    )

    for node in nodes:
        name = node.name
        if not keywords.search(name):
            continue
        key = (name, node.lineno)
        if key in seen:
            continue
        seen.add(key)
        start = node.lineno
        end = min(getattr(node, "end_lineno", start), start + 65)
        selected.append(
            f"\n[{type(node).__name__} {name}, lines {start}-{end}]\n"
            + "\n".join(lines[start - 1:end])
        )
        if len(selected) >= limit:
            break

    return "\n".join(selected) if selected else "[No matching functions found]"

def go_functions(path, limit=5):
    source = read(path)
    if source.startswith("[ERROR:"):
        return source
    lines = source.splitlines()
    matches = []
    i = 0
    while i < len(lines):
        if re.match(r"\s*func\s+", lines[i]):
            start = i
            depth = 0
            opened = False
            while i < len(lines):
                depth += lines[i].count("{") - lines[i].count("}")
                opened = opened or "{" in lines[i]
                if opened and depth <= 0:
                    break
                i += 1
            end = min(i + 1, start + 65)
            block = "\n".join(lines[start:end])
            if re.search(
                r"health|crawl|coverage|dedup|board|yield|stale|"
                r"retry|probe|discover|ingest|budget|refresh",
                block, re.I
            ):
                matches.append(
                    f"\n[lines {start+1}-{end}]\n{block}"
                )
                if len(matches) >= limit:
                    break
        i += 1
    return "\n".join(matches) if matches else "[No matching functions found]"

def main():
    report = []
    report.append("ENGINEERING DECISION PACKET")
    report.append("=" * 72)

    for repo in ("ats-scrapers", "job-forager", "freehire"):
        base = REF / repo
        report.extend(["", "=" * 72, f"LICENSE / PROJECT: {repo}", "=" * 72])
        for filename in ("LICENSE", "pyproject.toml", "go.mod"):
            path = base / filename
            if path.exists():
                report.append(f"\n--- {filename} ---")
                report.append(read(path)[:1800])

    for repo, files in PY_FILES.items():
        base = ROOT if repo == "our-application" else REF / repo
        report.extend(["", "=" * 72, f"PYTHON IMPLEMENTATIONS: {repo}", "=" * 72])
        for rel in files:
            path = base / rel
            report.append(f"\n--- {rel} ---")
            if path.exists():
                report.append(python_functions(path, limit=5))
            else:
                report.append("[FILE NOT FOUND]")

    base = REF / "freehire"
    report.extend(["", "=" * 72, "GO INGESTION IMPLEMENTATIONS", "=" * 72])
    for rel in GO_FILES:
        path = base / rel
        report.append(f"\n--- {rel} ---")
        if path.exists():
            report.append(go_functions(path, limit=4))
        else:
            report.append("[FILE NOT FOUND]")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(report), encoding="utf-8")
    print(f"DECISION PACKET: {OUT}")
    print(f"CHARACTERS: {OUT.stat().st_size}")
    print("\n".join(report)[:20000])
    if OUT.stat().st_size > 20000:
        print("\n[Additional material saved in the decision packet.]")

if __name__ == "__main__":
    main()
