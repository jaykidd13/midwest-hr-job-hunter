import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import employer_research


class WorkdayDetectionTests(unittest.TestCase):
    def test_myworkdayjobs_url_extracts_tenant_data_center_and_site(self):
        result = employer_research.identify_ats(
            "https://acme.wd5.myworkdayjobs.com/en-US/External"
        )
        self.assertEqual(result["platform"], "Workday")
        self.assertEqual(result["token"], "acme")
        self.assertEqual(result["tenant"], "acme")
        self.assertEqual(result["data_center"], "wd5")
        self.assertEqual(result["site"], "External")
        self.assertEqual(result["locale"], "en-US")

    def test_myworkdaysite_recruiting_url_extracts_identifiers(self):
        result = employer_research.identify_ats(
            "https://wd3.myworkdaysite.com/recruiting/Example/External"
        )
        self.assertEqual(result["platform"], "Workday")
        self.assertEqual(result["tenant"], "Example")
        self.assertEqual(result["data_center"], "wd3")
        self.assertEqual(result["site"], "External")

    def test_workday_root_without_site_is_not_verified_as_detected(self):
        self.assertIsNone(
            employer_research.identify_ats(
                "https://acme.wd5.myworkdayjobs.com/"
            )
        )

    def test_lookalike_domain_is_not_identified_as_workday(self):
        self.assertIsNone(
            employer_research.identify_ats(
                "https://acme.wd5.myworkdayjobs.com.attacker.example/en-US/External"
            )
        )

    def test_career_page_research_preserves_workday_identifiers(self):
        class FakeHeaders:
            def get(self, key, default=""):
                return "text/html" if key == "Content-Type" else default

        class FakeResponse:
            headers = FakeHeaders()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://employer.example/careers"

            def read(self, limit):
                return (
                    b'<a href="https://acme.wd5.myworkdayjobs.com/'
                    b'en-US/External">Careers</a>'
                )

        with patch.object(employer_research, "urlopen", return_value=FakeResponse()):
            result = employer_research.research_career_page(
                "https://employer.example/careers"
            )

        self.assertTrue(result["success"])
        self.assertTrue(result["ats_found"])
        self.assertEqual(result["platform"], "Workday")
        self.assertEqual(result["tenant"], "acme")
        self.assertEqual(result["data_center"], "wd5")
        self.assertEqual(result["site"], "External")
        self.assertEqual(result["locale"], "en-US")


    def test_career_page_research_detects_workday_url_embedded_in_script(self):
        class FakeHeaders:
            def get(self, key, default=""):
                return "text/html" if key == "Content-Type" else default

        class FakeResponse:
            headers = FakeHeaders()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://employer.example/careers"

            def read(self, limit):
                return (
                    b'<script>window.jobs = '
                    b'"https://acme.wd5.myworkdayjobs.com/en-US/External";</script>'
                )

        with patch.object(employer_research, "urlopen", return_value=FakeResponse()):
            result = employer_research.research_career_page(
                "https://employer.example/careers"
            )

        self.assertTrue(result["ats_found"])
        self.assertEqual(result["platform"], "Workday")
        self.assertEqual(result["tenant"], "acme")
        self.assertEqual(result["data_center"], "wd5")
        self.assertEqual(result["site"], "External")


    def test_ats_identification_rejects_http_and_embedded_credentials(self):
        self.assertIsNone(
            employer_research.identify_ats(
                "http://boards.greenhouse.io/acme"
            )
        )
        self.assertIsNone(
            employer_research.identify_ats(
                "https://user@boards.greenhouse.io/acme"
            )
        )

    def test_career_page_research_rejects_http_without_network_access(self):
        with patch.object(employer_research, "urlopen") as opener:
            result = employer_research.research_career_page(
                "http://employer.example/careers"
            )
        self.assertFalse(result["success"])
        self.assertFalse(result["ats_found"])
        self.assertIn("HTTPS", result["message"])
        opener.assert_not_called()


    def test_paycor_and_adp_career_boards_are_identified_without_feed_claims(self):
        paycor = employer_research.identify_ats(
            "https://recruitingbypaycor.com/career/CareerHome.action?clientId=8a7883c694d8dc7001951acee3b0215e"
        )
        self.assertEqual(paycor["platform"], "Paycor")
        self.assertEqual(paycor["token"], "8a7883c694d8dc7001951acee3b0215e")

        adp = employer_research.identify_ats(
            "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?ccId=9200952460260_2&cid=cdd81bde-c04d-4821-8470-4bfe169d4493&lang=en_US"
        )
        self.assertEqual(adp["platform"], "ADP Workforce Now")
        self.assertEqual(adp["token"], "cdd81bde-c04d-4821-8470-4bfe169d4493")



    def test_regional_ats_hosts_are_identified_without_invented_tokens(self):
        cases = [
            ("https://careers-emcorgroup.icims.com/jobs/search?hashed=-625856116", "iCIMS"),
            ("https://franklin-electric.pinpointhq.com/franklin-electric", "Pinpoint"),
            ("https://do-it-best-careers.careerplug.com/jobs", "CareerPlug"),
            ("https://trelleborg-intranet.onecruiter.com/jobs", "OneRecruiter"),
            ("https://trelleborg.onecruiter.com/jobs/316476-warehouse-associate", "OneRecruiter"),
        ]
        for url, expected_platform in cases:
            with self.subTest(url=url):
                result = employer_research.identify_ats(url)
                self.assertIsNotNone(result)
                self.assertEqual(result["platform"], expected_platform)
                self.assertEqual(result["token"], "")
                self.assertEqual(result["url"], url)

    def test_career_page_research_detects_new_regional_ats_links(self):
        cases = [
            ("https://careers-emcorgroup.icims.com/jobs/search?hashed=-625856116", "iCIMS"),
            ("https://franklin-electric.pinpointhq.com/franklin-electric", "Pinpoint"),
            ("https://do-it-best-careers.careerplug.com/jobs", "CareerPlug"),
            ("https://trelleborg-intranet.onecruiter.com/jobs", "OneRecruiter"),
        ]
        class FakeHeaders:
            def get(self, key, default=""):
                return "text/html" if key == "Content-Type" else default

        for ats_url, expected_platform in cases:
            class FakeResponse:
                headers = FakeHeaders()

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def geturl(self):
                    return "https://employer.example/careers"

                def read(self, limit):
                    return f'<a href="{ats_url}">Careers</a>'.encode()

            with self.subTest(url=ats_url):
                with patch.object(employer_research, "urlopen", return_value=FakeResponse()):
                    result = employer_research.research_career_page(
                        "https://employer.example/careers"
                    )
                self.assertTrue(result["success"])
                self.assertTrue(result["ats_found"])
                self.assertEqual(result["platform"], expected_platform)
                self.assertEqual(result["token"], "")
                self.assertEqual(result["ats_url"], ats_url)

if __name__ == "__main__":
    unittest.main(verbosity=2)
