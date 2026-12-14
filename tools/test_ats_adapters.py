import io
import unittest
from urllib.error import HTTPError
from urllib.request import Request
from unittest.mock import patch

from ats_adapters import _ICIMSRedirectHandler, fetch_icims, fetch_pinpoint
from discovery import clean_html, normalize_date, fetch_board


class ATSAdapterTests(unittest.TestCase):
    def test_pinpoint_maps_public_postings_and_hides_invisible_compensation(self):
        payload = {"data": [
            {
                "id": 123, "title": "HR Generalist",
                "url": "https://franklin-electric.pinpointhq.com/en/postings/abc",
                "location": {"name": "Lansing, MI"},
                "compensation_visible": False,
                "compensation_minimum": 90000, "compensation_maximum": 110000,
                "employment_type_text": "Full-time",
                "description": "<p>Employee relations</p>",
                "first_published_at": "2026-12-01T12:00:00Z",
            },
            {
                "id": 123, "title": "Duplicate",
                "url": "https://franklin-electric.pinpointhq.com/en/postings/abc",
            },
            {
                "id": 124, "title": "Wrong tenant",
                "url": "https://other.pinpointhq.com/en/postings/def",
            },
        ]}
        with patch("discovery.fetch_json", return_value=payload) as fetch:
            jobs = fetch_pinpoint(
                {"company": "Franklin Electric", "token": "franklin-electric"},
                fetch, clean_html, normalize_date
            )
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "HR Generalist")
        self.assertEqual(jobs[0]["salary"], "")
        self.assertEqual(jobs[0]["location"], "Lansing, MI")
        self.assertEqual(jobs[0]["posted_date"], "2026-12-01")
        self.assertEqual(jobs[0]["url"], payload["data"][0]["url"])

    def test_pinpoint_normalizes_uppercase_tenant_before_fetch_and_host_check(self):
        payload = {"data": [{
            "id": "upper-1", "title": "HR Generalist",
            "url": "https://franklin-electric.pinpointhq.com/en/postings/upper-1",
        }]}
        with patch("discovery.fetch_json", return_value=payload) as fetch:
            jobs = fetch_pinpoint(
                {"company": "Franklin Electric", "token": "FRANKLIN-ELECTRIC"},
                fetch, clean_html, normalize_date
            )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(
            fetch.call_args.args[0],
            "https://franklin-electric.pinpointhq.com/postings.json"
        )
        opener = fetch.call_args.kwargs["opener"]
        handler = next(
            item for item in opener.handlers
            if isinstance(item, _ICIMSRedirectHandler)
        )
        request = Request("https://franklin-electric.pinpointhq.com/postings.json")
        with self.assertRaises(HTTPError):
            handler.redirect_request(
                request, None, 302, "Found", {},
                "https://attacker.example/collect"
            )

    def test_pinpoint_rejects_invalid_tenant_before_network_access(self):
        for tenant in ("", "../franklin", "franklin.electric", "franklin/electric"):
            with self.subTest(tenant=tenant):
                with patch("discovery.fetch_json") as fetch:
                    with self.assertRaises(ValueError):
                        fetch_pinpoint(
                            {"company": "Franklin Electric", "token": tenant},
                            fetch, clean_html, normalize_date
                        )
                fetch.assert_not_called()

    def test_icims_verification_fetches_only_page_zero_and_reports_sample_count(self):
        from discovery import verify_board_feed
        card = (
            '<li class="iCIMS_JobCardItem"><a href="/jobs/1/hr/job">'
            '<h3>HR Generalist</h3></a></li>'
        )
        with patch("ats_adapters._fetch_icims_page", return_value=card) as fetch:
            result = verify_board_feed({
                "company": "Shambaugh & Son", "platform": "icims",
                "base_url": "https://careers-emcorgroup.icims.com",
                "company_filter": "-625856116",
            })
        self.assertTrue(result["verified"])
        self.assertEqual(result["sample_count"], 1)
        self.assertNotIn("listing_count", result)
        self.assertEqual(fetch.call_count, 1)
        self.assertIn("pr=0", fetch.call_args.args[0])
        self.assertIn("hashed=-625856116", fetch.call_args.args[0])

    def test_pinpoint_only_exposes_explicitly_visible_compensation(self):
        item = {
            "id": 1, "title": "HRBP",
            "url": "https://franklin-electric.pinpointhq.com/en/postings/1",
            "compensation_visible": True,
            "compensation_minimum": 70000,
            "compensation_maximum": 90000,
            "compensation_currency": "USD",
            "compensation_frequency": "yearly",
        }
        with patch("discovery.fetch_json", return_value={"data": [item]}):
            jobs = fetch_pinpoint(
                {"company": "Franklin Electric", "token": "franklin-electric"},
                lambda url, opener=None: {"data": [item]}, clean_html, normalize_date
            )
        self.assertEqual(jobs[0]["salary"], "70,000-90,000 USD yearly")

    def test_icims_parses_listing_and_paginates_until_short_page(self):
        def card(job_id, title):
            return (
                '<li class="iCIMS_JobCardItem"><div>'
                '<span class="sr-only field-label">Job Locations</span>'
                '<span>US-MI-Lansing</span>'
                f'<a href="/jobs/{job_id}/hr-generalist/job?in_iframe=1" class="iCIMS_Anchor">'
                f'<h3>{title}</h3></a>'
                '<div class="col-xs-12 description">People operations</div>'
                '</div></li>'
            )
        # iCIMS page sizes vary by tenant; a short page can still have a next page.
        page0 = "".join(card(i, "HR Generalist") for i in range(1, 26))
        page1 = card(26, "HR Business Partner")
        with patch("ats_adapters._fetch_icims_page", side_effect=[page0, page1, ""]) as fetch:
            jobs = fetch_icims(
                {
                    "company": "Shambaugh & Son",
                    "base_url": "https://careers-emcorgroup.icims.com",
                    "company_filter": "-625856116",
                },
                clean_html, normalize_date
            )
        self.assertEqual(fetch.call_count, 3)
        self.assertTrue(all("hashed=-625856116" in call.args[0] for call in fetch.call_args_list))
        self.assertEqual(len(jobs), 26)
        self.assertEqual(jobs[0]["location"], "US-MI-Lansing")
        self.assertEqual(
            jobs[-1]["url"],
            "https://careers-emcorgroup.icims.com/jobs/26/hr-generalist/job?in_iframe=1"
        )
        self.assertEqual(jobs[-1]["salary"], "")
        self.assertEqual(jobs[-1]["posted_date"], "")

    def test_icims_parses_heading_wrapped_card_anchor(self):
        card = (
            '<li class="iCIMS_JobCardItem"><div><h3>'
            '<a href="/jobs/90210/hr-generalist/job?in_iframe=1">'
            'HR Generalist</a></h3></div></li>'
        )
        with patch("ats_adapters._fetch_icims_page", side_effect=[card, ""]):
            jobs = fetch_icims(
                {"company": "Shambaugh & Son",
                 "base_url": "https://careers-emcorgroup.icims.com",
                 "company_filter": "-625856116"},
                clean_html, normalize_date
            )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "HR Generalist")
        self.assertEqual(jobs[0]["url"],
            "https://careers-emcorgroup.icims.com/jobs/90210/hr-generalist/job?in_iframe=1")
    def test_icims_rejects_non_icims_host(self):
        with self.assertRaises(ValueError):
            fetch_icims(
                {"company": "Bad", "base_url": "https://example.com"},
                clean_html, normalize_date
            )


    def test_fetch_board_routes_pinpoint(self):
        item = {
            "id": "p1", "title": "HR Generalist",
            "url": "https://franklin-electric.pinpointhq.com/en/postings/p1",
        }
        with patch("discovery.fetch_json", return_value={"data": [item]}):
            jobs = fetch_board({
                "company": "Franklin Electric", "platform": "pinpoint",
                "token": "franklin-electric",
            })
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Pinpoint: Franklin Electric")

    def test_fetch_board_routes_icims_without_token_slug(self):
        card = (
            '<li class="iCIMS_JobCardItem"><a href="/jobs/1/hr/job">'
            '<h3>HR Generalist</h3></a></li>'
        )
        with patch("ats_adapters._fetch_icims_page", return_value=card):
            jobs = fetch_board({
                "company": "Shambaugh & Son", "platform": "icims",
                "token": "careers-emcorgroup.icims.com",
            })
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["company"], "Shambaugh & Son")


    def test_icims_retries_rate_limit_and_honors_retry_after(self):
        from ats_adapters import _fetch_icims_page
        throttled = HTTPError(
            "https://careers-example.icims.com/jobs/search",
            429, "rate limited", {"Retry-After": "0"}, None
        )

        class Response(io.BytesIO):
            headers = {"Content-Type": "text/html; charset=utf-8"}

            def geturl(self):
                return "https://careers-example.icims.com/jobs/search"

        with patch("ats_adapters.build_opener") as build_opener:
            build_opener.return_value.open.side_effect = [
                throttled, Response(b"<html>ok</html>")
            ]
            with patch("ats_adapters.time.sleep") as sleep:
                result = _fetch_icims_page("https://careers-example.icims.com/jobs/search")
        self.assertEqual(result, "<html>ok</html>")
        self.assertEqual(build_opener.return_value.open.call_count, 2)
        sleep.assert_called_once_with(0.0)

    def test_pinpoint_rejects_malformed_payload_and_accepts_empty_board(self):
        with self.assertRaises(ValueError):
            fetch_pinpoint(
                {"company": "Franklin Electric", "token": "franklin-electric"},
                lambda url, opener=None: {"unexpected": []}, clean_html, normalize_date
            )
        self.assertEqual(
            fetch_pinpoint(
                {"company": "Franklin Electric", "token": "franklin-electric"},
                lambda url, opener=None: {"data": []}, clean_html, normalize_date
            ),
            []
        )


    def test_pinpoint_rejects_untrusted_url_authorities(self):
        base = "https://franklin-electric.pinpointhq.com/en/postings/1"
        variants = [
            "http://franklin-electric.pinpointhq.com/en/postings/1",
            "https://user@franklin-electric.pinpointhq.com/en/postings/1",
            "https://user:pass@franklin-electric.pinpointhq.com/en/postings/1",
            "https://franklin-electric.pinpointhq.com:8443/en/postings/1",
            "https://franklin-electric.pinpointhq.com:bad/en/postings/1",
        ]
        for url in [base, base.replace("://", "://").replace(".com/", ".com:443/")]:
            with self.subTest(url=url), patch(
                "discovery.fetch_json",
                return_value={"data": [{"id": "ok", "title": "HR", "url": url}]},
            ):
                jobs = fetch_pinpoint(
                    {"company": "Franklin Electric", "token": "franklin-electric"},
                    lambda endpoint, opener=None: {"data": [{"id": "ok", "title": "HR", "url": url}]},
                    clean_html, normalize_date
                )
                self.assertEqual(len(jobs), 1)
        for url in variants:
            with self.subTest(url=url):
                jobs = fetch_pinpoint(
                    {"company": "Franklin Electric", "token": "franklin-electric"},
                    lambda endpoint, value=url, opener=None: {"data": [{"id": "bad", "title": "HR", "url": value}]},
                    clean_html, normalize_date
                )
                self.assertEqual(jobs, [])

    def test_icims_rejects_untrusted_posting_url_authorities(self):
        host = "careers-emcorgroup.icims.com"
        def card(url):
            return (
                '<li class="iCIMS_JobCardItem"><a href="' + url + '">'
                '<h3>HR Generalist</h3></a></li>'
            )
        valid = [
            "/jobs/1/hr/job",
            "https://" + host + "/jobs/1/hr/job",
            "https://" + host + ":443/jobs/1/hr/job",
        ]
        invalid = [
            "http://" + host + "/jobs/1/hr/job",
            "https://user@" + host + "/jobs/1/hr/job",
            "https://user:pass@" + host + "/jobs/1/hr/job",
            "https://" + host + ":8443/jobs/1/hr/job",
            "https://" + host + ":bad/jobs/1/hr/job",
            "https://other.icims.com/jobs/1/hr/job",
        ]
        for href in valid:
            with self.subTest(href=href), patch(
                "ats_adapters._fetch_icims_page", return_value=card(href)
            ):
                jobs = fetch_icims(
                    {"company": "Shambaugh", "base_url": "https://" + host},
                    clean_html, normalize_date
                )
                self.assertEqual(len(jobs), 1)
                self.assertTrue(jobs[0]["url"].startswith("https://"))
        for href in invalid:
            with self.subTest(href=href), patch(
                "ats_adapters._fetch_icims_page", return_value=card(href)
            ):
                jobs = fetch_icims(
                    {"company": "Shambaugh", "base_url": "https://" + host},
                    clean_html, normalize_date
                )
                self.assertEqual(jobs, [])

    def test_icims_blocks_cross_origin_and_http_redirects_before_following(self):
        host = "careers-emcorgroup.icims.com"
        handler = _ICIMSRedirectHandler(host)
        request = Request("https://" + host + "/jobs/search")
        allowed = handler.redirect_request(
            request, None, 302, "Found", {}, "/jobs/search?page=1"
        )
        self.assertEqual(
            allowed.full_url,
            "https://" + host + "/jobs/search?page=1"
        )
        for target in (
            "http://" + host + "/jobs/search",
            "https://example.com/jobs/search",
            "https://127.0.0.1/admin",
            "https://" + host + ":8443/jobs/search",
            "https://user@" + host + "/jobs/search",
        ):
            with self.subTest(target=target), self.assertRaises(HTTPError):
                handler.redirect_request(
                    request, None, 302, "Found", {}, target
                )


    def test_icims_rejects_untrusted_base_origin(self):
        host = "careers-emcorgroup.icims.com"
        for base in (
            "http://" + host,
            "https://user@" + host,
            "https://user:pass@" + host,
            "https://" + host + ":8443",
            "https://" + host + ":bad",
        ):
            with self.subTest(base=base), self.assertRaises(ValueError):
                fetch_icims(
                    {"company": "Shambaugh", "base_url": base},
                    clean_html, normalize_date
                )



    def test_icims_refuses_to_return_partial_results_at_page_limit(self):
        from ats_adapters import MAX_ICIMS_PAGES

        def page(index):
            return (
                '<li class="iCIMS_JobCardItem"><a href="/jobs/'
                + str(index + 1)
                + '/hr-generalist/job"><h3>HR Generalist '
                + str(index + 1)
                + '</h3></a></li>'
            )

        with patch(
            "ats_adapters._fetch_icims_page",
            side_effect=[page(index) for index in range(MAX_ICIMS_PAGES)],
        ) as fetch:
            with self.assertRaisesRegex(ValueError, "20-page safety limit"):
                fetch_icims(
                    {
                        "company": "Shambaugh",
                        "base_url": "https://careers-emcorgroup.icims.com",
                        "company_filter": "-625856116",
                    },
                    clean_html, normalize_date
                )
        self.assertEqual(fetch.call_count, MAX_ICIMS_PAGES)
        self.assertTrue(all(
            "hashed=-625856116" in call.args[0]
            for call in fetch.call_args_list
        ))

    def test_icims_rejects_oversized_and_non_html_responses(self):
        from ats_adapters import (
            MAX_ICIMS_RESPONSE_BYTES, _fetch_icims_page,
        )

        class Response(io.BytesIO):
            def __init__(self, payload, content_type):
                super().__init__(payload)
                self.headers = {"Content-Type": content_type}

            def geturl(self):
                return "https://careers-emcorgroup.icims.com/jobs/search"

        host = "careers-emcorgroup.icims.com"
        url = "https://" + host + "/jobs/search"
        cases = (
            (
                b"x" * (MAX_ICIMS_RESPONSE_BYTES + 1),
                "text/html; charset=utf-8",
                "5 MB safety limit",
            ),
            (b"not html", "application/json", "was not HTML"),
        )
        for payload, content_type, message in cases:
            with self.subTest(content_type=content_type), patch(
                "ats_adapters.build_opener"
            ) as build_opener:
                build_opener.return_value.open.return_value = Response(
                    payload, content_type
                )
                with self.assertRaisesRegex(ValueError, message):
                    _fetch_icims_page(url)

    def test_icims_rejects_invalid_company_filter_before_fetch(self):
        with patch("ats_adapters._fetch_icims_page") as fetch:
            with self.assertRaises(ValueError):
                fetch_icims(
                    {
                        "company": "Shambaugh",
                        "base_url": "https://careers-emcorgroup.icims.com",
                        "company_filter": "-625856116&other=1",
                    },
                    clean_html, normalize_date
                )
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
