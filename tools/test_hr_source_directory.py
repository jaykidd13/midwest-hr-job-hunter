import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sources import ROLE_SEARCH_DEFINITIONS, SOURCE_CATALOG


class HrSourceDirectoryTests(unittest.TestCase):
    def test_specialty_hr_boards_are_in_visible_source_directory(self):
        sources = {item[0]: item for item in SOURCE_CATALOG}
        expected = {
            "SHRM Career Center": "jobs.shrm.org",
            "HRCI HR Jobs HQ": "hrjobs.hrci.org",
            "iHireHR": "www.ihirehr.com",
            "HR Chief Job Board": "www.hrchief.com",
        }
        for name, domain in expected.items():
            with self.subTest(source=name):
                self.assertIn(name, sources)
                self.assertEqual(urlparse(sources[name][2]).hostname, domain)

    def test_all_directory_links_are_https_and_unique(self):
        names = [item[0] for item in SOURCE_CATALOG]
        self.assertEqual(len(names), len(set(names)))
        for name, _kind, url, _category in SOURCE_CATALOG:
            with self.subTest(source=name):
                self.assertEqual(urlparse(url).scheme, "https")
                self.assertTrue(urlparse(url).hostname)

    def test_core_and_operations_searches_prioritize_professional_hr_roles(self):
        definitions = {item[0]: item[2] for item in ROLE_SEARCH_DEFINITIONS}
        self.assertIn("HR Generalist", definitions["Core HR"])
        self.assertIn("HR Specialist", definitions["Core HR"])
        self.assertIn("HR Manager", definitions["Core HR"])
        self.assertNotIn("HR Coordinator", definitions["Core HR"])
        self.assertNotIn("HR Administrator", definitions["HR Operations Leadership"])
        self.assertNotIn("Personnel Administrator", definitions["HR Operations Leadership"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
