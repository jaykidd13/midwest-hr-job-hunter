import unittest
from discovery import is_relevant_job


class DiscoveryRelevanceTests(unittest.TestCase):
    def test_explicit_hr_titles_survive_department_exclusions(self):
        cases = [
            ("HR Generalist, Production", True),
            ("Sales Recruiter", True),
            ("HR Business Partner, Logistics", True),
            ("HR Generalist, Warehouse", True),
            ("HR Warehouse Coordinator", False),
            ("HR Production Supervisor", False),
            ("Warehouse Supervisor", False),
            ("Production Manager", False),
            ("Sales Manager", False),
        ]

        for title, expected in cases:
            with self.subTest(title=title):
                actual = is_relevant_job({
                    "title": title,
                    "description": "",
                })
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
