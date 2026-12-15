"""Regression checks for the Michigan Workday board additions."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discovery

EXPECTED = {
    "BorgWarner": ("borgwarner", "borgwarner.wd5.myworkdayjobs.com", "BorgWarner_Careers"),
    "Stryker": ("stryker", "stryker.wd1.myworkdayjobs.com", "StrykerCareers"),
    "Stellantis": ("stellantis", "stellantis.wd3.myworkdayjobs.com", "External_Career_Site_ID01"),
    "Stoneridge": ("stoneridge", "stoneridge.wd5.myworkdayjobs.com", "Careers"),
}

class MichiganWorkdayCatalogTests(unittest.TestCase):
    def test_added_employers_have_valid_workday_configuration(self):
        boards = {b["company"]: b for b in discovery.load_boards() if b.get("company") in EXPECTED}
        self.assertEqual(set(boards), set(EXPECTED))
        for company, (tenant, host, site) in EXPECTED.items():
            with self.subTest(company=company):
                board = boards[company]
                self.assertEqual(board["platform"], "workday")
                self.assertEqual(board["tenant"], tenant)
                self.assertEqual(board["host"], host)
                self.assertEqual(board["site"], site)
                self.assertEqual(board["search_text"], "human resources")
                self.assertEqual(board["search_terms"], [\n                    "human resources Michigan", "employee relations Michigan",\n                    "talent acquisition Michigan", "recruiter Michigan",\n                    "human resources United States remote",\n                    "human resources United States",\n                ])
                self.assertEqual(discovery._workday_config(board), (host, tenant, site, "en-US"))

if __name__ == "__main__":
    unittest.main(verbosity=2)
