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


if __name__ == "__main__":
    unittest.main(verbosity=2)
