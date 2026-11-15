"""Expansion intelligence records, evidence handling, and transparent priority scoring.

Expansion projects are deliberately separate from job postings and employer ATS feeds.
The score is a research-priority heuristic, not a probability of an HR vacancy.
"""
import re
import sqlite3
from datetime import date
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for

expansion_bp = Blueprint("expansion_intelligence", __name__)
PROJECT_TYPES = (
    "New facility", "Facility expansion", "Headquarters relocation",
    "Acquisition or merger", "New production line", "New shift",
    "Ownership change", "Other",
)
PROJECT_STAGES = (
    "announcement", "site_selection", "permitting", "construction",
    "equipment_installation", "initial_hiring", "ramp_up",
    "steady_state", "delayed", "cancelled", "completed",
)
CONFIDENCE_LEVELS = ("low", "medium", "high")

STARTER_SOURCES = (
    {
        "name": "Michigan Business Development Program Projects",
        "region": "Michigan",
        "source_type": "State economic development",
        "url": "https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/",
        "description": "Michigan Strategic Fund project approvals with locations, investment, and projected jobs.",
    },
    {
        "name": "Lansing Economic Area Partnership News",
        "region": "Mid-Michigan",
        "source_type": "Regional economic development",
        "url": "https://www.purelansing.com/stay-connected/news/",
        "description": "Regional business attraction, expansion, redevelopment, and workforce announcements.",
    },
    {
        "name": "Ohio Department of Development News",
        "region": "Ohio, including Toledo",
        "source_type": "State economic development",
        "url": "https://development.ohio.gov/home/news-and-events/all-news",
        "description": "State project announcements, incentives, investment, and projected employment.",
    },
    {
        "name": "Indiana Economic Development Corporation News",
        "region": "Indiana, including Fort Wayne",
        "source_type": "State economic development",
        "url": "https://iedc.in.gov/events/news",
        "description": "State project announcements covering investment, new jobs, and company expansions.",
    },
    {
        "name": "Greater Fort Wayne Inc. News",
        "region": "Fort Wayne and Allen County",
        "source_type": "Regional economic development",
        "url": "https://www.greaterfortwayneinc.com/news/",
        "description": "Local company expansions, business attraction, workforce initiatives, and project pipeline updates.",
    },
    {
        "name": "City of Fort Wayne Economic Development News",
        "region": "Fort Wayne and Allen County",
        "source_type": "Local government",
        "url": "https://www.cityoffortwayne.in.gov/m/newsflash?cat=8",
        "description": "City redevelopment and economic development announcements, agreements, and project updates.",
    },
    {
        "name": "Illinois EDC Business Growth Tracker",
        "region": "Illinois, including Chicagoland",
        "source_type": "State economic development",
        "url": "https://www.illinoisedc.org/relocation-trackers/",
        "description": "Company relocations and expansions with job and capital-investment details.",
    },
)


def calculate_hiring_potential(project, evidence_summaries=()):
    """Return a transparent 0-100 research-priority score and its reasons."""
    stage = str(project.get("lifecycle_stage") or "").strip().lower()
    if stage in {"cancelled", "completed"}:
        return {
            "score": 0,
            "label": "Closed / completed",
            "reasons": ["Project is cancelled or completed; it is not an active expansion signal"],
        }
    score = 0
    reasons = []
    try:
        jobs = int(project.get("projected_jobs") or 0)
    except (TypeError, ValueError):
        jobs = 0
    if jobs >= 250:
        score += 28
        reasons.append("Projected workforce of 250 or more")
    elif jobs >= 100:
        score += 22
        reasons.append("Projected workforce of 100 to 249")
    elif jobs >= 50:
        score += 15
        reasons.append("Projected workforce of 50 to 99")
    elif jobs >= 20:
        score += 8
        reasons.append("Projected workforce of 20 to 49")
    else:
        reasons.append("No substantial projected workforce figure recorded")

    stage_points = {
        "site_selection": 3, "permitting": 5, "construction": 10,
        "equipment_installation": 20, "initial_hiring": 25,
        "ramp_up": 25,
    }
    points = stage_points.get(stage, 0)
    if points:
        score += points
        reasons.append("Project stage: " + stage.replace("_", " "))

    project_type = str(project.get("project_type") or "").lower()
    if project_type in {"new facility", "facility expansion", "new production line", "new shift"}:
        score += 8
        reasons.append("Operating footprint or production capacity is growing")

    combined_evidence = " ".join(str(item or "") for item in evidence_summaries).lower()
    if re.search(r"\b(?:human resources|hr manager|hr director|hr generalist|talent acquisition|recruit(?:er|ing|ment))\b", combined_evidence):
        score += 20
        reasons.append("Evidence explicitly references HR or recruiting activity")

    if any("high" == str(item.get("confidence", "")).lower()
           for item in (evidence_summaries if isinstance(evidence_summaries, (list, tuple)) else [] )
           if isinstance(item, dict)):
        score += 15
        reasons.append("At least one evidence record is marked high confidence")
    elif any("medium" == str(item.get("confidence", "")).lower()
             for item in (evidence_summaries if isinstance(evidence_summaries, (list, tuple)) else [])
             if isinstance(item, dict)):
        score += 8
        reasons.append("At least one evidence record is marked medium confidence")

    if stage == "delayed":
        score = max(0, score - 15)
        reasons.append("Delayed project: confirm the revised timeline")
    elif stage == "steady_state":
        score = max(0, score - 10)
        reasons.append("Steady-state operations: near-term hiring signal may be weaker")
    score = min(100, score)
    label = "High research priority" if score >= 65 else (
        "Moderate research priority" if score >= 40 else "Watch"
    )
    return {"score": score, "label": label, "reasons": reasons}


def valid_https_url(value):
    parsed = urlparse(str(value or "").strip())
    return (
        parsed.scheme == "https" and bool(parsed.hostname)
        and "." in parsed.hostname and not parsed.username
        and not parsed.password
    )


def valid_iso_date(value):
    if not value:
        return True
    try:
        date.fromisoformat(str(value))
        return True
    except ValueError:
        return False


def init_expansion_schema(connection):
    """Create additive, independent expansion tables and seed source directory."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS expansion_projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL,
            parent_company TEXT,
            operating_name TEXT,
            project_name TEXT NOT NULL,
            city TEXT,
            region TEXT,
            state TEXT,
            project_type TEXT NOT NULL,
            lifecycle_stage TEXT NOT NULL DEFAULT 'announcement',
            announcement_date TEXT,
            expected_construction_date TEXT,
            expected_opening_date TEXT,
            expected_hiring_start_date TEXT,
            investment_amount REAL,
            projected_jobs INTEGER,
            description TEXT,
            career_url TEXT,
            hiring_priority_score INTEGER NOT NULL DEFAULT 0,
            hiring_priority_label TEXT NOT NULL DEFAULT 'Watch',
            hiring_priority_reasons TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_expansion_projects_stage
        ON expansion_projects(lifecycle_stage, hiring_priority_score DESC)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_expansion_projects_company
        ON expansion_projects(company COLLATE NOCASE, city, state)
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS expansion_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            source_name TEXT NOT NULL,
            source_url TEXT NOT NULL,
            source_type TEXT,
            published_date TEXT,
            evidence_summary TEXT NOT NULL,
            confidence TEXT NOT NULL DEFAULT 'medium'
                CHECK (confidence IN ('low', 'medium', 'high')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(project_id) REFERENCES expansion_projects(id)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_expansion_evidence_project
        ON expansion_evidence(project_id, published_date DESC, id DESC)
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS expansion_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            region TEXT NOT NULL,
            source_type TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
            last_checked TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.executemany(
        """INSERT OR IGNORE INTO expansion_sources
           (name, region, source_type, url, description)
           VALUES (:name, :region, :source_type, :url, :description)""",
        STARTER_SOURCES,
    )


def _database():
    # Import at request time to avoid an import cycle and honor isolated test DBs.
    from app import db
    return db()


def _recalculate(connection, project_id):
    project = connection.execute(
        "SELECT * FROM expansion_projects WHERE id=?", (project_id,)
    ).fetchone()
    evidence = connection.execute(
        "SELECT confidence, evidence_summary FROM expansion_evidence WHERE project_id=?",
        (project_id,),
    ).fetchall()
    result = calculate_hiring_potential(
        dict(project), [dict(item) for item in evidence]
    )
    import json
    connection.execute(
        """UPDATE expansion_projects
           SET hiring_priority_score=?, hiring_priority_label=?,
               hiring_priority_reasons=?, updated_at=CURRENT_TIMESTAMP
           WHERE id=?""",
        (result["score"], result["label"], json.dumps(result["reasons"]), project_id),
    )


@expansion_bp.route("/expansion-intelligence", methods=["GET", "POST"])
def expansion_dashboard():
    if request.method == "POST":
        form = request.form
        company = form.get("company", "").strip()[:160]
        project_name = form.get("project_name", "").strip()[:180]
        project_type = form.get("project_type", "").strip()
        stage = form.get("lifecycle_stage", "announcement").strip()
        state = form.get("state", "").strip().upper()[:2]
        numeric_jobs = form.get("projected_jobs", "").strip()
        investment = form.get("investment_amount", "").strip()
        career_url = form.get("career_url", "").strip()[:500]
        date_fields = (
            "announcement_date", "expected_construction_date",
            "expected_opening_date", "expected_hiring_start_date",
        )
        errors = []
        if not company or not project_name:
            errors.append("Company and project name are required.")
        if project_type not in PROJECT_TYPES:
            errors.append("Choose a valid project type.")
        if stage not in PROJECT_STAGES:
            errors.append("Choose a valid project stage.")
        if state and not re.fullmatch(r"[A-Z]{2}", state):
            errors.append("Use a two-letter state abbreviation.")
        if career_url and not valid_https_url(career_url):
            errors.append("Career pages must use a valid HTTPS URL.")
        if any(not valid_iso_date(form.get(field, "").strip()) for field in date_fields):
            errors.append("Project dates must use valid calendar dates.")
        if not valid_iso_date(form.get("evidence_published_date", "").strip()):
            errors.append("Evidence publication date must be a valid calendar date.")
        try:
            projected_jobs = int(numeric_jobs) if numeric_jobs else None
            if projected_jobs is not None and projected_jobs < 0:
                raise ValueError
        except ValueError:
            projected_jobs = None
            errors.append("Projected jobs must be a non-negative whole number.")
        try:
            investment_amount = float(investment) if investment else None
            if investment_amount is not None and investment_amount < 0:
                raise ValueError
        except ValueError:
            investment_amount = None
            errors.append("Investment must be a non-negative number.")
        if errors:
            for message in errors:
                flash(message, "error")
            return redirect(url_for("expansion_intelligence.expansion_dashboard"))

        project = {
            "company": company, "project_name": project_name,
            "project_type": project_type, "lifecycle_stage": stage,
            "projected_jobs": projected_jobs,
        }
        priority = calculate_hiring_potential(project)
        with _database() as connection:
            cursor = connection.execute(
                """INSERT INTO expansion_projects
                   (company, parent_company, operating_name, project_name,
                    city, region, state, project_type, lifecycle_stage,
                    announcement_date, expected_construction_date,
                    expected_opening_date, expected_hiring_start_date,
                    investment_amount, projected_jobs, description, career_url,
                    hiring_priority_score, hiring_priority_label,
                    hiring_priority_reasons)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    company, form.get("parent_company", "").strip()[:160] or None,
                    form.get("operating_name", "").strip()[:160] or None,
                    project_name, form.get("city", "").strip()[:100] or None,
                    form.get("region", "").strip()[:100] or None, state or None,
                    project_type, stage,
                    *(form.get(field, "").strip() or None for field in date_fields),
                    investment_amount, projected_jobs,
                    form.get("description", "").strip()[:3000] or None,
                    career_url or None, priority["score"], priority["label"],
                    __import__("json").dumps(priority["reasons"]),
                ),
            )
            project_id = cursor.lastrowid
            source_name = form.get("source_name", "").strip()[:180]
            source_url = form.get("source_url", "").strip()[:500]
            summary = form.get("evidence_summary", "").strip()[:3000]
            confidence = form.get("evidence_confidence", "medium").strip()
            if source_name or source_url or summary:
                if not source_name or not valid_https_url(source_url) or not summary or confidence not in CONFIDENCE_LEVELS:
                    connection.execute("DELETE FROM expansion_projects WHERE id=?", (project_id,))
                    flash("Initial evidence needs a source name, HTTPS URL, summary, and valid confidence.", "error")
                    return redirect(url_for("expansion_intelligence.expansion_dashboard"))
                connection.execute(
                    """INSERT INTO expansion_evidence
                       (project_id, source_name, source_url, source_type,
                        published_date, evidence_summary, confidence)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (project_id, source_name, source_url,
                     form.get("source_type", "").strip()[:100] or None,
                     form.get("evidence_published_date", "").strip() or None,
                     summary, confidence),
                )
                _recalculate(connection, project_id)
        flash("Expansion project saved separately from job listings.", "success")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))

    with _database() as connection:
        projects = connection.execute(
            """SELECT p.*,
                      COUNT(e.id) AS evidence_count,
                      MAX(e.published_date) AS latest_evidence_date
               FROM expansion_projects p
               LEFT JOIN expansion_evidence e ON e.project_id=p.id
               GROUP BY p.id
               ORDER BY p.hiring_priority_score DESC, p.updated_at DESC, p.id DESC"""
        ).fetchall()
        sources = connection.execute(
            "SELECT * FROM expansion_sources WHERE enabled=1 ORDER BY region, name"
        ).fetchall()
        evidence_rows = connection.execute(
            """SELECT e.*, p.company, p.project_name
               FROM expansion_evidence e
               JOIN expansion_projects p ON p.id=e.project_id
               ORDER BY e.created_at DESC, e.id DESC LIMIT 30"""
        ).fetchall()
        counts = {
            "projects": connection.execute("SELECT COUNT(*) FROM expansion_projects").fetchone()[0],
            "evidence": connection.execute("SELECT COUNT(*) FROM expansion_evidence").fetchone()[0],
            "sources": len(sources),
        }
    return render_template(
        "expansion_intelligence.html", projects=projects, sources=sources,
        evidence_rows=evidence_rows, counts=counts,
        project_types=PROJECT_TYPES, project_stages=PROJECT_STAGES,
        confidence_levels=CONFIDENCE_LEVELS,
    )


@expansion_bp.route("/expansion-intelligence/<int:project_id>/stage", methods=["POST"])
def update_expansion_stage(project_id):
    stage = request.form.get("lifecycle_stage", "").strip()
    if stage not in PROJECT_STAGES:
        flash("Choose a valid project stage.", "error")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))
    with _database() as connection:
        exists = connection.execute(
            "SELECT id FROM expansion_projects WHERE id=?", (project_id,)
        ).fetchone()
        if not exists:
            return "Expansion project not found.", 404
        connection.execute(
            "UPDATE expansion_projects SET lifecycle_stage=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (stage, project_id),
        )
        _recalculate(connection, project_id)
    flash("Project stage updated and research priority recalculated.", "success")
    return redirect(url_for("expansion_intelligence.expansion_dashboard"))


@expansion_bp.route("/expansion-intelligence/<int:project_id>/evidence", methods=["POST"])
def add_expansion_evidence(project_id):
    form = request.form
    source_name = form.get("source_name", "").strip()[:180]
    source_url = form.get("source_url", "").strip()[:500]
    summary = form.get("evidence_summary", "").strip()[:3000]
    confidence = form.get("confidence", "medium").strip()
    published_date = form.get("published_date", "").strip()
    if (
        not source_name or not valid_https_url(source_url) or not summary
        or confidence not in CONFIDENCE_LEVELS
        or not valid_iso_date(published_date)
    ):
        flash("Evidence requires a source name, valid HTTPS URL, summary, valid date, and confidence.", "error")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))
    with _database() as connection:
        exists = connection.execute(
            "SELECT id FROM expansion_projects WHERE id=?", (project_id,)
        ).fetchone()
        if not exists:
            return "Expansion project not found.", 404
        connection.execute(
            """INSERT INTO expansion_evidence
               (project_id, source_name, source_url, source_type,
                published_date, evidence_summary, confidence)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (project_id, source_name, source_url,
             form.get("source_type", "").strip()[:100] or None,
             published_date or None, summary, confidence),
        )
        _recalculate(connection, project_id)
    flash("Evidence added and research priority recalculated.", "success")
    return redirect(url_for("expansion_intelligence.expansion_dashboard"))
