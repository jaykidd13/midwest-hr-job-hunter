import unittest

from app import app


class LocalUiDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_diagnostics_route_returns_html(self):
        response = self.client.get("/_local/ui-diagnostics")
        self.assertEqual(response.status_code, 200, "UI_DIAGNOSTICS_ROUTE_STATUS")
        self.assertIn("text/html", response.content_type)

    def test_diagnostics_route_rejects_non_loopback_clients(self):
        response = self.client.get(
            "/_local/ui-diagnostics",
            environ_base={"REMOTE_ADDR": "192.0.2.10"},
        )
        self.assertEqual(response.status_code, 403, "UI_DIAGNOSTICS_LOOPBACK_GUARD")

    def test_page_contains_live_browser_inspector(self):
        response = self.client.get("/_local/ui-diagnostics")
        body = response.get_data(as_text=True)
        self.assertIn(
            'id="dashboard"',
            body,
            "UI_DIAGNOSTICS_BROWSER_INSPECTOR",
        )
        self.assertIn("getComputedStyle", body, "UI_DIAGNOSTICS_BROWSER_INSPECTOR")
        self.assertIn("horizontalOverflow", body, "UI_DIAGNOSTICS_BROWSER_INSPECTOR")

    def test_diagnostics_route_is_get_only(self):
        response = self.client.post("/_local/ui-diagnostics")
        self.assertEqual(response.status_code, 405, "UI_DIAGNOSTICS_GET_ONLY")


if __name__ == "__main__":
    unittest.main()
