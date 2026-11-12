from pathlib import Path
import re

report = Path(
    "../research/open_source_references/ENGINEERING_REVIEW.txt"
)
if not report.exists():
    raise SystemExit("ERROR: Engineering review report not found.")

lines = report.read_text(
    encoding="utf-8", errors="replace"
).splitlines()

output = []
def emit(value=""):
    output.append(str(value))

emit("COMPACT OPEN SOURCE ENGINEERING REVIEW")
emit("=" * 55)

# Project metadata, dependency references, documentation and source inventory.
for i, line in enumerate(lines):
    if line.startswith("REFERENCE:") or line.startswith(
        "OUR APPLICATION:"
    ):
        emit("\n" + "=" * 55)
        emit(line)
        for following in lines[i + 1:i + 12]:
            if following.startswith("---") or following.startswith("="):
                break
            emit(following)

    elif line.startswith("RELEVANT SOURCE FILES:"):
        emit("\n" + line)
        for following in lines[i + 1:i + 101]:
            if following.startswith("---") or following.startswith("="):
                break
            emit(following)

# Adapter source excerpts, with implementation details preserved.
adapter_count = 0
i = 0
while i < len(lines):
    if line_starts := lines[i].startswith("--- ADAPTER SOURCE:"):
        adapter_count += 1
        emit("\n" + lines[i])
        count = 0
        i += 1
        while i < len(lines) and count < 65:
            if lines[i].startswith("---") or lines[i].startswith("="):
                break
            emit(lines[i])
            count += 1
            i += 1
        emit("[END ADAPTER EXCERPT]")
    else:
        i += 1

# Implementation keywords across the report.
emit("\n" + "=" * 55)
emit("IMPLEMENTATION SIGNALS")

patterns = re.compile(
    r"class .*?(adapter|client|crawler|scraper)|"
    r"def .*?(fetch|parse|normalize|dedup|retry|search)|"
    r"(salary|compensation|location|employment_type|"
    r"greenhouse|lever|ashby|workday|smart.?recruiters|"
    r"oracle|successfactors|icims|paycom|workable)",
    re.I,
)

matches = []
for number, line in enumerate(lines, 1):
    if patterns.search(line):
        matches.append((number, line.strip()))

for number, line in matches[:100]:
    emit(f"L{number}: {line[:220]}")

emit(f"\nADAPTER EXCERPTS FOUND: {adapter_count}")
emit(f"SIGNAL MATCHES: {len(matches)}")

result = "\n".join(output)
destination = report.with_name("ENGINEERING_REVIEW_COMPACT.txt")
destination.write_text(result, encoding="utf-8")

print(result[:24000])
print("\nFULL COMPACT REPORT:", destination)
print("TOTAL CHARACTERS:", len(result))
