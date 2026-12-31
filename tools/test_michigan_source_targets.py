import json
import unittest
from pathlib import Path


class MichiganSourceTargetTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.targets = json.loads(
            Path("regional_employer_targets.json").read_text()
        )["targets"]
        cls.boards_bytes = Path("job_boards.json").read_bytes()

    def test_nine_verified_michigan_employers_are_in_target_list(self):
        names = {x["company"] for x in self.targets}
        expected = {
            "Ford Motor Company",
            "General Motors",
            "Henry Ford Health",
            "Corewell Health",
            "Trinity Health Michigan",
            "University of Michigan",
            "MyMichigan Health",
            "Planned Parenthood of Michigan",
            "DISHER",
        }
        self.assertTrue(expected.issubset(names))

    def test_michigan_targets_have_valid_status_and_geography(self):
        targets = [x for x in self.targets if x.get("state") == "MI"]
        self.assertGreaterEqual(len(targets), 9)
        for target in targets:
            self.assertEqual(target["group"], "regional_150_mile")
            self.assertTrue(target["career_url"].startswith("https://"))
            status = target["status"]
            self.assertIn(
                status,
                {"careers_page_found", "ats_identified", "feed_verified"}
            )
            feed_url = target.get("public_feed_url", "") or ""
            if status == "feed_verified":
                self.assertTrue(
                    feed_url,
                    f"{target.get('company')} is feed_verified but has no public_feed_url",
                )
            else:
                self.assertEqual(
                    feed_url,
                    "",
                    f"{target.get('company')} has a public_feed_url but is not feed_verified",
                )

    def test_unverified_feeds_are_not_marked_feed_verified(self):
        targets = [x for x in self.targets if x.get("state") == "MI"]
        for target in targets:
            if target.get("status") == "feed_verified":
                self.assertTrue(
                    target.get("ats_platform"),
                    f"{target.get('company')} is feed_verified but has no ats_platform",
                )
                self.assertTrue(
                    target.get("career_url"),
                    f"{target.get('company')} is feed_verified but has no career_url",
                )
                self.assertTrue(
                    target.get("public_feed_url"),
                    f"{target.get('company')} is feed_verified but has no public_feed_url",
                )


    def test_new_michigan_workday_employer_candidates_are_not_feed_verified(self):
        by_name = {x["company"]: x for x in self.targets}
        expected = {
            "Challenge Manufacturing": (
                "challenge-mfg.wd503.myworkdayjobs.com",
                "challenge-mfg",
                "challenge-mfg_careers",
            ),
            "Nidec": (
                "nidec.wd1.myworkdayjobs.com",
                "nidec",
                "Nidec",
            ),
            "IDEX Corporation": (
                "idexcorp.wd5.myworkdayjobs.com",
                "idexcorp",
                "IDEX_Careers",
            ),
            "Menasha Corporation": (
                "menasha.wd12.myworkdayjobs.com",
                "menasha",
                "MenashaCorp",
            ),
        }
        for name, (host, tenant, site) in expected.items():
            with self.subTest(company=name):
                target = by_name[name]
                self.assertEqual(target["state"], "MI")
                self.assertEqual(target["group"], "regional_150_mile")
                self.assertEqual(target["status"], "ats_identified")
                self.assertEqual(target["ats_platform"], "Workday")
                self.assertEqual(target["ats_host"], host)
                self.assertEqual(target["ats_tenant"], tenant)
                self.assertEqual(target["ats_site"], site)
                self.assertTrue(target["evidence_posting_url"].startswith("https://"))
                self.assertEqual(target["public_feed_url"], "")
                self.assertEqual(target["career_discovery_checked_at"], "2026-12-14")

    def test_new_lansing_and_ann_arbor_employers_are_present(self):
        by_name = {x["company"]: x for x in self.targets}
        expected = {
            "Auto-Owners Insurance Group",
            "MSU Federal Credit Union",
            "Delta Dental of Michigan",
            "Domino's",
            "Toyota Motor North America Research and Development",
            "Hyundai America Technical Center",
            "Terumo Cardiovascular",
        }
        self.assertTrue(expected.issubset(by_name))
        for name in expected:
            target = by_name[name]
            self.assertEqual(target["state"], "MI")
            self.assertEqual(target["status"], "careers_page_found")
            self.assertTrue(target["career_url"].startswith("https://"))
            self.assertEqual(target.get("public_feed_url", ""), "")


    def test_second_wave_michigan_employers_are_present(self):
        by_name = {x["company"]: x for x in self.targets}
        expected = {
            "Dauch Corporation",
            "BISSELL",
            "Stryker",
            "Haworth",
            "Dow",
            "DENSO",
            "Detroit Thermal Systems",
        }
        self.assertTrue(expected.issubset(by_name))
        for name in expected:
            target = by_name[name]
            self.assertEqual(target["state"], "MI")
            self.assertTrue(target["career_url"].startswith("https://"))
            self.assertIn(target["status"], {"careers_page_found", "ats_identified"})
            self.assertEqual(target.get("public_feed_url", ""), "")
        self.assertEqual(by_name["DENSO"]["ats_platform"], "Oracle HCM")
        self.assertEqual(by_name["Detroit Thermal Systems"]["ats_platform"], "HiringThing")


    def test_employer_location_records_are_unique_and_dana_sites_are_distinct(self):
        keys = [
            (
                x["company"].strip().casefold(),
                x["state"].strip().upper(),
                x["city"].strip().casefold(),
            )
            for x in self.targets
        ]
        self.assertEqual(len(keys), len(set(keys)))
        dana = [x for x in self.targets if x["company"] == "Dana Incorporated"]
        self.assertEqual(len(dana), 2)
        self.assertEqual(
            {(x["state"], x["city"]) for x in dana},
            {("IN", "Fort Wayne"), ("OH", "Toledo")},
        )
        self.assertTrue(all(x["career_url"] == "https://jobs.dana.com/" for x in dana))

    def test_latest_multistate_employer_expansion_targets_are_present(self):
        expected = {
            ("Whirlpool Corporation", "MI", "Benton Harbor and St. Joseph"),
            ("Honda Development and Manufacturing of America", "OH", "Marysville"),
            ("Owens Corning", "OH", "Vandalia"),
            ("General Motors", "IN", "Marion"),
            ("Allison Transmission", "IN", "Indianapolis"),
            ("Ford Motor Company", "IL", "Chicago"),
            ("Caterpillar", "IL", "Mapleton and Peoria"),
            ("Regal Rexnord", "WI", "Milwaukee"),
            ("Oshkosh Corporation", "WI", "Oshkosh"),
        }
        actual = {(x["company"], x["state"], x["city"]) for x in self.targets}
        self.assertTrue(expected.issubset(actual))
        by_key = {(x["company"], x["state"], x["city"]): x for x in self.targets}
        for key in expected:
            target = by_key[key]
            self.assertTrue(target["career_url"].startswith("https://"))
            self.assertIn(target["status"], {"careers_page_found", "ats_identified"})
            self.assertEqual(target.get("public_feed_url", ""), "")



    def test_chicagoland_employer_career_pages_are_verified_without_feed_activation(self):
        targets = [x for x in self.targets if x.get("group") == "chicagoland"]
        expected = {
            "Abbott Laboratories", "AbbVie", "Ace Hardware", "Advocate Health",
            "Allstate", "Archer Daniels Midland", "Arthur J. Gallagher",
            "Baxter International", "CDW", "Conagra Brands", "Dover Corporation",
            "Exelon", "GE HealthCare", "Hyatt Hotels", "Illinois Tool Works",
            "Kraft Heinz", "McDonald's", "Medline", "Mondelez International",
            "Motorola Solutions", "Northern Trust", "Northwestern Medicine",
            "Northwestern University", "Rush University System", "Ulta Beauty",
            "United Airlines", "University of Chicago", "University of Illinois Chicago",
            "US Foods", "W.W. Grainger",
        }
        self.assertEqual({x["company"] for x in targets}, expected)
        for target in targets:
            with self.subTest(company=target["company"]):
                self.assertTrue(target["career_url"].startswith("https://"))
                self.assertEqual(target["status"], "careers_page_found")
                self.assertEqual(target.get("public_feed_url", ""), "")
                self.assertEqual(target["career_discovery_checked_at"], "2026-11-16")
                self.assertEqual(
                    target["career_discovery_message"],
                    "Official employer careers page verified; ATS platform and public job feed not yet verified.",
                )


    def test_verified_regional_employer_career_pages_are_not_mistaken_for_feeds(self):
        by_name = {x["company"]: x for x in self.targets}
        expected = {
            "AM General", "Beacon Health System", "Cleveland-Cliffs", "Shambaugh & Son", "Trelleborg", "Libbey",
            "Forest River", "Goshen Health", "Lippert", "MasterBrand",
            "NIBCO", "Patrick Industries", "Sullair", "THOR Industries",
            "University of Notre Dame", "BAE Systems", "Do It Best",
            "Franklin Electric", "Lincoln Financial Group",
            "Lutheran Health Network", "MedPro Group", "Sweetwater",
            "Vera Bradley", "Zimmer Biomet", "Bowling Green State University",
            "Hylant", "Marathon Petroleum", "Rudolph Libbe Group",
            "Sauder Woodworking", "The Andersons", "The University of Toledo",
        }
        self.assertTrue(expected.issubset(by_name))
        for name in expected:
            target = by_name[name]
            with self.subTest(company=name):
                self.assertEqual(target["group"], "regional_150_mile")
                self.assertTrue(target["career_url"].startswith("https://"))
                self.assertEqual(target["status"], "careers_page_found")
                self.assertEqual(target.get("public_feed_url", ""), "")
                self.assertEqual(target["career_discovery_checked_at"], "2026-11-16")
        self.assertIn("joined Parkview Health", by_name["Goshen Health"]["notes"])
        self.assertIn("Hitachi Global Air Power", by_name["Sullair"]["notes"])
        self.assertIn("iCIMS", by_name["Shambaugh & Son"]["notes"])
        self.assertIn("onecruiter.com", by_name["Trelleborg"]["career_url"].lower())
        self.assertIn("LinkedIn", by_name["Libbey"]["notes"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
