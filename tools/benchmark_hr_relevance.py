"""Run the local synthetic HR role-relevance benchmark.

Usage: python tools/benchmark_hr_relevance.py
"""

import json
from pathlib import Path

from hr_relevance_benchmark import evaluate_corpus


ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tools" / "fixtures" / "hr_relevance_corpus.json"


def main():
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    report = evaluate_corpus(corpus["cases"])
    report["corpus_schema_version"] = corpus["schema_version"]
    report["corpus_description"] = corpus["description"]
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
