import unittest
from unittest.mock import patch

import discovery


class GreenhouseFeedNormalizationTests(unittest.TestCase):
    @patch("discovery.fetch_json")
    def test_uses_first_published_and_disclosed_usd_pay_range(self, fetch):
        fetch.return_value = {
            "jobs": [{
                "title": "HR Manager",
                "location": {"name": "Okemos, MI"},
                "absolute_url": "https://job-boards.greenhouse.io/ajboggs/jobs/123",
                "content": "<p>Lead human resources.</p>",
                "first_published": "2026-11-12T15:30:00Z",
                "pay_input_ranges": [{
                    "title": "Annual Salary",
                    "currency_type": "USD",
                    "min_cents": 9000000,
                    "max_cents": 10500000,
                }],
            }]
        }
        jobs = discovery.fetch_greenhouse({
            "company": "AJ Boggs/ProPower",
            "token": "ajboggs",
        })
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["posted_date"], "2026-11-12")
        self.assertEqual(jobs[0]["posted_at"], "2026-11-12T15:30:00+00:00")
        self.assertEqual(jobs[0]["salary"], "$90,000-$105,000")
        self.assertEqual(jobs[0]["location"], "Okemos, MI")
        self.assertIn("pay_transparency=true", fetch.call_args.args[0])

    @patch("discovery.fetch_json")
    def test_hourly_pay_label_is_preserved_for_salary_qualification(self, fetch):
        fetch.return_value = {
            "jobs": [{
                "title": "HR Specialist",
                "location": {},
                "absolute_url": "https://jobs.example/hr",
                "first_published": "2026-12-01",
                "pay_input_ranges": [{
                    "title": "Hourly Rate",
                    "currency_type": "USD",
                    "min_cents": 3000,
                    "max_cents": 4000,
                }],
            }]
        }
        jobs = discovery.fetch_greenhouse({"company": "Example", "token": "example"})
        self.assertEqual(jobs[0]["salary"], "$30-$40 per hour")

    @patch("discovery.fetch_json")
    def test_does_not_treat_last_updated_or_foreign_currency_as_usd_salary(self, fetch):
        fetch.return_value = {
            "jobs": [{
                "title": "HR Generalist",
                "location": {},
                "absolute_url": "https://jobs.example/hr",
                "updated_at": "2026-12-13T10:00:00Z",
                "pay_input_ranges": [{
                    "title": "Annual Salary",
                    "currency_type": "CAD",
                    "min_cents": 7000000,
                    "max_cents": 9000000,
                }],
            }]
        }
        jobs = discovery.fetch_greenhouse({"company": "Example", "token": "example"})
        self.assertEqual(jobs[0]["posted_date"], "")
        self.assertEqual(jobs[0]["posted_at"], "")
        self.assertEqual(jobs[0]["salary"], "")


if __name__ == "__main__":
    unittest.main()
