import html
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import app as app_module
import dashboard_queues
from qualification import salary_check

FIXED_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
TITLE_PATTERN = re.compile(
    r'<h3 class="job-card-title"><a href="/job/\d+">([^<]+)</a></h3>'
)
CHIP_PATTERN = re.compile(r'data-queue="(\w+)" data-count="(\d+)"')
PARTITION_KEYS = (
    "actionable", "salary", "review", "unverified",
    "stale", "rejected", "inactive", "tracked",
)


class ActionableShortlistTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(app_module, "BASE", Path(self.temp.name)),
            patch.object(app_module, "DB", Path(self.temp.name) / "test_jobs.db"),
            patch.object(app_module, "load_boards", return_value=[]),
            patch.object(app_module, "_dashboard_now", return_value=FIXED_NOW),
            patch.object(app_module, "_posting_now", return_value=FIXED_NOW),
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
            cursor = conn.execute(
                f"INSERT INTO jobs ({columns}) VALUES ({marks})",  # nosec B608 - fixed test-fixture column names; values are bound parameters
                tuple(row.values()),
            )
            return cursor.lastrowid

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def titles(self, path):
        return TITLE_PATTERN.findall(self.page(path))

    def chips(self, path="/"):
        return {
            key: int(count)
            for key, count in CHIP_PATTERN.findall(self.page(path))
        }

    def seed_mixture(self):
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

    def snapshot(self):
        with app_module.db() as conn:
            return {
                "jobs": [tuple(r) for r in conn.execute(
                    "SELECT * FROM jobs ORDER BY id")],
                "events": conn.execute(
                    "SELECT COUNT(*) FROM application_events").fetchone()[0],
                "history": conn.execute(
                    "SELECT COUNT(*) FROM follow_up_history").fetchone()[0],
                "contacts": conn.execute(
                    "SELECT COUNT(*) FROM job_contacts").fetchone()[0],
            }

    # -- default shortlist ----------------------------------------------
    def test_default_dashboard_lists_only_actionable_jobs(self):
        self.add_job("Actionable A")
        self.add_job("Actionable B", decision="qualified",
                     posted_date="2026-11-20")
        self.add_job("Rejected Role", decision="reject")
        self.add_job("Inactive Role", is_active=0)
        self.add_job("Stale Role", posted_date="2026-09-01")
        self.add_job("Undated Role", posted_date=None)
        self.add_job("Salary Verify Role", decision="salary_verification",
                     salary_status="verify", salary="")
        self.add_job("Salary Overlap Role", decision="review",
                     salary_status="overlap", salary="$60,000-$80,000")
        self.add_job("Review Role", decision="review")
        self.add_job("Applied Role", application_status="Applied")
        self.assertCountEqual(
            self.titles("/"), ["Actionable A", "Actionable B"]
        )

    def test_default_view_applies_when_no_classic_filter_is_present(self):
        self.add_job("Actionable A")
        self.add_job("Rejected Role", decision="reject")
        self.assertEqual(self.titles("/?sort=newest&page_size=10"),
                         ["Actionable A"])
        self.assertEqual(self.titles("/?queue=bogus"), ["Actionable A"])

    def test_classic_filters_keep_the_existing_listing_behaviour(self):
        self.add_job("Actionable A")
        self.add_job("Rejected Role", decision="reject")
        self.add_job("Inactive Role", is_active=0)
        classic = self.titles("/?lifecycle=active")
        self.assertCountEqual(classic, ["Actionable A", "Rejected Role"])

    # -- freshness -------------------------------------------------------
    def test_freshness_boundary_is_45_days_inclusive(self):
        self.add_job("Posted Today", posted_date="2026-11-30")
        self.add_job("Day 45", posted_date="2026-10-16")
        self.add_job("Day 46", posted_date="2026-10-15")
        self.assertCountEqual(self.titles("/"), ["Posted Today", "Day 45"])
        self.assertEqual(self.titles("/?queue=stale"), ["Day 46"])

    def test_unknown_or_unreadable_posting_dates_are_unverified(self):
        self.add_job("Null Date", posted_date=None)
        self.add_job("Blank Date", posted_date="")
        self.add_job("Garbage Date", posted_date="not a date")
        self.add_job("Far Future Date", posted_date="2026-12-05")
        self.assertEqual(self.titles("/"), [])
        self.assertCountEqual(
            self.titles("/?queue=unverified"),
            ["Null Date", "Blank Date", "Garbage Date", "Far Future Date"],
        )

    def test_age_in_whole_calendar_days_handles_formats(self):
        age = app_module.dashboard_age_days
        self.assertEqual(age("2026-10-16", FIXED_NOW), 45)
        self.assertEqual(age("2026-10-15T23:59:00", FIXED_NOW), 46)
        self.assertEqual(age("3 days ago", FIXED_NOW), 3)
        self.assertEqual(age("yesterday", FIXED_NOW), 1)
        self.assertEqual(age("2026-12-01", FIXED_NOW), 0)
        self.assertIsNone(age("", FIXED_NOW))
        self.assertIsNone(age(None, FIXED_NOW))
        self.assertIsNone(age("nonsense", FIXED_NOW))

    # -- first-look response window -------------------------------------
    def test_first_look_requires_a_verified_timestamp_and_twelve_hour_window(self):
        base = {
            "is_active": 1,
            "queue": "actionable",
            "decision": "strong_match",
            "url": "https://employer.example/jobs/hr-generalist",
        }
        with patch.object(app_module, "_posting_now", return_value=FIXED_NOW):
            self.assertTrue(app_module.is_first_look_job(dict(
                base, posted_at="2026-11-30T01:00:00+00:00"
            )))
            self.assertTrue(app_module.is_first_look_job(dict(
                base, posted_at="2026-11-30T00:00:00+00:00"
            )))
            self.assertFalse(app_module.is_first_look_job(dict(
                base, posted_at="2026-11-29T23:59:00+00:00"
            )))
            self.assertFalse(app_module.is_first_look_job(dict(base, posted_at="")))
            self.assertFalse(app_module.is_first_look_job(dict(
                base, posted_at="2026-11-30T08:00:00+00:00", decision="review"
            )))

    def test_first_look_filter_only_shows_verified_actionable_jobs(self):
        self.add_job("First Look 11h", posted_at="2026-11-30T01:00:00+00:00")
        self.add_job("Fast Track 18h", posted_at="2026-11-29T18:00:00+00:00")
        self.add_job("No Exact Timestamp", posted_at="")
        self.add_job("Not Qualified 3h", posted_at="2026-11-30T09:00:00+00:00",
                     decision="review")
        page = self.page("/?first_look=1")
        self.assertIn("First Look 11h", page)
        self.assertNotIn("Fast Track 18h", page)
        self.assertNotIn("No Exact Timestamp", page)
        self.assertNotIn("Not Qualified 3h", page)
        self.assertIn("First Look · verified strong matches posted within 12 hours", page)
        # First Look is a subset of Fast Track, so qualifying cards retain both badges.
        self.assertIn("FIRST LOOK · posted within 12h", page)
        self.assertIn("FAST TRACK · posted within 24h", page)

    # -- compensation ---------------------------------------------------
    def test_salary_overlap_unknown_and_rejected_are_separated(self):
        self.add_job("Confirmed Salary")
        self.add_job("Overlap Salary", decision="review",
                     salary_status="overlap", salary="$60,000-$80,000")
        self.add_job("Unknown Salary", decision="salary_verification",
                     salary_status="verify", salary="")
        self.add_job("Too Low Salary", decision="reject",
                     salary_status="reject", salary="$40,000-$50,000")
        self.add_job("Unrecognized Status", salary_status="ok")
        self.assertEqual(self.titles("/"), ["Confirmed Salary"])
        self.assertCountEqual(
            self.titles("/?queue=salary"), ["Overlap Salary", "Unknown Salary"]
        )
        self.assertEqual(self.titles("/?queue=rejected"), ["Too Low Salary"])
        self.assertEqual(self.titles("/?queue=review"), ["Unrecognized Status"])

    def test_salary_status_vocabulary_matches_the_real_evaluator(self):
        self.assertEqual(salary_check("$80,000-$90,000")[0], "pass")
        self.assertEqual(salary_check("")[0], "verify")
        self.assertEqual(salary_check("$60,000-$80,000")[0], "overlap")
        self.assertEqual(salary_check("$40,000-$50,000")[0], "reject")

    # -- location -------------------------------------------------------
    def test_location_hold_and_exclusion_are_not_actionable(self):
        self.add_job("Onsite Michigan")
        self.add_job("Remote Unconfirmed", location="Remote")
        self.add_job("Paris Role", location="Paris, France")
        self.assertEqual(self.titles("/"), ["Onsite Michigan"])
        self.assertEqual(self.titles("/?queue=review"), ["Remote Unconfirmed"])
        self.assertEqual(self.titles("/?queue=rejected"), ["Paris Role"])

    # -- saved jobs and application history ----------------------------
    def test_saved_and_application_history_stay_reachable(self):
        self.add_job("Saved Fresh", is_saved=1)
        self.add_job("Saved Stale", is_saved=1, posted_date="2026-08-01")
        self.add_job("Saved Inactive", is_saved=1, is_active=0)
        self.add_job("Applied Role", application_status="Applied",
                     application_date="2026-11-01",
                     follow_up_date="2026-12-05")
        self.assertEqual(self.titles("/"), ["Saved Fresh"])
        self.assertCountEqual(
            self.titles("/?queue=saved"),
            ["Saved Fresh", "Saved Stale", "Saved Inactive"],
        )
        self.assertEqual(self.titles("/?queue=tracked"), ["Applied Role"])
        self.assertEqual(self.titles("/?queue=inactive"), ["Saved Inactive"])
        self.assertEqual(self.titles("/?queue=stale"), ["Saved Stale"])

    def test_application_history_outranks_inactive_state(self):
        self.add_job("Interviewing Then Closed", is_active=0,
                     application_status="Interviewing")
        self.assertEqual(self.titles("/?queue=tracked"),
                         ["Interviewing Then Closed"])
        self.assertEqual(self.titles("/?queue=inactive"), [])

    def test_stage_filter_switches_to_a_compatible_queue(self):
        self.add_job("Actionable A")
        self.add_job("Applied Role", application_status="Applied")
        self.assertEqual(
            self.titles("/?queue=actionable&application=Applied"),
            ["Applied Role"],
        )
        self.assertCountEqual(
            self.titles("/?queue=tracked&application=Interested"),
            ["Actionable A"],
        )

    # -- counts ---------------------------------------------------------
    def test_queue_counts_reconcile_with_records_and_listed_jobs(self):
        self.seed_mixture()
        chips = self.chips("/")
        with app_module.db() as conn:
            total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            saved = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE is_saved=1").fetchone()[0]
        self.assertEqual(sum(chips[key] for key in PARTITION_KEYS), total)
        self.assertEqual(chips["all"], total)
        self.assertEqual(chips["saved"], saved)
        for key in PARTITION_KEYS + ("saved", "all"):
            listed = self.titles(f"/?queue={key}&page_size=50")
            self.assertEqual(len(listed), chips[key], key)
        for key in PARTITION_KEYS:
            self.assertEqual(chips[key], 1, key)

    def test_dashboard_explains_partition_and_overlapping_counts(self):
        self.seed_mixture()
        page = self.page("/")
        self.assertIn("How to read these numbers", page)
        self.assertIn("top job count reflects the current view", page)
        self.assertIn("choose <strong>All records</strong> below", page)
        self.assertIn("one primary queue", page)
        self.assertIn("Saved</strong> and <strong>All records", page)
        self.assertIn("salary or location review", page)
        self.assertIn("Salary verification and overlap", page)

    def test_empty_tracker_shows_a_clear_empty_state_and_zero_counts(self):
        page = self.page("/")
        self.assertIn("No jobs currently meet every actionable check", page)
        self.assertTrue(all(v == 0 for v in self.chips("/").values()))
        self.assertEqual(len(self.chips("/")), 10)

    # -- explanations ---------------------------------------------------
    def test_each_card_explains_its_queue(self):
        self.add_job("Actionable A")
        self.add_job("Day 46", posted_date="2026-10-15")
        self.add_job("Undated Role", posted_date=None)
        self.assertIn(
            "Meets current qualification, compensation, freshness and "
            "location checks.", self.page("/"))
        self.assertIn("Posted 46 days ago, over the 45-day limit.",
                      self.page("/?queue=stale"))
        self.assertIn("Posting date is missing or unreadable",
                      self.page("/?queue=unverified"))

    def test_board_presence_is_not_presented_as_proof_of_an_open_job(self):
        self.add_job("Board Listed", discovery_platform="greenhouse",
                     discovery_token="acme",
                     last_seen_at="2026-11-29T08:00:00-05:00")
        self.add_job("Unlinked Listing")
        page = self.page("/")
        self.assertIn(
            "Listed on the Greenhouse employer board as of 2026-11-29.", page)
        self.assertIn("does not confirm the employer is still accepting "
                      "applications", page)
        self.assertIn(
            "Not linked to an employer board scan; listing status is "
            "unverified.", page)

    # -- navigation -----------------------------------------------------
    def test_all_jobs_shortcut_opens_all_records_from_default_actionable_view(self):
        self.add_job("Actionable A")
        self.add_job("Rejected A", decision="reject")
        page = self.page("/")
        self.assertIn('<span>Jobs in current view</span>', page)
        link = re.search(r'<a href="([^"]+)">All jobs</a>', page)
        self.assertIsNotNone(link)
        href = html.unescape(link.group(1))
        self.assertIn("queue=all", href)
        self.assertCountEqual(
            self.titles(href), ["Actionable A", "Rejected A"]
        )

    def test_pagination_links_keep_the_selected_queue(self):
        for number in range(12):
            self.add_job(f"Pager {number:02d}")
        self.add_job("Pager Rejected", decision="reject")
        first_page = self.page("/?queue=actionable&page_size=10")
        first = TITLE_PATTERN.findall(first_page)
        self.assertEqual(len(first), 10)
        link = re.search(r'href="([^"]*page=2[^"]*)"', first_page)
        self.assertIsNotNone(link)
        href = html.unescape(link.group(1))
        self.assertIn("queue=actionable", href)
        second = self.titles(href)
        self.assertEqual(len(second), 2)
        self.assertFalse(set(first) & set(second))
        self.assertNotIn("Pager Rejected", first + second)

    # -- precedence -----------------------------------------------------
    def test_classification_precedence_is_deterministic(self):
        def classify(**fields):
            job = {
                "application_status": "Interested", "is_active": 1,
                "decision": "strong_match", "salary_status": "pass",
                "posted_date": "2026-11-25", "gaps": "[]",
            }
            job.update(fields)
            return dashboard_queues.classify_job(
                job, FIXED_NOW, app_module.dashboard_age_days,
                lambda item: "Michigan: Metro Lansing",
            )["queue"]

        self.assertEqual(classify(application_status="Offer",
                                  is_active=0, decision="reject"), "tracked")
        self.assertEqual(classify(is_active=0, decision="reject"), "inactive")
        self.assertEqual(classify(decision="reject",
                                  posted_date="2026-01-01"), "rejected")
        self.assertEqual(classify(posted_date="2026-01-01",
                                  salary_status="verify"), "stale")
        self.assertEqual(classify(posted_date=None,
                                  salary_status="verify"), "unverified")
        self.assertEqual(classify(decision="review",
                                  salary_status="verify"), "salary")
        self.assertEqual(classify(decision=None), "review")
        self.assertEqual(classify(salary_status=None), "review")

    # -- data safety ----------------------------------------------------
    def test_viewing_every_queue_does_not_change_stored_data(self):
        self.seed_mixture()
        self.add_job("Saved Role", is_saved=1,
                     application_date="2026-11-02",
                     follow_up_date="2026-12-01",
                     application_notes="keep me")
        before = self.snapshot()
        for key in dashboard_queues.ALL_QUEUE_KEYS:
            self.page(f"/?queue={key}")
        self.page("/?lifecycle=all")
        self.page("/?saved=1")
        self.assertEqual(self.snapshot(), before)

    def test_tests_run_against_an_isolated_database(self):
        self.assertEqual(app_module.DB.parent, Path(self.temp.name))
        self.assertNotEqual(app_module.DB.name, "jobs.db")


if __name__ == "__main__":
    unittest.main(verbosity=2)
