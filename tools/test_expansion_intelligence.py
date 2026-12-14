import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module
from expansion_intelligence import calculate_hiring_potential, init_expansion_schema


class ExpansionIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base_patch = patch.object(app_module, "BASE", Path(self.temp.name))
        self.db_patch = patch.object(app_module, "DB", Path(self.temp.name) / "test_jobs.db")
        self.base_patch.start()
        self.db_patch.start()
        app_module.app.config.update(TESTING=True)
        app_module.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.db_patch.stop()
        self.base_patch.stop()
        self.temp.cleanup()

    def test_tracking_expansion_adds_research_target_without_creating_job_or_duplicates(self):
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT * FROM expansion_projects ORDER BY id LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(project)
            project_id = project["id"]
            company = project["company"]

        targets_path = Path(self.temp.name) / "regional_employer_targets.json"
        targets_path.write_text(json.dumps({"version": 1, "targets": [{"company": "Existing Queue Employer", "city": "Lansing", "state": "MI", "status": "research_required"}]}), encoding="utf-8")

        response = self.client.post(f"/expansion-intelligence/{project_id}/track-employer")
        self.assertEqual(response.status_code, 302)
        data = json.loads(targets_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["targets"]), 2)
        target = data["targets"][0]
        self.assertEqual(target["company"], company)
        self.assertEqual(data["targets"][1]["company"], "Existing Queue Employer")
        self.assertEqual(target["status"], "research_required")
        self.assertEqual(target["group"], "expansion_intelligence")
        self.assertEqual(len(target["expansion_projects"]), 1)
        self.assertEqual(target["expansion_projects"][0]["project_id"], project_id)
        self.assertEqual(target["ats_platform"], "")
        self.assertEqual(target["public_feed_url"], "")

        self.client.post(f"/expansion-intelligence/{project_id}/track-employer")
        data = json.loads(targets_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["targets"]), 2)
        self.assertEqual(len(data["targets"][0]["expansion_projects"]), 1)
        with app_module.db() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)

    def test_tracking_expansion_preserves_existing_employer_research_state(self):
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT * FROM expansion_projects ORDER BY id LIMIT 1"
            ).fetchone()
            project_id = project["id"]
            company = project["company"]
            city = project["city"] or ""
            state = project["state"] or ""

        existing = {
            "company": company, "city": city, "state": state,
            "status": "feed_verified", "ats_platform": "SmartRecruiters",
            "ats_url": "https://careers.smartrecruiters.com/Example",
            "board_token": "Example", "career_url": "https://example.com/careers",
            "public_feed_url": "https://api.smartrecruiters.com/v1/companies/Example/postings",
            "notes": "Existing verified employer research.",
        }
        targets_path = Path(self.temp.name) / "regional_employer_targets.json"
        targets_path.write_text(json.dumps({"version": 1, "targets": [existing]}), encoding="utf-8")

        response = self.client.post(f"/expansion-intelligence/{project_id}/track-employer")
        self.assertEqual(response.status_code, 302)
        data = json.loads(targets_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["targets"]), 1)
        target = data["targets"][0]
        self.assertEqual(target["status"], "feed_verified")
        self.assertEqual(target["ats_platform"], "SmartRecruiters")
        self.assertEqual(target["board_token"], "Example")
        self.assertEqual(target["notes"], "Existing verified employer research.")
        self.assertEqual(len(target["expansion_projects"]), 1)

    def test_projects_without_reported_investment_use_python_none(self):
        with app_module.db() as connection:
            for company in ("OPmobility", "Whirlpool Corporation", "Polyethics Industries", "Arc Solutions / Novamatiq"):
                row = connection.execute(
                    "SELECT investment_amount FROM expansion_projects WHERE company=?",
                    (company,),
                ).fetchone()
                self.assertIsNotNone(row, company)
                self.assertIsNone(row["investment_amount"], company)

    def test_priority_score_is_transparent_and_not_probability(self):
        low = calculate_hiring_potential({
            "projected_jobs": None, "lifecycle_stage": "announcement",
            "project_type": "Other",
        })
        high = calculate_hiring_potential({
            "projected_jobs": 300, "lifecycle_stage": "initial_hiring",
            "project_type": "New facility",
        }, [{"confidence": "high", "evidence_summary": "Company recruiting HR managers"}])
        self.assertEqual(low["score"], 0)
        self.assertEqual(low["label"], "Watch")
        self.assertEqual(high["score"], 100)
        self.assertEqual(high["label"], "High research priority")
        self.assertTrue(any("HR or recruiting" in reason for reason in high["reasons"]))

    def test_investment_is_not_used_as_a_headcount_proxy_and_score_caps(self):
        investment_only = calculate_hiring_potential({
            "investment_amount": 900000000, "projected_jobs": None,
            "lifecycle_stage": "announcement", "project_type": "Other",
        })
        self.assertEqual(investment_only["score"], 0)
        capped = calculate_hiring_potential({
            "projected_jobs": 1000, "lifecycle_stage": "ramp_up",
            "project_type": "New facility",
        }, [{"confidence": "high", "evidence_summary": "Hiring HR manager"}])
        self.assertEqual(capped["score"], 100)

    def test_existing_project_schema_adds_missing_region_before_indexes_and_seeding(self):
        import sqlite3

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute(
            """CREATE TABLE expansion_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                parent_company TEXT,
                operating_name TEXT,
                project_name TEXT NOT NULL,
                project_type TEXT NOT NULL,
                lifecycle_stage TEXT NOT NULL DEFAULT 'announcement',
                announcement_date TEXT,
                expected_construction_date TEXT,
                expected_opening_date TEXT,
                expected_hiring_start_date TEXT,
                investment_amount REAL,
                investment_qualifier TEXT NOT NULL DEFAULT 'exact',
                projected_jobs INTEGER,
                description TEXT,
                career_url TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            """INSERT INTO expansion_projects
               (company, project_name, project_type, lifecycle_stage)
               VALUES (?, ?, ?, ?)""",
            ("Legacy Employer", "Legacy Facility", "Manufacturing", "announcement"),
        )

        init_expansion_schema(connection)

        columns = {
            row["name"] for row in connection.execute(
                "PRAGMA table_info(expansion_projects)"
            )
        }
        self.assertTrue({
            "city", "region", "state", "hiring_priority_score",
            "hiring_priority_label", "hiring_priority_reasons",
        }.issubset(columns))
        legacy = connection.execute(
            "SELECT company, project_name, region FROM expansion_projects "
            "WHERE company='Legacy Employer'"
        ).fetchone()
        self.assertIsNotNone(legacy)
        self.assertEqual(legacy["project_name"], "Legacy Facility")
        self.assertIsNone(legacy["region"])
        self.assertIsNotNone(connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND name='idx_expansion_projects_identity'"
        ).fetchone())
        connection.close()

    def test_existing_source_directory_schema_is_migrated_additively(self):
        import sqlite3

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute(
            """CREATE TABLE expansion_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                region TEXT NOT NULL,
                source_type TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_checked TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            """INSERT INTO expansion_sources
               (name, region, source_type, url, description)
               VALUES (?, ?, ?, ?, ?)""",
            ("Legacy source", "Michigan", "State", "https://example.org", "Existing row"),
        )
        init_expansion_schema(connection)
        columns = {
            row["name"] for row in connection.execute(
                "PRAGMA table_info(expansion_sources)"
            )
        }
        self.assertTrue({
            "last_status", "last_error", "last_content_hash",
            "last_etag", "last_modified",
        }.issubset(columns))
        self.assertIsNotNone(connection.execute(
            "SELECT id FROM expansion_sources WHERE name='Legacy source'"
        ).fetchone())
        self.assertIsNotNone(connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='expansion_candidates'"
        ).fetchone())
        connection.close()


    def test_seed_reuses_legacy_project_when_stricter_unique_constraint_ignores_insert(self):
        import sqlite3
        from expansion_intelligence import STARTER_PROJECTS

        item = STARTER_PROJECTS[0]
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        # Some pre-feature databases used a stricter identity constraint than
        # the current company/project/city/state index.
        connection.execute("""
            CREATE TABLE expansion_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                project_name TEXT NOT NULL,
                UNIQUE(company, project_name)
            )
        """)
        connection.execute(
            "INSERT INTO expansion_projects (company, project_name) VALUES (?, ?)",
            (item["company"], item["project_name"]),
        )

        init_expansion_schema(connection)

        rows = connection.execute(
            "SELECT id, city FROM expansion_projects WHERE company=? AND project_name=?",
            (item["company"], item["project_name"]),
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["city"])
        self.assertGreaterEqual(connection.execute(
            "SELECT COUNT(*) FROM expansion_evidence WHERE project_id=?",
            (rows[0]["id"],),
        ).fetchone()[0], 1)
        connection.close()


if __name__ == "__main__":
    unittest.main()

    def test_schema_is_separate_additive_and_repeatable(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO jobs (title, company, location, url)
                   VALUES (?, ?, ?, ?)""",
                ("Existing role", "Existing employer", "Michigan", "https://example.org/job"),
            )
            existing_id = cursor.lastrowid
            init_expansion_schema(connection)
            init_expansion_schema(connection)
            tables = {row["name"] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            self.assertTrue({"jobs", "expansion_projects", "expansion_evidence",
                             "expansion_sources"}.issubset(tables))
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_sources"
            ).fetchone()[0], 7)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_projects"
            ).fetchone()[0], 17)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence"
            ).fetchone()[0], 20)
            self.assertEqual(connection.execute(
                "SELECT title FROM jobs WHERE id=?", (existing_id,)
            ).fetchone()["title"], "Existing role")

    def test_project_and_evidence_are_separate_from_jobs(self):
        response = self.client.post("/expansion-intelligence", data={
            "company": "Example Manufacturing",
            "project_name": "Michigan production expansion",
            "project_type": "Facility expansion", "lifecycle_stage": "construction",
            "city": "Lansing", "state": "MI", "projected_jobs": "120",
            "investment_amount": "50000000", "announcement_date": "2026-10-01",
            "source_name": "Official company news", "source_url": "https://example.org/news",
            "source_type": "Company announcement", "evidence_published_date": "2026-10-01",
            "evidence_summary": "The company announced 120 new jobs and a facility expansion.",
            "evidence_confidence": "high",
        })
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT * FROM expansion_projects WHERE company=?", ("Example Manufacturing",)
            ).fetchone()
            evidence_count = connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence WHERE project_id=?", (project["id"],)
            ).fetchone()[0]
            jobs_count = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        self.assertIsNotNone(project)
        self.assertEqual(evidence_count, 1)
        self.assertEqual(jobs_count, 0)
        self.assertGreater(project["hiring_priority_score"], 0)

    def test_invalid_source_url_and_lifecycle_are_rejected(self):
        response = self.client.post("/expansion-intelligence", data={
            "company": "Unsafe Example", "project_name": "Bad source",
            "project_type": "Facility expansion", "lifecycle_stage": "construction",
            "source_name": "Unsafe source", "source_url": "javascript:alert(1)",
            "evidence_summary": "Untrusted",
        })
        self.assertEqual(response.status_code, 302)
        response = self.client.post("/expansion-intelligence", data={
            "company": "Bad stage", "project_name": "Invalid lifecycle",
            "project_type": "Facility expansion", "lifecycle_stage": "invented_stage",
        })
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_projects WHERE company IN (?, ?)",
                ("Unsafe Example", "Bad stage"),
            ).fetchone()[0], 0)

    def test_duplicate_seed_project_and_duplicate_evidence_are_blocked(self):
        duplicate_project = self.client.post("/expansion-intelligence", data={
            "company": "Niowave",
            "project_name": "Clinton County radiopharmaceutical manufacturing facility",
            "project_type": "New facility",
            "lifecycle_stage": "announcement",
            "city": "Clinton County",
            "state": "MI",
        })
        self.assertEqual(duplicate_project.status_code, 302)
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT id FROM expansion_projects WHERE company=?",
                ("Niowave",),
            ).fetchone()
            before = connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence WHERE project_id=?",
                (project["id"],),
            ).fetchone()[0]
        duplicate_evidence = self.client.post(
            f"/expansion-intelligence/{project['id']}/evidence",
            data={
                "source_name": "MEDC",
                "source_url": "https://www.michiganbusiness.org/press-releases/2026/09/business-expansions-in-ingham-kent-oakland-counties/",
                "published_date": "2026-09-28",
                "evidence_summary": "Repeated source",
                "confidence": "high",
            },
        )
        self.assertEqual(duplicate_evidence.status_code, 302)
        with app_module.db() as connection:
            after = connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence WHERE project_id=?",
                (project["id"],),
            ).fetchone()[0]
            project_count = connection.execute(
                "SELECT COUNT(*) FROM expansion_projects WHERE company=?",
                ("Niowave",),
            ).fetchone()[0]
        self.assertEqual(before, after)
        self.assertEqual(project_count, 1)

    def test_non_finite_investment_and_invalid_state_are_rejected(self):
        for state, investment in (("Michigan", "1000"), ("MI", "nan"), ("MI", "inf")):
            response = self.client.post("/expansion-intelligence", data={
                "company": "Invalid data example",
                "project_name": "Invalid investment or state",
                "project_type": "Facility expansion",
                "lifecycle_stage": "announcement",
                "state": state,
                "investment_amount": investment,
            })
            self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_projects WHERE company=?",
                ("Invalid data example",),
            ).fetchone()[0], 0)

    def test_completed_and_cancelled_projects_do_not_rank_as_live_signals(self):
        for stage in ("completed", "cancelled"):
            result = calculate_hiring_potential({
                "projected_jobs": 500, "lifecycle_stage": stage,
                "project_type": "New facility",
            }, [{"confidence": "high", "evidence_summary": "Recruiting HR managers"}])
            self.assertEqual(result["score"], 0)
            self.assertEqual(result["label"], "Closed / completed")

    def test_stage_change_recalculates_project_priority(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO expansion_projects
                   (company, project_name, project_type, lifecycle_stage,
                    projected_jobs, hiring_priority_score, hiring_priority_label)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                ("Stage Test Co", "Factory", "New facility", "announcement", 300, 36, "Watch"),
            )
            project_id = cursor.lastrowid
        response = self.client.post(
            f"/expansion-intelligence/{project_id}/stage",
            data={"lifecycle_stage": "initial_hiring"},
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            row = connection.execute(
                "SELECT lifecycle_stage, hiring_priority_score FROM expansion_projects WHERE id=?",
                (project_id,),
            ).fetchone()
        self.assertEqual(row["lifecycle_stage"], "initial_hiring")
        self.assertGreater(row["hiring_priority_score"], 36)

    def test_add_evidence_recalculates_score_and_rejects_bad_dates(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO expansion_projects
                   (company, project_name, project_type, lifecycle_stage)
                   VALUES (?, ?, ?, ?)""",
                ("Evidence Test Co", "New line", "New production line", "construction"),
            )
            project_id = cursor.lastrowid
        bad = self.client.post(
            f"/expansion-intelligence/{project_id}/evidence",
            data={"source_name": "Source", "source_url": "https://example.org/news",
                  "published_date": "not-a-date", "evidence_summary": "New HR team",
                  "confidence": "high"},
        )
        self.assertEqual(bad.status_code, 302)
        with app_module.db() as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence WHERE project_id=?", (project_id,)
            ).fetchone()[0], 0)
        good = self.client.post(
            f"/expansion-intelligence/{project_id}/evidence",
            data={"source_name": "Source", "source_url": "https://example.org/news",
                  "published_date": "2026-10-15", "evidence_summary": "Company is recruiting an HR manager",
                  "confidence": "high"},
        )
        self.assertEqual(good.status_code, 302)
        with app_module.db() as connection:
            row = connection.execute(
                "SELECT hiring_priority_score FROM expansion_projects WHERE id=?",
                (project_id,),
            ).fetchone()
            count = connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence WHERE project_id=?", (project_id,)
            ).fetchone()[0]
        self.assertEqual(count, 1)
        self.assertGreater(row["hiring_priority_score"], 0)


    def test_source_scanner_adds_candidates_and_deduplicates_repeated_scans(self):
        from expansion_intelligence import scan_expansion_sources

        class FakeResponse:
            headers = {"Content-Type": "text/html; charset=utf-8", "ETag": '"v1"'}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/"

            def read(self, limit):
                return b"""<html><body><article>
                    <h2><a href="/press-releases/example-expansion">
                    Company announces new manufacturing facility expansion in Lansing
                    </a></h2>
                    <p>The project will create 120 new jobs and add production capacity.</p>
                    </article></body></html>"""

        def fake_opener(request, timeout):
            self.assertEqual(timeout, 10)
            self.assertIn("MidwestHRJobHunter", request.headers.get("User-agent", ""))
            return FakeResponse()

        with app_module.db() as connection:
            connection.execute("UPDATE expansion_sources SET enabled=0")
            connection.execute("UPDATE expansion_sources SET enabled=1 WHERE id=1")
            first = scan_expansion_sources(connection, opener=fake_opener)
            count_after_first = connection.execute(
                "SELECT COUNT(*) FROM expansion_candidates"
            ).fetchone()[0]
            second = scan_expansion_sources(connection, opener=fake_opener)
            count_after_second = connection.execute(
                "SELECT COUNT(*) FROM expansion_candidates"
            ).fetchone()[0]
            source = connection.execute(
                "SELECT last_status, last_content_hash, last_etag FROM expansion_sources WHERE id=1"
            ).fetchone()
        self.assertEqual(first["checked"], 1)
        self.assertGreaterEqual(first["candidates_added"], 1)
        self.assertEqual(second["candidates_added"], 0)
        self.assertEqual(count_after_first, count_after_second)
        self.assertEqual(source["last_status"], "ok")
        self.assertTrue(source["last_content_hash"])
        self.assertEqual(source["last_etag"], '"v1"')

    def test_materially_changed_candidate_returns_to_new_review_queue(self):
        from expansion_intelligence import scan_expansion_sources

        repeated = "Project details remain unchanged for this manufacturing expansion. " * 8
        payload = {"body": (
            "<article><h2>The company announced a new manufacturing facility "
            "expansion in Lansing. " + repeated +
            "</h2><p>Initial hiring is expected in 2027.</p></article>"
        ).encode("utf-8")}

        class FakeResponse:
            headers = {"Content-Type": "text/html"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/"

            def read(self, limit):
                return payload["body"]

        with app_module.db() as connection:
            connection.execute("UPDATE expansion_sources SET enabled=0")
            connection.execute("UPDATE expansion_sources SET enabled=1 WHERE id=1")
            scan_expansion_sources(connection, opener=lambda *args, **kwargs: FakeResponse())
            candidate = connection.execute(
                "SELECT id FROM expansion_candidates LIMIT 1"
            ).fetchone()
            connection.execute(
                "UPDATE expansion_candidates SET review_status='reviewed' WHERE id=?",
                (candidate["id"],),
            )
            payload["body"] = (
                "<article><h2>The company announced a new manufacturing facility "
                "expansion in Lansing. " + repeated +
                "</h2><p>Initial hiring is now expected in the first quarter of 2028.</p>"
                "<p>The company also confirmed an additional production shift.</p></article>"
            ).encode("utf-8")
            result = scan_expansion_sources(
                connection, opener=lambda *args, **kwargs: FakeResponse()
            )
            updated = connection.execute(
                "SELECT review_status, summary FROM expansion_candidates WHERE id=?",
                (candidate["id"],),
            ).fetchone()
        self.assertEqual(result["candidates_changed"], 1)
        self.assertEqual(updated["review_status"], "new")
        self.assertIn("additional production shift", updated["summary"])

    def test_source_scanner_blocks_cross_host_redirects(self):
        from expansion_intelligence import scan_expansion_sources

        class FakeResponse:
            headers = {"Content-Type": "text/html"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://evil.example/redirected"

            def read(self, limit):
                return b"<html><p>Company expansion and 100 new jobs</p></html>"

        with app_module.db() as connection:
            connection.execute("UPDATE expansion_sources SET enabled=0")
            connection.execute("UPDATE expansion_sources SET enabled=1 WHERE id=1")
            result = scan_expansion_sources(connection, opener=lambda *args, **kwargs: FakeResponse())
            source = connection.execute(
                "SELECT last_status, last_error FROM expansion_sources WHERE id=1"
            ).fetchone()
            candidates = connection.execute(
                "SELECT COUNT(*) FROM expansion_candidates"
            ).fetchone()[0]
        self.assertEqual(result["failed"], 1)
        self.assertEqual(source["last_status"], "error")
        self.assertIn("redirected outside", source["last_error"])
        self.assertEqual(candidates, 0)

    def test_candidate_can_be_promoted_with_source_evidence_after_human_confirmation(self):
        with app_module.db() as connection:
            cursor = connection.execute(
                """INSERT INTO expansion_candidates
                   (source_id, title, candidate_url, summary, fingerprint, first_seen, last_seen)
                   VALUES (1, ?, ?, ?, ?, ?, ?)""",
                (
                    "Example Manufacturing announces Lansing facility expansion",
                    "https://www.michiganbusiness.org/press-releases/example-expansion",
                    "The company plans a new facility and expects to create 120 jobs.",
                    "candidate-promotion-test", "2026-11-14", "2026-11-14",
                ),
            )
            candidate_id = cursor.lastrowid

        prepared = self.client.get(f"/expansion-intelligence?candidate_id={candidate_id}")
        self.assertEqual(prepared.status_code, 200)
        prepared_body = prepared.get_data(as_text=True)
        self.assertIn("candidate_id", prepared_body)
        self.assertIn("Example Manufacturing announces Lansing facility expansion", prepared_body)
        self.assertIn("https://www.michiganbusiness.org/press-releases/example-expansion", prepared_body)

        response = self.client.post("/expansion-intelligence", data={
            "candidate_id": str(candidate_id),
            "company": "Example Manufacturing",
            "project_name": "Lansing facility expansion",
            "project_type": "Facility expansion",
            "lifecycle_stage": "announcement",
            "city": "Lansing", "state": "MI",
            "projected_jobs": "120",
            "description": "New facility and production expansion.",
            "evidence_confidence": "medium",
        })
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT id FROM expansion_projects WHERE company=?",
                ("Example Manufacturing",),
            ).fetchone()
            evidence = connection.execute(
                "SELECT source_name, source_url, evidence_summary FROM expansion_evidence WHERE project_id=?",
                (project["id"],),
            ).fetchone()
            candidate_status = connection.execute(
                "SELECT review_status FROM expansion_candidates WHERE id=?",
                (candidate_id,),
            ).fetchone()["review_status"]
            jobs_count = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        self.assertIsNotNone(project)
        self.assertEqual(evidence["source_url"], "https://www.michiganbusiness.org/press-releases/example-expansion")
        self.assertIn("120 jobs", evidence["evidence_summary"])
        self.assertEqual(candidate_status, "reviewed")
        self.assertEqual(jobs_count, 0)
    def test_candidate_review_status_is_persisted(self):
        from expansion_intelligence import scan_expansion_sources

        class FakeResponse:
            headers = {"Content-Type": "text/html"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/"

            def read(self, limit):
                return b"<article><h2>Major manufacturing expansion adds 100 new jobs</h2></article>"

        with app_module.db() as connection:
            connection.execute("UPDATE expansion_sources SET enabled=0")
            connection.execute("UPDATE expansion_sources SET enabled=1 WHERE id=1")
            scan_expansion_sources(connection, opener=lambda *args, **kwargs: FakeResponse())
            candidate = connection.execute(
                "SELECT id FROM expansion_candidates WHERE review_status='new' LIMIT 1"
            ).fetchone()
        self.assertIsNotNone(candidate)
        response = self.client.post(
            f"/expansion-intelligence/candidate/{candidate['id']}/review",
            data={"review_status": "reviewed"},
        )
        self.assertEqual(response.status_code, 302)
        with app_module.db() as connection:
            status = connection.execute(
                "SELECT review_status FROM expansion_candidates WHERE id=?",
                (candidate["id"],),
            ).fetchone()["review_status"]
        self.assertEqual(status, "reviewed")

    def test_project_filters_limit_pipeline_results(self):
        ohio = self.client.get("/expansion-intelligence?state=OH")
        self.assertEqual(ohio.status_code, 200)
        ohio_body = ohio.get_data(as_text=True)
        project_cards = ohio_body.split('<div class="project-list">', 1)[1].split(
            "</div></section>", 1
        )[0]
        self.assertIn("OPmobility", project_cards)
        self.assertNotIn("Sweetwater", project_cards)

        search = self.client.get("/expansion-intelligence?q=Sweetwater")
        self.assertEqual(search.status_code, 200)
        search_body = search.get_data(as_text=True)
        search_cards = search_body.split('<div class="project-list">', 1)[1].split(
            "</div></section>", 1
        )[0]
        self.assertIn("Sweetwater", search_cards)
        self.assertNotIn("OPmobility", search_cards)

    def test_dashboard_renders_curated_sources_and_verified_seed_projects(self):
        response = self.client.get("/expansion-intelligence")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Expansion Intelligence", body)
        self.assertIn("Michigan Business Development Program Projects", body)
        self.assertIn("Illinois EDC Business Growth Tracker", body)
        self.assertIn("Niowave", body)
        self.assertIn("Sweetwater", body)
        self.assertIn("OPmobility", body)
        self.assertIn("at least $85,000,000", body)
        self.assertIn("Why this score?", body)
        self.assertNotIn("No expansion projects recorded yet", body)


    def test_three_new_michigan_expansion_projects_are_seeded_with_accurate_counts(self):
        with app_module.db() as connection:
            rows = {
                row["company"]: dict(row)
                for row in connection.execute("SELECT * FROM expansion_projects")
            }
            evidence = {
                row["company"]: row["evidence_count"]
                for row in connection.execute(
                    """SELECT p.company, COUNT(e.id) AS evidence_count
                       FROM expansion_projects p
                       LEFT JOIN expansion_evidence e ON e.project_id=p.id
                       GROUP BY p.id"""
                )
            }

        self.assertIn("Hansae Mobility USA Manufacturing", rows)
        self.assertEqual(rows["Hansae Mobility USA Manufacturing"]["projected_jobs"], 102)
        self.assertEqual(rows["Hansae Mobility USA Manufacturing"]["investment_amount"], 93214535)
        self.assertEqual(rows["Hansae Mobility USA Manufacturing"]["parent_company"], "Hansae Mobility Co., Ltd.")
        self.assertGreaterEqual(evidence["Hansae Mobility USA Manufacturing"], 1)

        self.assertIn("Methode Electronics", rows)
        self.assertEqual(rows["Methode Electronics"]["city"], "Southfield")
        self.assertEqual(rows["Methode Electronics"]["projected_jobs"], 90)
        self.assertEqual(rows["Methode Electronics"]["investment_amount"], 3700000)
        self.assertGreaterEqual(evidence["Methode Electronics"], 1)
        self.assertEqual(
            rows["Methode Electronics"]["career_url"],
            "https://methode.wd5.myworkdayjobs.com/en-US/methode",
        )

        self.assertIn("LG Energy Solution Michigan", rows)
        self.assertEqual(rows["LG Energy Solution Michigan"]["city"], "Lansing")
        self.assertEqual(rows["LG Energy Solution Michigan"]["lifecycle_stage"], "ramp_up")
        self.assertIsNone(rows["LG Energy Solution Michigan"]["projected_jobs"])
        self.assertIn("1,700", rows["LG Energy Solution Michigan"]["description"])
        self.assertEqual(
            rows["LG Energy Solution Michigan"]["career_url"],
            "https://lgenergymi.com/apply-now/",
        )
        self.assertGreaterEqual(evidence["LG Energy Solution Michigan"], 1)

    def test_verified_lifecycle_corrections_advance_announcement_without_downgrading(self):
        with app_module.db() as connection:
            connection.execute(
                "UPDATE expansion_projects SET lifecycle_stage='announcement' WHERE company='Niowave'"
            )
            connection.execute(
                "UPDATE expansion_projects SET lifecycle_stage='announcement' WHERE company='Shoulder Innovations'"
            )
            init_expansion_schema(connection)
            stages = {
                row["company"]: row["lifecycle_stage"]
                for row in connection.execute(
                    "SELECT company, lifecycle_stage FROM expansion_projects WHERE company IN ('Niowave','Shoulder Innovations')"
                )
            }
            self.assertEqual(stages["Niowave"], "construction")
            self.assertEqual(stages["Shoulder Innovations"], "construction")
            shoulder = connection.execute(
                "SELECT * FROM expansion_projects WHERE company='Shoulder Innovations'"
            ).fetchone()
            self.assertEqual(shoulder["announcement_date"], "2026-08-11")
            self.assertEqual(shoulder["investment_amount"], 4935646)
            self.assertEqual(shoulder["investment_qualifier"], "at_least")
            self.assertEqual(
                shoulder["career_url"],
                "https://shoulderinnovations.com/careers/",
            )
            niowave = connection.execute(
                "SELECT career_url FROM expansion_projects WHERE company='Niowave'"
            ).fetchone()
            self.assertEqual(niowave["career_url"], "https://niowaveinc.com/careers/")

            connection.execute(
                "UPDATE expansion_projects SET lifecycle_stage='ramp_up' WHERE company='Niowave'"
            )
            init_expansion_schema(connection)
            stage = connection.execute(
                "SELECT lifecycle_stage FROM expansion_projects WHERE company='Niowave'"
            ).fetchone()["lifecycle_stage"]
        self.assertEqual(stage, "ramp_up")


    def test_expansion_link_matches_legal_entity_suffix_and_preserves_verified_ats(self):
        with app_module.db() as connection:
            project = connection.execute(
                "SELECT * FROM expansion_projects WHERE company='Methode Electronics'"
            ).fetchone()
            self.assertIsNotNone(project)
            project_id = project["id"]

        existing = {
            "company": "Methode Electronics, Inc.",
            "city": "Southfield",
            "state": "MI",
            "status": "feed_verified",
            "ats_platform": "SmartRecruiters",
            "ats_url": "https://careers.smartrecruiters.com/Methode",
            "board_token": "Methode",
            "career_url": "https://www.methode.com/careers",
            "public_feed_url": "https://api.smartrecruiters.com/v1/companies/Methode/postings",
            "notes": "Existing verified employer research.",
        }
        targets_path = Path(self.temp.name) / "regional_employer_targets.json"
        targets_path.write_text(
            json.dumps({"version": 1, "targets": [existing]}),
            encoding="utf-8",
        )

        response = self.client.post(
            f"/expansion-intelligence/{project_id}/track-employer"
        )
        self.assertEqual(response.status_code, 302)
        data = json.loads(targets_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["targets"]), 1)
        target = data["targets"][0]
        self.assertEqual(target["company"], "Methode Electronics, Inc.")
        self.assertEqual(target["status"], "feed_verified")
        self.assertEqual(target["ats_platform"], "SmartRecruiters")
        self.assertEqual(target["board_token"], "Methode")
        self.assertEqual(target["public_feed_url"], existing["public_feed_url"])
        self.assertEqual(target["notes"], existing["notes"])
        self.assertEqual(len(target["expansion_projects"]), 1)
        self.assertEqual(target["expansion_projects"][0]["project_id"], project_id)


    def test_shoulder_innovations_seed_is_a_single_project_record(self):
        with app_module.db() as connection:
            rows = connection.execute(
                "SELECT * FROM expansion_projects WHERE company=?",
                ("Shoulder Innovations",),
            ).fetchall()

        self.assertEqual(len(rows), 1)
        project = rows[0]
        self.assertEqual(
            project["project_name"],
            "Byron Township headquarters and distribution center",
        )
        self.assertEqual(project["lifecycle_stage"], "construction")
        self.assertEqual(project["investment_amount"], 4935646)
        self.assertEqual(project["projected_jobs"], 42)


    def test_legacy_project_table_adds_priority_and_location_columns_before_indexes(self):
        import sqlite3

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        # Model the sparse pre-feature table found in real local databases:
        # seed, date, location, investment, and priority columns are absent.
        connection.execute("""
            CREATE TABLE expansion_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                project_name TEXT NOT NULL
            )
        """)
        connection.execute(
            """INSERT INTO expansion_projects
               (company, project_name, project_type, lifecycle_stage)
               VALUES (?, ?, ?, ?)""",
            ("Legacy Manufacturing", "Plant expansion", "Facility expansion",
             "construction"),
        )

        init_expansion_schema(connection)

        columns = {
            row["name"] for row in connection.execute(
                "PRAGMA table_info(expansion_projects)"
            )
        }
        self.assertTrue({
            "parent_company", "operating_name", "project_type", "lifecycle_stage",
            "announcement_date", "expected_construction_date",
            "expected_opening_date", "expected_hiring_start_date",
            "investment_amount", "investment_qualifier", "projected_jobs",
            "description", "career_url", "hiring_priority_score",
            "hiring_priority_label", "hiring_priority_reasons",
            "city", "region", "state", "created_at", "updated_at",
        }.issubset(columns))
        legacy = connection.execute(
            """SELECT company, project_name, hiring_priority_score,
                      hiring_priority_label, hiring_priority_reasons
               FROM expansion_projects
               WHERE company='Legacy Manufacturing'"""
        ).fetchone()
        self.assertIsNotNone(legacy)
        self.assertEqual(legacy["project_name"], "Plant expansion")
        self.assertEqual(legacy["hiring_priority_score"], 0)
        self.assertEqual(legacy["hiring_priority_label"], "Watch")
        self.assertEqual(legacy["hiring_priority_reasons"], "[]")
        self.assertIsNotNone(connection.execute(
            """SELECT name FROM sqlite_master
               WHERE type='index' AND name='idx_expansion_projects_stage'"""
        ).fetchone())

        init_expansion_schema(connection)
        self.assertEqual(connection.execute(
            "SELECT COUNT(*) FROM expansion_projects WHERE company='Legacy Manufacturing'"
        ).fetchone()[0], 1)
        connection.close()


if __name__ == "__main__":
    unittest.main()
