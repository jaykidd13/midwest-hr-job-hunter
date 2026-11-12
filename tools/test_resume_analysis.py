import unittest

from resume_analysis import analyze_resume_text


class ResumeAnalysisTests(unittest.TestCase):
    def test_detects_sections_keywords_and_quantified_bullets(self):
        text = """
        PROFESSIONAL SUMMARY
        Human Resources professional.
        PROFESSIONAL EXPERIENCE
        • Reduced time to hire by 25%.
        • Managed employee relations and recruiting.
        EDUCATION
        B.S. Social Science
        TECHNICAL SKILLS
        HRIS, FMLA, ADA, benefits administration.
        """
        result = analyze_resume_text(text)
        self.assertTrue(result["sections"]["summary"])
        self.assertTrue(result["sections"]["experience"])
        self.assertTrue(result["sections"]["education"])
        self.assertTrue(result["sections"]["skills"])
        self.assertEqual(result["metrics"]["bullet_count"], 2)
        self.assertEqual(result["metrics"]["quantified_bullets"], 1)
        self.assertTrue(result["keyword_coverage"]["Employee relations"]["present"])
        self.assertTrue(result["keyword_coverage"]["Recruiting"]["present"])

    def test_flags_repeated_header_and_record_volume_claim(self):
        text = """
        JANE SAMPLE | HUMAN RESOURCES
        JANE SAMPLE, SHRM-CP
        PROFESSIONAL SUMMARY
        Human Resources professional.
        PROFESSIONAL EXPERIENCE
        • Processed 300 employee record changes.
        EDUCATION
        B.A. Business
        TECHNICAL SKILLS
        Excel and HRIS.
        """
        result = analyze_resume_text(text)
        titles = {finding["title"] for finding in result["findings"]}
        self.assertIn("Possible repeated name or header", titles)
        self.assertIn("Verify employee-record volume metric", titles)
        self.assertEqual(result["status"], "review")

    def test_empty_text_returns_actionable_error(self):
        result = analyze_resume_text("  ")
        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(result["metrics"]["word_count"], 0)
        self.assertEqual(result["findings"][0]["severity"], "error")

    def test_does_not_claim_ats_score(self):
        result = analyze_resume_text("PROFESSIONAL SUMMARY\nHR professional.")
        self.assertNotIn("ats_score", result)
        self.assertTrue(any("does not predict ATS" in item for item in result["limitations"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
