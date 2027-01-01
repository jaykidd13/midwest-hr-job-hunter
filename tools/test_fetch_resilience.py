import io
import json
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from email.message import Message
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from unittest.mock import patch

import discovery


class FakeResponse:
    def __init__(self, body=b'{"ok": true}', headers=None):
        self.body = body
        self.headers = headers or Message()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def info(self):
        return self.headers

    def read(self, limit=-1):
        return self.body[:limit]


class FetchResilienceTests(unittest.TestCase):
    def test_successful_json_response(self):
        with patch("discovery.urlopen", return_value=FakeResponse()):
            self.assertEqual(discovery.fetch_json("https://example.com"), {"ok": True})

    def test_retries_temporary_server_error(self):
        error = HTTPError(
            "https://example.com", 503, "Unavailable", Message(), io.BytesIO()
        )
        with patch("discovery.urlopen", side_effect=[error, FakeResponse()]) as fetch:
            with patch("time.sleep"):
                self.assertEqual(
                    discovery.fetch_json("https://example.com"), {"ok": True}
                )
            self.assertEqual(fetch.call_count, 2)

    def test_does_not_retry_permanent_client_error(self):
        error = HTTPError(
            "https://example.com", 404, "Not Found", Message(), io.BytesIO()
        )
        with patch("discovery.urlopen", side_effect=error) as fetch:
            with self.assertRaises(HTTPError):
                discovery.fetch_json("https://example.com")
            self.assertEqual(fetch.call_count, 1)

    def test_retries_truncated_chunked_response(self):
        response = FakeResponse()
        response.read = lambda limit=-1: (_ for _ in ()).throw(
            IncompleteRead(b"", None)
        )
        with patch(
            "discovery.urlopen",
            side_effect=[response, FakeResponse()],
        ) as fetch:
            with patch("time.sleep"):
                self.assertEqual(
                    discovery.fetch_json("https://example.com"), {"ok": True}
                )
            self.assertEqual(fetch.call_count, 2)

    def test_truncated_response_is_reported_after_retry_exhaustion(self):
        response = FakeResponse()
        response.read = lambda limit=-1: (_ for _ in ()).throw(
            IncompleteRead(b"", None)
        )
        with patch("discovery.urlopen", return_value=response) as fetch:
            with patch("time.sleep"):
                with self.assertRaises(IncompleteRead):
                    discovery.fetch_json("https://example.com")
            self.assertEqual(fetch.call_count, 3)

    def test_retries_temporary_network_error(self):
        with patch(
            "discovery.urlopen",
            side_effect=[URLError("temporary failure"), FakeResponse()],
        ) as fetch:
            with patch("time.sleep"):
                self.assertEqual(
                    discovery.fetch_json("https://example.com"), {"ok": True}
                )
            self.assertEqual(fetch.call_count, 2)

    def test_rejects_oversized_content_length(self):
        headers = Message()
        headers["Content-Length"] = str(discovery.MAX_RESPONSE_BYTES + 1)
        response = FakeResponse(headers=headers)

        with patch("discovery.urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "5 MB safety limit"):
                discovery.fetch_json("https://example.com")

    def test_rejects_oversized_body_without_content_length(self):
        response = FakeResponse(
            body=b" " * (discovery.MAX_RESPONSE_BYTES + 1)
        )
        with patch("discovery.urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "5 MB safety limit"):
                discovery.fetch_json("https://example.com")


if __name__ == "__main__":
    unittest.main(verbosity=2)
