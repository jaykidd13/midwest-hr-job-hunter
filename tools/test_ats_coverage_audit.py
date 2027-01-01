import unittest

from tools.ats_coverage_audit import (
    REUSE_CANDIDATES,
    SUPPORTED_PLATFORMS,
    build_report,
)


class AtsCoverageAuditTests(unittest.TestCase):
    def test_current_connectors_are_explicit_and_include_existing_phenom_workday(self):
        self.assertEqual(
            SUPPORTED_PLATFORMS,
            {"greenhouse", "lever", "ashby", "smartrecruiters",
             "workable", "phenom", "workday"},
        )

    def test_report_counts_only_active_boards_and_flags_unknown_platforms(self):
        report = build_report([
            {"platform": "workday", "active": True},
            {"platform": "workday", "active": True},
            {"platform": "isolved", "active": True},
            {"platform": "lever", "active": False},
            {"platform": "unknown", "active": True},
        ])
        self.assertEqual(report["active_board_count"], 4)
        self.assertEqual(report["configured_board_counts"]["workday"], 2)
        self.assertEqual(report["unsupported_configured"], ["isolved", "unknown"])
        self.assertEqual(report["configured_platforms"], ["isolved", "unknown", "workday"])

    def test_reuse_candidates_do_not_claim_unverified_feed_availability(self):
        report = build_report([])
        self.assertIn("isolved", report["reuse_candidates_not_yet_implemented"])
        self.assertIn("oracle", report["reuse_candidates_not_yet_implemented"])
        self.assertTrue(REUSE_CANDIDATES.isdisjoint(SUPPORTED_PLATFORMS))


if __name__ == "__main__":
    unittest.main(verbosity=2)
