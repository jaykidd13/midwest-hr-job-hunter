import io
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import career_discovery


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, body):
        self.body = body.encode("utf-8")
        self.headers = {"Content-Type": "text/html"}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.body[:size] if size >= 0 else self.body

    def geturl(self):
        return "https://html.duckduckgo.com/html/"


class EmployerResearchEnhancementTests(unittest.TestCase):
    def test_multi_query_discovery_retries_and_ranks_candidates(self):
        source = (ROOT / "career_discovery.py").read_text(encoding="utf-8")
        self.assertIn(
            "CAREER_DISCOVERY_MULTI_QUERY_V2",
            source,
            "CAREER_DISCOVERY_MULTI_QUERY_MISSING",
        )

        empty = "<html><body>No matching results</body></html>"
        results = (
            '<html><body><a class="result__a" '
            'href="https://careers.acmemanufacturing.com/jobs">'
            'Acme Manufacturing Careers</a></body></html>'
        )
        with patch.object(
            career_discovery,
            "urlopen",
            side_effect=[FakeResponse(empty), FakeResponse(results)],
        ) as mocked:
            result = career_discovery.discover_career_page("Acme Manufacturing")

        self.assertTrue(result["success"])
        self.assertTrue(result["found"])
        self.assertEqual(
            result["url"], "https://careers.acmemanufacturing.com/jobs"
        )
        self.assertGreaterEqual(result["match_score"], 8)
        self.assertEqual(mocked.call_count, 2)
        first_query = parse_qs(urlparse(mocked.call_args_list[0].args[0].full_url).query)["q"][0]
        second_query = parse_qs(urlparse(mocked.call_args_list[1].args[0].full_url).query)["q"][0]
        self.assertNotEqual(first_query, second_query)
        self.assertIn("Official ownership still requires verification", result["message"])

    def test_career_discovery_retries_after_three_days(self):
        now = datetime.now()
        recent = (now - timedelta(days=2)).isoformat(timespec="seconds")
        old = (now - timedelta(days=4)).isoformat(timespec="seconds")
        self.assertFalse(career_discovery.career_discovery_due(recent))
        self.assertTrue(career_discovery.career_discovery_due(old), "CAREER_DISCOVERY_MULTI_QUERY_MISSING")

    def test_regional_employer_filters_priorities_and_timestamps(self):
        template = (ROOT / "templates" / "regional_employers.html").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'name="region_name"',
            template,
            "REGIONAL_EMPLOYER_RESEARCH_UI_MISSING",
        )
        self.assertIn('data-region="{{ target.region }}"', template)
        self.assertIn('"West Michigan": 0', template)
        self.assertIn('"Northwest Ohio": 6', template)
        self.assertIn("America/Detroit", template)
        self.assertIn("Intl.RelativeTimeFormat", template)
        self.assertIn("local-timestamp", template)


if __name__ == "__main__":
    unittest.main()
