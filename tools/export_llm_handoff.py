from pathlib import Path
from datetime import datetime
import subprocess
import re

ROOT = Path.cwd()
OUT = ROOT / "LLM_HANDOFF.txt"

EXTENSIONS = {
    ".py", ".html", ".jinja", ".jinja2", ".js", ".css",
    ".sh", ".md", ".txt", ".toml", ".ini", ".cfg",
    ".yaml", ".yml", ".xml"
}
SPECIAL_FILES = {
    "requirements.txt", "Pipfile", "package.json",
    "pyproject.toml", "README", "README.md"
}
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "backups",
    "node_modules", ".pytest_cache", ".mypy_cache",
    "instance", "uploads", "data", "logs"
}
EXCLUDED_FILES = {
    "LLM_HANDOFF.txt",
    "LLM_HANDOFF_2026-11-08.txt",
    "next_fix_audit.txt",
}
BACKUP_NAME = re.compile(r"(?:\.before_[^/]+|\.bak|\.backup|\.old|\.orig|~)$", re.I)

SECRET_NAME = re.compile(
    r"(^\.env|secret|credential|password|token|private.?key)",
    re.I
)
REDACTIONS = [
    (re.compile(r'(?i)(api[_-]?key|client[_-]?secret|access[_-]?token|password|secret)\s*([=:]\s*)["\'][^"\']+["\']'),
     r'\1\2"[REDACTED]"'),
    (re.compile(r'(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._\-]+'),
     r'\1[REDACTED]'),
]


def redact(text):
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text

def run(command):
    try:
        return subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True,
            timeout=15
        ).stdout.strip()
    except Exception as exc:
        return f"Unavailable: {exc}"

files = []
for path in ROOT.rglob("*"):
    if not path.is_file() or path.name in EXCLUDED_FILES or BACKUP_NAME.search(path.name):
        continue
    rel = path.relative_to(ROOT)
    if any(part in EXCLUDED_DIRS for part in rel.parts):
        continue
    if SECRET_NAME.search(path.name):
        continue
    if path.suffix.lower() not in EXTENSIONS and path.name not in SPECIAL_FILES:
        continue
    if path.stat().st_size > 500_000:
        continue
    files.append(path)

files.sort(key=lambda p: (str(p.parent), p.name))

with OUT.open("w", encoding="utf-8") as f:
    f.write("MIDWEST HR JOB HUNTER: TECHNICAL HANDOFF\n")
    f.write("Generated: " + datetime.now().isoformat(timespec="seconds") + "\n")
    f.write("Project directory: " + str(ROOT) + "\n")
    f.write("\n" + "=" * 78 + "\n")
    f.write("CURRENT AUTHORITATIVE PROJECT DOCUMENTS\n")
    f.write("=" * 78 + "\n")
    for doc_name in ("PROJECT_OBJECTIVES.md", "CLAUDE.md"):
        doc_path = ROOT / doc_name
        f.write("\\n\\n" + "=" * 78 + "\\n")
        f.write("AUTHORITATIVE DOCUMENT: " + doc_name + "\\n")
        f.write("=" * 78 + "\\n")
        f.write(doc_path.read_text(encoding="utf-8"))


    f.write("\n\n" + "=" * 78 + "\n")
    f.write("CURRENT PROJECT TREE\n")
    f.write("=" * 78 + "\n")
    for p in files:
        f.write(str(p.relative_to(ROOT)) + "\n")

    f.write("\n\n" + "=" * 78 + "\n")
    f.write("GIT STATUS\n")
    f.write("=" * 78 + "\n")
    f.write(run(["git", "status", "--short"]) or "No changes reported, or Git unavailable.")
    f.write("\n\nRECENT COMMITS\n")
    f.write(run(["git", "log", "-5", "--oneline"]) or "Git history unavailable.")

    f.write("\n\n" + "=" * 78 + "\n")
    f.write("CURRENT SOURCE CODE AND PROJECT FILES\n")
    f.write("=" * 78 + "\n")

    for path in files:
        rel = path.relative_to(ROOT)
        try:
            content = path.read_text(encoding="utf-8")
        except Exception:
            continue
        f.write("\n\n" + "#" * 78 + "\n")
        f.write("FILE: " + str(rel) + "\n")
        f.write("#" * 78 + "\n\n")
        f.write(redact(content))
        if not content.endswith("\n"):
            f.write("\n")

    f.write("\n\n" + "=" * 78 + "\n")
    f.write("END OF HANDOFF\n")
    f.write("=" * 78 + "\n")
    f.write(
        "Review the current code before proposing changes. Identify bugs, "
        "duplicated logic, performance bottlenecks, security issues, "
        "accessibility problems, and opportunities to simplify architecture. "
        "Prioritize measurable improvements and provide safe, testable patches. "
        "Do not rewrite working features without demonstrating a concrete benefit.\n"
    )

print("HANDOFF CREATED:", OUT.name)
print("SOURCE FILES INCLUDED:", len(files))
print("FILE SIZE:", f"{OUT.stat().st_size:,}", "bytes")
print("LOCATION:", OUT)
print("NOTE: Databases, backups, caches, virtual environments, and secret-named files were excluded.")
