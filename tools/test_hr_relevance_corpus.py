"""Regression tests for the synthetic HR relevance evaluation corpus."""

import json
import unittest
from pathlib import Path

from hr_relevance_benchmark import evaluate_corpus


ROOT = Path(__file__).resolve().parents[1]
CORPUS_PATH = ROOT / "tools" / "fixtures" / "hr_relevance_corpus.json"


class HRRelevanceCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        cls.cases = cls.corpus["cases"]

    def test_corpus_is_synthetic_labeled_and_has_unique_ids(self):
        self.assertEqual(self.corpus["schema_version"], 1)
        self.assertGreaterEqual(len(self.cases), 30)
        ids = [case["id"] for case in self.cases]
        self.assertEqual(len(ids), len(set(ids)))
        for case in self.cases:
            self.assertTrue(case["title"])
            self.assertTrue(case["role_family"])
            self.assertTrue(case["seniority"])
            self.assertTrue(case["function"])
            self.assertTrue(case["rationale"])
            self.assertIsInstance(case["expected_relevant"], bool)

    def test_corpus_covers_required_hr_and_non_hr_families(self):
        families = {case["role_family"] for case in self.cases}
        self.assertTrue({
            "hr_generalist", "hr_business_partner", "hr_management",
            "talent_acquisition", "hr_administration", "payroll",
            "benefits", "non_hr",
        }.issubset(families))

    def test_benchmark_is_deterministic_and_confusion_counts_reconcile(self):
        first = evaluate_corpus(self.cases)
        second = evaluate_corpus(self.cases)
        self.assertEqual(first, second)
        self.assertEqual(
            sum(first["confusion"].values()),
            first["case_count"],
        )

    def test_current_classifier_baseline_is_explicit_and_measurable(self):
        report = evaluate_corpus(self.cases)
        self.assertEqual(report["case_count"], 40)
        self.assertEqual(report["confusion"], {
            "true_positive": 25,
            "false_positive": 3,
            "true_negative": 11,
            "false_negative": 1,
        })
        self.assertGreaterEqual(report["metrics"]["precision"], 0.85)
        self.assertGreaterEqual(report["metrics"]["recall"], 0.90)
        self.assertEqual(len(report["misclassifications"]), 4)
        self.assertEqual(
            {case["id"] for case in report["misclassifications"]},
            {
                "benefits-policyholder",
                "payroll-ap",
                "project-coordinator-hr-signals",
                "leave-accommodations",
            },
        )

    def test_role_relevance_does_not_encode_candidate_salary_or_location_fit(self):
        forbidden_case_fields = {
            "salary", "salary_status", "location", "commute",
            "relocation", "resume", "candidate_fit", "posted_date",
        }
        for case in self.cases:
            self.assertTrue(forbidden_case_fields.isdisjoint(case))


if __name__ == "__main__":
    unittest.main()
