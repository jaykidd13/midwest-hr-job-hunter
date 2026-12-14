"""Regression coverage for queue URL defaults and classic listing filters."""
import unittest
from datetime import datetime, timedelta, timezone

import dashboard_queues

from flask import g, url_for

from app import app


class DashboardQueueUrlDefaultsTests(unittest.TestCase):
    def test_production_calendar_age_helper_rejects_far_future_dates(self):
        now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
        self.assertIsNone(dashboard_queues.calendar_age_days(now + timedelta(days=2), now))
        self.assertEqual(dashboard_queues.calendar_age_days(now + timedelta(hours=12), now), 0)

    def test_queue_is_preserved_for_queue_navigation(self):
        with app.test_request_context("/"):
            g.dashboard_queue = "actionable"
            generated = url_for("index", page=2)
        self.assertIn("queue=actionable", generated)
        self.assertIn("page=2", generated)

    def test_search_and_pagination_preserve_selected_queue(self):
        with app.test_request_context("/?queue=all&q=HR"):
            g.dashboard_queue = "all"
            generated = url_for("index", page=2, q="HR")
        self.assertIn("queue=all", generated)
        self.assertIn("q=HR", generated)
        self.assertIn("page=2", generated)

    def test_explicit_classic_filter_does_not_inherit_active_queue(self):
        with app.test_request_context("/?queue=actionable"):
            g.dashboard_queue = "actionable"
            generated = url_for("index", lifecycle="inactive")
        self.assertIn("lifecycle=inactive", generated)
        self.assertNotIn("queue=", generated)

    def test_classic_filter_in_current_request_suppresses_queue_default(self):
        with app.test_request_context("/?lifecycle=stale"):
            g.dashboard_queue = "actionable"
            generated = url_for("index", page=2)
        self.assertIn("page=2", generated)
        self.assertNotIn("queue=", generated)


if __name__ == "__main__":
    unittest.main()
