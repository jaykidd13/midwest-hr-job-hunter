"""Deterministic evaluation helpers for the synthetic HR relevance corpus."""

from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from discovery import is_relevant_job


def evaluate_corpus(cases, classifier=is_relevant_job):
    """Evaluate role-family relevance without mixing in candidate fit or freshness."""
    confusion = {"true_positive": 0, "false_positive": 0,
                 "true_negative": 0, "false_negative": 0}
    errors = []
    family = defaultdict(lambda: {
        "total": 0, "expected_relevant": 0, "predicted_relevant": 0,
        "false_positive": 0, "false_negative": 0,
    })

    for case in cases:
        expected = bool(case["expected_relevant"])
        predicted = bool(classifier({
            "title": case.get("title", ""),
            "description": case.get("description", ""),
        }))
        bucket = family[case["role_family"]]
        bucket["total"] += 1
        bucket["expected_relevant"] += int(expected)
        bucket["predicted_relevant"] += int(predicted)

        if expected and predicted:
            confusion["true_positive"] += 1
        elif not expected and predicted:
            confusion["false_positive"] += 1
            bucket["false_positive"] += 1
            errors.append(_error(case, predicted))
        elif not expected and not predicted:
            confusion["true_negative"] += 1
        else:
            confusion["false_negative"] += 1
            bucket["false_negative"] += 1
            errors.append(_error(case, predicted))

    tp = confusion["true_positive"]
    fp = confusion["false_positive"]
    tn = confusion["true_negative"]
    fn = confusion["false_negative"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    total = tp + fp + tn + fn

    return {
        "case_count": total,
        "confusion": confusion,
        "metrics": {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "accuracy": round((tp + tn) / total, 4) if total else 0.0,
        },
        "by_role_family": {
            key: family[key] for key in sorted(family)
        },
        "misclassifications": errors,
    }


def _error(case, predicted):
    return {
        "id": case["id"],
        "title": case["title"],
        "role_family": case["role_family"],
        "expected_relevant": bool(case["expected_relevant"]),
        "predicted_relevant": predicted,
        "rationale": case["rationale"],
    }
