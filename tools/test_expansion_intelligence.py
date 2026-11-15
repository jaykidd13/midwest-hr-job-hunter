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
        self.assertEqual(high["score"], 96)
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
            ).fetchone()[0], 14)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM expansion_evidence"
            ).fetchone()[0], 15)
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


if __name__ == "__main__":
    unittest.main()
