from html import escape
import re
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import app as app_module
import dashboard_queues

FIXED_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
TITLE_PATTERN = re.compile(
    r'<h3 class="job-card-title"><a href="/job/\d+">([^<]+)</a></h3>'
)
CHIP_PATTERN = re.compile(r'data-queue="(\w+)" data-count="(\d+)"')
PARTITION_KEYS = dashboard_queues.PARTITION_KEYS


class GlobalQueueCountTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(app_module, "BASE", Path(self.temp.name)),
            patch.object(app_module, "DB", Path(self.temp.name) / "test_jobs.db"),
            patch.object(app_module, "load_boards", return_value=[]),
            patch.object(app_module, "_dashboard_now", return_value=FIXED_NOW),
        ]
        for item in self.patches:
            item.start()
        app_module.app.config.update(TESTING=True)
        app_module.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    # -- helpers ---------------------------------------------------------
    def add_job(self, title, **overrides):
        row = {
            "title": title,
            "company": title + " Employer",
            "location": "Lansing, MI",
            "salary": "$80,000-$90,000",
            "employment_type": "Full-time",
            "source": "Employer site",
            "url": "https://example.com/" + title.replace(" ", "-").lower(),
            "description": "HR responsibilities",
            "score": 85,
            "decision": "strong_match",
            "salary_status": "pass",
            "reasons": "[]",
            "gaps": "[]",
            "posted_date": "2026-11-25",
            "is_active": 1,
            "is_saved": 0,
            "application_status": "Interested",
        }
        row.update(overrides)
        columns = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        with app_module.db() as conn:
            conn.execute(
                f"INSERT INTO jobs ({columns}) VALUES ({marks})",  # nosec B608 - fixed test-fixture column names; values are bound parameters
                tuple(row.values()),
            )

    def seed(self):
        self.add_job("Mix Actionable")
        self.add_job("Mix Salary Verify", decision="salary_verification",
                     salary_status="verify", salary="")
        self.add_job("Mix Review", decision="review")
        self.add_job("Mix Undated", posted_date=None)
        self.add_job("Mix Stale", posted_date="2026-08-01", is_saved=1)
        self.add_job("Mix Rejected", decision="reject")
        self.add_job("Mix Inactive", is_active=0)
        self.add_job("Mix Applied", application_status="Applied",
                     application_date="2026-11-01")
        self.add_job("Mix Remote Hold", location="Remote")
        self.add_job("Mix Abroad", location="Paris, France")
        self.add_job("Mix Gap Review", decision="review",
                     gaps='["Needs MBA"]')
        self.add_job("Mix Overlap", decision="review",
                     salary_status="overlap", salary="$60,000-$80,000")

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def titles(self, path):
        return TITLE_PATTERN.findall(self.page(path))

    def chips(self, path="/"):
        return {k: int(v) for k, v in CHIP_PATTERN.findall(self.page(path))}

    def total_jobs(self):
        with app_module.db() as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    @contextmanager
    def traced_sql(self):
        statements = []
        original = app_module.db

        @contextmanager
        def traced():
            with original() as conn:
                conn.set_trace_callback(
                    lambda s: statements.append(" ".join(s.split())))
                yield conn

        with patch.object(app_module, "db", traced):
            yield statements

    def independent_placement(self):
        with app_module.db() as conn:
            records = [dict(r) for r in conn.execute("SELECT * FROM jobs")]
        result = {}
        for record in records:
            placement = dashboard_queues.classify_job(
                record, FIXED_NOW, app_module.dashboard_age_days,
                lambda item: app_module.location_priority(item)[1],
            )
            result[record["title"]] = (
            placement["queue"], record["decision"], placement["reason"]
        )
        return result

    # -- counts ----------------------------------------------------------
    def test_partition_counts_reconcile_to_database_total(self):
        self.seed()
        chips = self.chips("/")
        total = self.total_jobs()
        self.assertEqual(sum(chips[k] for k in PARTITION_KEYS), total)
        self.assertEqual(chips["all"], total)

    def test_queue_counts_are_global_for_every_filter(self):
        self.seed()
        baseline = self.chips("/?queue=all")
        paths = [
            "/", "/?decision=strong_match", "/?decision=reject",
            "/?decision=review", "/?decision=salary_verification",
            "/?decision=salary_overlap_review", "/?lifecycle=all",
            "/?lifecycle=inactive", "/?lifecycle=stale",
            "/?application=Applied", "/?application=Interested",
            "/?saved=1", "/?saved=0", "/?q=Mix", "/?q=zzz-no-match",
            "/?queue=stale", "/?queue=saved",
            "/?queue=tracked&decision=reject",
            "/?queue=actionable&q=Actionable&saved=0",
            "/?queue=all&decision=review&application=Interested&q=Mix"
            "&page_size=10",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.chips(path), baseline)

    def test_decision_filter_only_narrows_the_display(self):
        self.seed()
        baseline = self.chips("/?queue=all")
        total = self.total_jobs()
        for decision in ("strong_match", "review", "reject",
                         "salary_verification"):
            path = f"/?decision={decision}&queue=all&page_size=50"
            with self.subTest(decision=decision):
                listed = self.titles(path)
                self.assertTrue(0 < len(listed) < total)
                chips = self.chips(path)
                self.assertEqual(chips, baseline)
                self.assertEqual(chips["all"], total)
                self.assertNotEqual(chips["all"], len(listed))

    # -- behaviour equivalence ------------------------------------------
    def test_displayed_queue_matches_independent_classification(self):
        self.seed()
        placement = self.independent_placement()
        chips = self.chips("/")
        for key in PARTITION_KEYS:
            expected = {t for t, (q, _d, _reason) in placement.items() if q == key}
            with self.subTest(queue=key):
                self.assertEqual(
                    set(self.titles(f"/?queue={key}&page_size=50")), expected)
                self.assertEqual(chips[key], len(expected))

    def test_queue_and_decision_filters_combine_as_intersection(self):
        self.seed()
        placement = self.independent_placement()
        for key in PARTITION_KEYS:
            for decision in ("strong_match", "review", "reject"):
                expected = {
                    t for t, (q, d, _reason) in placement.items()
                    if q == key and d == decision
                }
                path = f"/?queue={key}&decision={decision}&page_size=50"
                with self.subTest(queue=key, decision=decision):
                    self.assertEqual(set(self.titles(path)), expected)

    # -- work done per request ------------------------------------------
    def test_each_job_is_classified_at_most_once_per_request(self):
        self.seed()
        total = self.total_jobs()
        real_classify = dashboard_queues.classify_job
        real_location = app_module.location_priority
        paths = ("/", "/?queue=all&page_size=50",
                 "/?decision=strong_match&queue=all", "/?lifecycle=all&q=Mix",
                 "/?saved=1")
        for path in paths:
            classified = []
            located = []

            def counting_classify(job, *args, _log=classified, **kwargs):
                _log.append(job.get("id"))
                return real_classify(job, *args, **kwargs)

            def counting_location(job, _log=located):
                _log.append(job.get("id"))
                return real_location(job)

            with self.subTest(path=path), \
                    patch.object(app_module, "classify_job", counting_classify), \
                    patch.object(app_module, "location_priority",
                                 counting_location):
                self.page(path)
                self.assertEqual(len(classified), len(set(classified)))
                self.assertEqual(len(classified), total)
                self.assertEqual(len(located), len(set(located)))

    def test_full_table_job_reads_per_request(self):
        self.seed()
        with self.traced_sql() as sql:
            self.page("/")
        self.assertEqual(sum(s == "SELECT * FROM jobs" for s in sql), 1)
        with self.traced_sql() as sql:
            self.page("/?decision=strong_match")
        self.assertEqual(sum(s == "SELECT * FROM jobs" for s in sql), 0)
        self.assertEqual(sum(
            s.startswith("SELECT id, is_saved,") and s.endswith("FROM jobs")
            for s in sql), 1)



    def test_displayed_queue_reason_matches_independent_classification(self):
        self.seed()
        expected = self.independent_placement()
        page = self.page("/?queue=all&page_size=50")

        for title, (_queue, _decision, reason) in expected.items():
            with self.subTest(title=title):
                rendered = (
                    f'<span class="job-queue-reason">{escape(reason)}</span>'
                )
                self.assertIn(rendered, page)

    def test_missing_cached_placement_uses_display_fallback(self):
        self.seed()
        total = self.total_jobs()
        real_classify = app_module.classify_job
        classified_ids = []

        def force_cache_miss(job, *args, **kwargs):
            classified_ids.append(job.get("id"))
            placement = real_classify(job, *args, **kwargs)

            # Change only the in-memory cache key in the count pass.
            # The database record is never modified.
            if len(classified_ids) <= total:
                job["id"] = -job["id"]

            return placement

        with patch.object(app_module, "classify_job", force_cache_miss):
            page = self.page("/?queue=all&page_size=50")

        self.assertEqual(len(classified_ids), total * 2)
        self.assertEqual(
            len(set(classified_ids[:total])),
            total,
        )
        self.assertEqual(
            set(self.titles("/?queue=all&page_size=50")),
            {
                "Mix Actionable", "Mix Salary Verify", "Mix Review",
                "Mix Undated", "Mix Stale", "Mix Rejected",
                "Mix Inactive", "Mix Applied", "Mix Remote Hold",
                "Mix Abroad", "Mix Gap Review", "Mix Overlap",
            },
        )
        self.assertIn(
            '<span class="job-queue-reason">',
            page,
        )


    # -- reason text and cache-miss fallback ----------------------------
    def independent_reasons(self):
        with app_module.db() as conn:
            records = [dict(r) for r in conn.execute("SELECT * FROM jobs")]
        return {
            record["title"]: dashboard_queues.classify_job(
                record, FIXED_NOW, app_module.dashboard_age_days,
                lambda item: app_module.location_priority(item)[1],
            )["reason"]
            for record in records
        }

    def test_displayed_reasons_match_independent_classification(self):
        self.seed()
        reasons = self.independent_reasons()
        cards = self.page("/?queue=all&page_size=50").split("<article")
        for title, reason in reasons.items():
            card = next(c for c in cards if f">{title}</a></h3>" in c)
            with self.subTest(title=title):
                self.assertIn(reason, card)

    def test_cache_miss_falls_back_to_direct_classification(self):
        self.seed()
        with app_module.db() as conn:
            seeded = [dict(r) for r in conn.execute("SELECT * FROM jobs")]
        expected_listed = {
            r["title"] for r in seeded
            if r["decision"] == "review"
            and dashboard_queues.classify_job(
                r, FIXED_NOW, app_module.dashboard_age_days,
                lambda item: app_module.location_priority(item)[1],
            )["queue"] == "review"
        }
        before = self.chips("/?queue=all")
        original = app_module.db

        class DeletingConnection:
            # Removes one job after the display rows are read but before the
            # narrow count projection, so that job has no cached placement.
            def __init__(self, conn):
                self._conn = conn

            def execute(self, sql, *args):
                if sql.startswith("SELECT id, is_saved,"):
                    self._conn.execute(
                        "DELETE FROM jobs WHERE title = ?", ("Mix Review",))
                return self._conn.execute(sql, *args)

            def __getattr__(self, name):
                return getattr(self._conn, name)

        @contextmanager
        def deleting_db():
            with original() as conn:
                yield DeletingConnection(conn)

        with patch.object(app_module, "db", deleting_db):
            page = self.page("/?decision=review&queue=review&page_size=50")
        listed = set(TITLE_PATTERN.findall(page))
        self.assertEqual(listed, expected_listed)
        self.assertIn("Mix Review", listed)
        self.assertIn("Qualification needs individual review.", page)
        chips = {k: int(v) for k, v in CHIP_PATTERN.findall(page)}
        self.assertEqual(chips["all"], before["all"] - 1)
        self.assertEqual(chips["review"], before["review"] - 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
