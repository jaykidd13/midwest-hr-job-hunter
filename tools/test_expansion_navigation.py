import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ExpansionNavigationTests(unittest.TestCase):
    def test_dashboard_navigation_links_to_expansion_pipeline(self):
        source = (ROOT / "templates/index.html").read_text(encoding="utf-8")
        self.assertIn('href="/expansion-intelligence"', source, "EXPANSION_NAV_DASHBOARD_MISSING")

    def test_employer_research_navigation_links_to_expansion_pipeline(self):
        source = (ROOT / "templates/regional_employers.html").read_text(encoding="utf-8")
        self.assertIn('href="/expansion-intelligence"', source, "EXPANSION_NAV_EMPLOYERS_MISSING")

    def test_hr_resources_navigation_links_to_expansion_pipeline(self):
        source = (ROOT / "templates/hr_resources.html").read_text(encoding="utf-8")
        self.assertIn('href="/expansion-intelligence"', source, "EXPANSION_NAV_RESOURCES_MISSING")

    def test_resume_navigation_links_to_expansion_pipeline(self):
        source = (ROOT / "templates/resumes.html").read_text(encoding="utf-8")
        self.assertIn('href="/expansion-intelligence"', source, "EXPANSION_NAV_RESUMES_MISSING")

    def test_job_detail_navigation_links_to_expansion_pipeline(self):
        source = (ROOT / "templates/detail.html").read_text(encoding="utf-8")
        self.assertIn('href="/expansion-intelligence"', source, "EXPANSION_NAV_DETAIL_MISSING")


if __name__ == "__main__":
    unittest.main()
