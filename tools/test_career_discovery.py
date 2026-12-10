import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import career_discovery


class FakeResponse:
    def __init__(self, links=()):
        body = "".join(
            '<a class="result__a" href="' + url + '">' + title + "</a>"
            for url, title in links
        )
        self.body = ("<html><body>" + body + "</body></html>").encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.body[:size] if size >= 0 else self.body


def result(url, title):
    return (url, title)


class CareerDiscoveryQualityTests(unittest.TestCase):
    def test_runs_all_three_queries_and_reports_actual_count(self):
        pages = [FakeResponse(), FakeResponse([result(
            "https://careers.acmemanufacturing.com/jobs", "Acme Manufacturing Careers"
        )]), FakeResponse()]
        with patch.object(career_discovery, "urlopen", side_effect=pages) as opener:
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertTrue(found["found"])
        self.assertEqual(found["search_variations"], 3)
        self.assertEqual(opener.call_count, 3)
        queries = [parse_qs(urlparse(c.args[0].full_url).query)["q"][0]
                   for c in opener.call_args_list]
        self.assertEqual(len(set(queries)), 3)
        self.assertIn("Official ownership still requires verification", found["message"])

    def test_deduplicates_same_page_across_tracking_variants(self):
        pages = [
            FakeResponse([result("https://careers.acme.com/jobs?utm_source=one#open", "Acme Careers")]),
            FakeResponse([result("https://careers.acme.com/jobs?utm_source=two", "Acme Careers")]),
            FakeResponse()
        ]
        with patch.object(career_discovery, "urlopen", side_effect=pages):
            found = career_discovery.discover_career_page("Acme")
        self.assertEqual(found["candidate_count"], 1)

    def test_rejects_unrelated_lookalike_and_company_name_in_query_string(self):
        links = [
            result("https://unrelated.example/careers?company=Acme", "General Careers"),
            result("https://acme-impostor.example/about", "Unrelated Company")
        ]
        with patch.object(career_discovery, "urlopen", side_effect=[FakeResponse(links)] * 3):
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertFalse(found["found"])

    def test_blocks_job_aggregators_and_social_domains(self):
        links = [
            result("https://www.indeed.com/cmp/Acme/jobs", "Acme Careers"),
            result("https://jobs.acme.example.linkedin.com/careers", "Acme Careers"),
            result("https://facebook.com/acme/jobs", "Acme Careers"),
            result("https://careers.acme.example/jobs", "Acme Manufacturing Careers")
        ]
        with patch.object(career_discovery, "urlopen", side_effect=[FakeResponse(links)] * 3):
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertEqual(found["url"], "https://careers.acme.example/jobs")

    def test_partial_search_failure_keeps_successful_candidate(self):
        good = FakeResponse([result(
            "https://careers.acme.example/jobs", "Acme Manufacturing Careers"
        )])
        with patch.object(career_discovery, "urlopen",
                          side_effect=[OSError("temporary failure"), good, FakeResponse()]):
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertTrue(found["found"])
        self.assertIn("failed", found["message"].lower())

    def test_all_search_failures_are_reported(self):
        with patch.object(career_discovery, "urlopen", side_effect=OSError("offline")):
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertFalse(found["success"])
        self.assertFalse(found["found"])
        self.assertEqual(found["search_variations"], 3)

    def test_ranks_career_page_above_employer_homepage(self):
        links = [
            result("https://www.acmemanufacturing.com/", "Acme Manufacturing Official Website"),
            result("https://www.acmemanufacturing.com/careers", "Acme Manufacturing Careers"),
            result("https://jobs.acmemanufacturing.com/openings", "Acme Manufacturing Job Opportunities")
        ]
        with patch.object(career_discovery, "urlopen", side_effect=[FakeResponse(links)] * 3):
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertEqual(found["url"], "https://www.acmemanufacturing.com/careers")

    def test_keeps_distinct_location_paths_on_same_host(self):
        links = [
            result("https://careers.acme.com/us/jobs", "Acme Manufacturing US Careers"),
            result("https://careers.acme.com/canada/jobs", "Acme Manufacturing Canada Careers")
        ]
        with patch.object(career_discovery, "urlopen", side_effect=[FakeResponse(links)] * 3):
            found = career_discovery.discover_career_page("Acme Manufacturing")
        self.assertEqual(found["candidate_count"], 2)

    def test_ignores_legal_suffix_when_matching_employer_identity(self):
        pages = [FakeResponse([result(
            "https://careers.acme.example/jobs", "Acme Manufacturing Careers"
        )])] * 3
        with patch.object(career_discovery, "urlopen", side_effect=pages):
            found = career_discovery.discover_career_page(
                "Acme Manufacturing Corporation"
            )
        self.assertTrue(found["found"])

    def test_empty_employer_name_does_not_search(self):
        with patch.object(career_discovery, "urlopen") as opener:
            found = career_discovery.discover_career_page(" ")
        self.assertFalse(found["success"])
        opener.assert_not_called()

    def test_preserves_seven_day_retry_interval(self):
        now = datetime.now()
        recent = (now - timedelta(days=6)).isoformat(timespec="seconds")
        old = (now - timedelta(days=8)).isoformat(timespec="seconds")
        self.assertFalse(career_discovery.career_discovery_due(recent))
        self.assertTrue(career_discovery.career_discovery_due(old))
        self.assertTrue(career_discovery.career_discovery_due("not-a-date"))

    def test_search_result_is_not_marked_official_or_feed_verified(self):
        pages = [FakeResponse([result(
            "https://careers.acme.example/jobs", "Acme Careers"
        )])] * 3
        with patch.object(career_discovery, "urlopen", side_effect=pages):
            found = career_discovery.discover_career_page("Acme")
        self.assertTrue(found["found"])
        self.assertNotIn("verified", found)
        self.assertNotIn("public_feed_url", found)


if __name__ == "__main__":
    unittest.main(verbosity=2)
