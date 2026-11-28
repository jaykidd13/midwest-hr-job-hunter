import unittest

import app


class RelocationConfidenceGateTests(unittest.TestCase):
    def priority(self, **overrides):
        job = {
            "location": "Austin, TX",
            "work_location": "",
            "relocation_status": "confirmed",
            "relocation_scope": "job_specific",
            "relocation_evidence_url": "https://employer.example/jobs/123",
            "relocation_evidence_confidence": "low",
            "visa_sponsorship_status": "unknown",
            "visa_sponsorship_scope": "unknown",
            "visa_evidence_url": "",
            "visa_evidence_confidence": "unknown",
        }
        job.update(overrides)
        return app.location_priority(job)

    def test_low_confidence_confirmation_remains_on_hold(self):
        rank, label = self.priority(relocation_evidence_confidence="low")
        self.assertEqual(rank, 13, "REGRESSION:relocation-confidence-gate")
        self.assertIn("Hold:", label, "REGRESSION:relocation-confidence-gate")

    def test_unknown_confidence_confirmation_remains_on_hold(self):
        rank, label = self.priority(relocation_evidence_confidence="unknown")
        self.assertEqual(rank, 13, "REGRESSION:relocation-confidence-gate")
        self.assertIn("Hold:", label, "REGRESSION:relocation-confidence-gate")

    def test_medium_and_high_confidence_confirmations_qualify(self):
        for confidence in ("medium", "high"):
            with self.subTest(confidence=confidence):
                rank, label = self.priority(
                    relocation_evidence_confidence=confidence
                )
                self.assertEqual(
                    rank, 11, "REGRESSION:relocation-confidence-gate"
                )
                self.assertIn(
                    "job-specific", label,
                    "REGRESSION:relocation-confidence-gate",
                )

    def test_low_confidence_denial_does_not_exclude_the_job(self):
        rank, label = self.priority(
            relocation_status="denied",
            relocation_evidence_confidence="low",
        )
        self.assertEqual(rank, 13, "REGRESSION:relocation-confidence-gate")
        self.assertIn("Hold:", label, "REGRESSION:relocation-confidence-gate")
        self.assertNotIn(
            "Exclude:", label, "REGRESSION:relocation-confidence-gate"
        )

    def test_low_confidence_visa_evidence_does_not_qualify_international_role(self):
        rank, label = self.priority(
            location="Toronto, Canada",
            relocation_status="unknown",
            relocation_scope="unknown",
            relocation_evidence_url="",
            visa_sponsorship_status="confirmed",
            visa_sponsorship_scope="job_specific",
            visa_evidence_url="https://employer.example/jobs/456",
            visa_evidence_confidence="low",
        )
        self.assertEqual(rank, 13, "REGRESSION:relocation-confidence-gate")
        self.assertIn("Hold:", label, "REGRESSION:relocation-confidence-gate")


if __name__ == "__main__":
    unittest.main(verbosity=2)
