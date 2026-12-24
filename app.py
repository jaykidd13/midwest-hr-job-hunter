from flask import Response, request, redirect
import io
import hashlib
import os
import secrets
import uuid
import zipfile
import csv
import re
from flask import Flask, render_template, request, redirect, url_for, flash, g
import sqlite3, csv, io, json
from contextlib import contextmanager
from pathlib import Path
from resume_analysis import analyze_resume_text
from resume_job_match import compare_resume_to_job
from datetime import datetime, date, timedelta
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode
from qualification import (
    evaluate_job, extract_description_salary, is_internship_job,
    _salary_range_is_reversed,
)
from sources import SOURCE_CATALOG, BLOCKED_DOMAINS, ROLE_SEARCHES
from discovery import load_boards, scan_boards, is_relevant_job
from listing_validation import normalized_listing_fields, is_valid_http_url
from dashboard_queues import (
    ALL_QUEUE_KEYS, board_presence_label, calendar_age_days, classify_job,
    queue_definitions, queue_labels, reconcile_queue_with_stage,
)
from job_lifecycle import reconcile_successful_board_scan
from scan_accounting import (
    determine_scan_state, init_scan_accounting_schema, save_scan_accounting,
    bounded_error_code, bounded_error_detail,
)
from expansion_intelligence import expansion_bp, init_expansion_schema
from pypdf import PdfReader
from docx import Document

BASE = Path(__file__).resolve().parent
DB = Path(os.environ.get('HR_JOB_HUNTER_DB_PATH') or (BASE / 'jobs.db'))
RESUME_STORAGE = BASE / 'private_resumes'
app = Flask(__name__)
app.register_blueprint(expansion_bp)
# Use a deployment-provided key when available. The local fallback is
# intentionally ephemeral so no predictable signing key is shipped in source.
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
MAX_RESUME_BYTES = 10 * 1024 * 1024
INTERVIEW_PREP_CHECKLIST = [
    {
        "id": "company_research",
        "label": "Research the employer and recent news"
    },
    {
        "id": "role_review",
        "label": "Review the job description and requirements"
    },
    {
        "id": "star_examples",
        "label": "Prepare relevant examples and accomplishments"
    },
    {
        "id": "questions",
        "label": "Prepare questions for the interviewer"
    },
    {
        "id": "logistics",
        "label": "Confirm the time, location, and interviewer"
    },
    {
        "id": "technology",
        "label": "Test video, phone, or travel arrangements"
    }
]
INTERVIEW_PREP_TASK_IDS = {item["id"] for item in INTERVIEW_PREP_CHECKLIST}


app.config['MAX_CONTENT_LENGTH'] = MAX_RESUME_BYTES + 65536


@contextmanager
def db():
    conn = sqlite3.connect(DB)
    try:
        conn.row_factory = sqlite3.Row
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_application_event(
    connection, job_id, event_type, title, notes="",
    event_date=None, previous_value=None, new_value=None,
    event_time=None, event_location=None, event_format=None,
    contact_id=None, event_status=None
):
    connection.execute(
        """INSERT INTO application_events
           (job_id, event_type, title, notes, event_date,
            previous_value, new_value, event_time, event_location,
            event_format, contact_id, event_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            job_id, event_type, title, notes or "", event_date or None,
            previous_value, new_value, event_time or None,
            event_location or None, event_format or None, contact_id,
            event_status
        )
    )


def canonical_job_url(url):
    """Remove tracking noise while preserving meaningful job identifiers."""
    try:
        if not is_valid_http_url(url):
            return ""
        parsed = urlparse(str(url or "").strip())

        host = parsed.hostname.lower()
        if host.startswith("www."):
            host = host[4:]

        tracking_prefixes = ("utm_",)
        tracking_names = {
            "gh_src",
            "gclid", "fbclid", "msclkid", "mc_cid",
            "mc_eid", "referrer", "source_tracking"
        }

        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() not in tracking_names
            and not key.lower().startswith(tracking_prefixes)
        ]
        query.sort()

        path = parsed.path.rstrip("/") or "/"

        return urlunparse((
            "https",
            host,
            path,
            "",
            urlencode(query),
            ""
        ))
    except (TypeError, ValueError):
        return ""


def init_db():
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, company TEXT, location TEXT, salary TEXT,
            employment_type TEXT, source TEXT, url TEXT, description TEXT,
            score INTEGER, decision TEXT, salary_status TEXT,
            reasons TEXT, gaps TEXT, added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(company, title, location, url)
        )''')

        c.execute("""
            CREATE TABLE IF NOT EXISTS follow_up_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                job_title TEXT NOT NULL,
                company TEXT,
                action TEXT NOT NULL CHECK (action IN ('completed', 'snoozed')),
                previous_due_date TEXT NOT NULL,
                new_due_date TEXT,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS application_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                title TEXT NOT NULL,
                notes TEXT,
                event_date TEXT,
                previous_value TEXT,
                new_value TEXT,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        event_columns = {
            row["name"] for row in c.execute("PRAGMA table_info(application_events)")
        }
        for name, definition in [
            ("event_time", "TEXT"),
            ("event_location", "TEXT"),
            ("event_format", "TEXT"),
            ("contact_id", "INTEGER"),
            ("event_status", "TEXT"),
        ]:
            if name not in event_columns:
                c.execute(
                    f"ALTER TABLE application_events ADD COLUMN {name} {definition}"
                )

        c.execute("""
            CREATE TABLE IF NOT EXISTS job_contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                role TEXT,
                email TEXT,
                phone TEXT,
                linkedin_url TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_job_contacts_job
            ON job_contacts(job_id, name COLLATE NOCASE, id)
        """)
        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_application_events_job_date
            ON application_events(job_id, event_date DESC, id DESC)
        """)
        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_follow_up_history_recorded
            ON follow_up_history(recorded_at DESC, id DESC)
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS interview_preparations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                event_id INTEGER NOT NULL UNIQUE,
                company_research TEXT,
                talking_points TEXT,
                star_examples TEXT,
                questions_to_ask TEXT,
                compensation_notes TEXT,
                completed_tasks TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_interview_preparations_job
            ON interview_preparations(job_id, event_id)
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS interview_debriefs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                event_id INTEGER NOT NULL UNIQUE,
                overall_impression TEXT NOT NULL,
                went_well TEXT,
                concerns TEXT,
                next_steps TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_interview_debriefs_job
            ON interview_debriefs(job_id, event_id)
        """)
        debrief_columns = {
            row["name"] for row in c.execute("PRAGMA table_info(interview_debriefs)")
        }
        for name in [
            "role_fit_score", "manager_fit_score", "culture_fit_score",
            "compensation_fit_score", "growth_fit_score"
        ]:
            if name not in debrief_columns:
                c.execute(
                    f"ALTER TABLE interview_debriefs ADD COLUMN {name} INTEGER "
                    f"CHECK ({name} BETWEEN 1 AND 5)"
                )
        c.execute("""
            CREATE TABLE IF NOT EXISTS resumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL UNIQUE,
                display_name TEXT,
                content_type TEXT,
                file_size_bytes INTEGER,
                sha256 TEXT,
                extracted_text TEXT,
                parse_status TEXT NOT NULL DEFAULT 'pending',
                is_master INTEGER NOT NULL DEFAULT 0
                    CHECK (is_master IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_resumes_single_master
            ON resumes(is_master) WHERE is_master = 1
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS hr_resources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                resource_type TEXT NOT NULL,
                region TEXT,
                description TEXT,
                url TEXT NOT NULL UNIQUE,
                verification_status TEXT NOT NULL DEFAULT 'unverified'
                    CHECK (verification_status IN
                        ('unverified', 'verified', 'needs_review')),
                verification_evidence TEXT,
                verified_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        seed_verified_at = datetime.now().isoformat(timespec="seconds")
        starter_resources = [
            (
                "SHRM",
                "Professional Association",
                "National",
                "Human resources membership, professional guidance, learning, and networking.",
                "https://www.shrm.org/membership/hr-professional",
                "Official SHRM HR professional membership page checked: https://www.shrm.org/membership/hr-professional",
            ),
            (
                "HRCI",
                "Certification",
                "National",
                "Human resources certification programs, including aPHR, PHR, SPHR, and GPHR.",
                "https://www.hrci.org/certifications/",
                "Official HRCI certifications page checked: https://www.hrci.org/certifications/",
            ),
            (
                "American Society of Employers",
                "Employer Association",
                "Michigan",
                "Michigan employer association offering HR resources, training, and compensation information.",
                "https://www.aseonline.org/membership/become-an-ase-member",
                "Official ASE membership page checked: https://www.aseonline.org/membership/become-an-ase-member",
            ),
            (
                "Michigan Society for Human Resource Management (MISHRM)",
                "State/Local Chapter",
                "Michigan",
                "State HR professional network connecting local SHRM chapters and members.",
                "https://www.mishrm.org/",
                "Official MISHRM website checked: https://www.mishrm.org/",
            ),
            (
                "Human Resource Association of Southeast Michigan (HRASM)",
                "Local/State Chapter",
                "Southeast Michigan",
                "Regional HR association providing professional education, events, and networking.",
                "https://hrasm.com/",
                "Official HRASM website checked: https://hrasm.com/",
            ),
            (
                "SHRM Detroit",
                "Local/State Chapter",
                "Metro Detroit",
                "Local HR professional association serving the Detroit area.",
                "https://detroitshrm.org/",
                "Official SHRM Detroit website checked: https://detroitshrm.org/",
            ),
            (
                "Greater Ann Arbor SHRM",
                "Local/State Chapter",
                "Ann Arbor",
                "Local SHRM chapter for HR professionals in the Ann Arbor area. Listed by SHRM Michigan.",
                "https://www.gaashrm.org/",
                "Listed in the official SHRM Michigan professional chapter directory: https://www.mishrm.org/Chapters",
            ),
            (
                "Greater Grand Rapids Association for HR Management",
                "Local/State Chapter",
                "Grand Rapids",
                "West Michigan HR professional association serving the Greater Grand Rapids area.",
                "https://www.ahrm.net/",
                "Listed in the official SHRM Michigan professional chapter directory: https://www.mishrm.org/Chapters",
            ),
            (
                "SHRM Greater Lansing",
                "Local/State Chapter",
                "Lansing",
                "Local SHRM chapter serving HR professionals in the Greater Lansing area.",
                "https://www.greaterlansingshrm.com/",
                "Listed in the official SHRM Michigan professional chapter directory: https://www.mishrm.org/Chapters",
            ),
            (
                "SHRM Livingston County",
                "Local/State Chapter",
                "Brighton and Howell",
                "Local SHRM chapter serving Livingston County and the Brighton-Howell area.",
                "https://livingstonshrm.org/",
                "Listed in the official SHRM Michigan professional chapter directory: https://www.mishrm.org/Chapters",
            ),
            (
                "SHRM Kalamazoo",
                "Local/State Chapter",
                "Kalamazoo",
                "Local SHRM chapter serving HR professionals in the Kalamazoo area.",
                "https://www.khrma.org/",
                "Listed in the official SHRM Michigan professional chapter directory: https://www.mishrm.org/Chapters",
            ),
            (
                "SHRM SCHRMA Michigan",
                "Local/State Chapter",
                "Jackson",
                "Local SHRM chapter serving the Jackson area.",
                "https://www.schrmajax.org/",
                "Listed in the official SHRM Michigan professional chapter directory: https://www.mishrm.org/Chapters",
            ),
            (
                "U.S. Department of Labor Wage and Hour Division",
                "Employment Law & Compliance",
                "National",
                "Official compliance assistance covering FLSA wages and overtime, FMLA, child labor, workplace posters, and employer guidance.",
                "https://www.dol.gov/agencies/whd/compliance-assistance",
                "Official U.S. Department of Labor compliance assistance page checked: https://www.dol.gov/agencies/whd/compliance-assistance",
            ),
            (
                "Equal Employment Opportunity Commission",
                "Employment Law & Compliance",
                "National",
                "Federal employment discrimination guidance, employer technical assistance, and information about EEO obligations.",
                "https://www.eeoc.gov/employers",
                "Official EEOC employer resources page checked: https://www.eeoc.gov/employers",
            ),
            (
                "National Labor Relations Board",
                "Employment Law & Compliance",
                "National",
                "Federal labor relations agency resources covering employee rights, collective bargaining, and employer obligations under the NLRA.",
                "https://www.nlrb.gov/",
                "Official National Labor Relations Board website checked: https://www.nlrb.gov/",
            ),
            (
                "Michigan Department of Labor and Economic Opportunity",
                "Employment Law & Compliance",
                "Michigan",
                "Michigan state labor and employment information, workplace rights, wage and hour topics, and agency services.",
                "https://www.michigan.gov/leo",
                "Official State of Michigan LEO website checked: https://www.michigan.gov/leo",
            ),
            (
                "U.S. Bureau of Labor Statistics Occupational Employment and Wage Statistics",
                "Compensation & Workforce Data",
                "National",
                "Occupational employment and wage estimates useful for compensation benchmarking and labor-market research.",
                "https://www.bls.gov/oes/",
                "Official U.S. Bureau of Labor Statistics OEWS program page checked: https://www.bls.gov/oes/",
            ),
            (
                "O*NET Online",
                "HR Knowledge & Research",
                "National",
                "Occupational profiles, work activities, skills, knowledge, and job analysis information useful for role design and career planning.",
                "https://www.onetonline.org/",
                "Official O*NET Online resource checked: https://www.onetonline.org/",
            ),
            (
                "SHRM HR Jobs",
                "HR Job Board",
                "National",
                "Human resources job board and career resources from the Society for Human Resource Management.",
                "https://www.shrm.org/careers",
                "Official SHRM careers page checked: https://www.shrm.org/careers",
            ),
            (
                "SHRM Learning and Development",
                "Education & Training",
                "National",
                "Professional education, learning programs, webinars, and development opportunities for HR practitioners.",
                "https://www.shrm.org/learningandcareer",
                "Official SHRM learning and career page checked: https://www.shrm.org/learningandcareer",
            ),
        ]
        c.executemany(
            """INSERT OR IGNORE INTO hr_resources
               (name, resource_type, region, description, url,
                verification_status, verification_evidence, verified_at)
               VALUES (?, ?, ?, ?, ?, 'verified', ?, ?)""",
            [(*item, seed_verified_at) for item in starter_resources]
        )

        c.execute("""CREATE TABLE IF NOT EXISTS employer_scan_history (
            platform TEXT NOT NULL,
            token TEXT NOT NULL,
            company TEXT,
            last_checked TEXT,
            status TEXT,
            listings_found INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            PRIMARY KEY (platform, token)
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS employer_scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT NOT NULL,
            token TEXT NOT NULL,
            company TEXT,
            checked_at TEXT NOT NULL,
            status TEXT,
            listings_found INTEGER NOT NULL DEFAULT 0,
            error TEXT
        )""")

        init_scan_accounting_schema(c)

        existing = {r['name'] for r in c.execute("PRAGMA table_info(jobs)")}
        for name, definition in [
            ('is_saved', 'INTEGER NOT NULL DEFAULT 0'),
            ('application_status', "TEXT NOT NULL DEFAULT 'Interested'"),
            ('application_date', 'TEXT'),
            ('follow_up_date', 'TEXT'),
            ('application_notes', 'TEXT'),

            ('posted_date', 'TEXT'),
            ('posted_at', 'TEXT'),
            ('discovered_at', 'TEXT'),
            ('source_type', 'TEXT'),
            ('relocation_status', 'TEXT'),
            ('relocation_evidence', 'TEXT'),
            ('visa_sponsorship_status', 'TEXT'),
            ('visa_evidence', 'TEXT'),
            ('work_location', 'TEXT'),
            ('contract_duration_weeks', 'REAL'),
            ('weekly_hours', 'REAL'),
            ('annualized_min', 'REAL'),
            ('annualized_max', 'REAL'),
            ('contract_total_min', 'REAL'),
            ('contract_total_max', 'REAL'),
            ('canonical_url', 'TEXT'),
            ('discovery_platform', 'TEXT'),
            ('discovery_token', 'TEXT'),
            ('missing_scan_count', 'INTEGER NOT NULL DEFAULT 0'),
            ('is_active', 'INTEGER NOT NULL DEFAULT 1'),
            ('last_seen_at', 'TEXT'),
        ]:
            if name not in existing:
                c.execute(f'ALTER TABLE jobs ADD COLUMN {name} {definition}')

        # Keep expansion intelligence in its own additive tables.
        init_expansion_schema(c)

        # Associate previously discovered listings with their employer boards.
        histories = c.execute(
            'SELECT platform, token, company FROM employer_scan_history'
        ).fetchall()

        history_lookup = {
            (str(r['platform']).lower(), str(r['company']).strip().lower()): r['token']
            for r in histories
        }

        existing_discovered = c.execute(
            """SELECT id, source FROM jobs
               WHERE discovery_platform IS NULL
                 AND source_type='Direct employer API'"""
        ).fetchall()

        for row in existing_discovered:
            source = str(row['source'] or '')
            for platform in ('greenhouse', 'lever', 'ashby', 'smartrecruiters'):
                prefix = {
                    'greenhouse': 'Greenhouse: ',
                    'lever': 'Lever: ',
                    'ashby': 'Ashby: ',
                    'smartrecruiters': 'SmartRecruiters: '
                }[platform]

                if source.startswith(prefix):
                    company = source[len(prefix):].strip().lower()
                    token = history_lookup.get((platform, company))
                    if token:
                        c.execute(
                            """UPDATE jobs
                               SET discovery_platform=?, discovery_token=?
                               WHERE id=?""",
                            (platform, token, row['id'])
                        )
                    break

        # Backfill normalized URLs for existing listings.
        existing_urls = c.execute(
            'SELECT id, url FROM jobs WHERE url IS NOT NULL AND url != ""'
        ).fetchall()

        for existing_job in existing_urls:
            normalized_url = canonical_job_url(existing_job['url'])
            if normalized_url:
                c.execute(
                    'UPDATE jobs SET canonical_url=? WHERE id=?',
                    (normalized_url, existing_job['id'])
                )

        # Re-score existing listings with the current rules.
        rows = c.execute('SELECT * FROM jobs').fetchall()
        for row in rows:
            ev = evaluate_job(dict(row))
            c.execute('''UPDATE jobs SET score=?, decision=?, salary_status=?,
                         reasons=?, gaps=? WHERE id=?''', (
                ev.score, ev.decision, ev.salary_status,
                json.dumps(ev.reasons), json.dumps(ev.missing_or_unclear),
                row['id']
            ))


def blocked_source(source, url):
    host = (urlparse(url or '').hostname or '').lower()
    source_text = (source or '').lower()
    return any(
        host == domain or host.endswith('.' + domain)
        for domain in BLOCKED_DOMAINS
    ) or 'craigslist' in source_text


def support_confirmed(status, evidence):
    affirmative = {
        "yes", "confirmed", "offered", "available",
        "explicit", "explicitly offered"
    }
    return (
        str(status or "").strip().lower() in affirmative
        and bool(str(evidence or "").strip())
    )


def location_priority(job):
    """Rank locations using the user's preferred geographic hierarchy."""
    loc = str(job.get("location") or "").lower()
    work = str(job.get("work_location") or "").lower()
    combined = loc + " " + work

    # Explicit Any State / Work-at-Home roles take precedence over
    # the nominal city shown by some employer feeds.
    remote_any_state = (
        ("any state" in combined or "any city" in combined)
        and ("remote" in combined or "work from home" in combined)
    )
    if remote_any_state:
        us_confirmed = any(term in combined for term in (
            "united states", "usa", "u.s."
        ))
        if us_confirmed:
            return 10, "U.S. remote: eligibility stated"
        return 13, "Hold: confirm U.S. remote-work eligibility"

    def has_state_abbreviation(states):
        pattern = r",\s*(" + "|".join(states) + r")\b"
        return bool(re.search(pattern, loc, re.IGNORECASE))

    # 1. Michigan
    # Michigan has four internal geographic priority levels.
    grand_rapids = (
        "grand rapids", "kentwood", "wyoming, mi",
        "walker, mi", "grandville", "zeeland",
        "coopersville", "hudsonville", "holland, mi",
        "allendale", "jenison", "comstock park",
        "ada, mi", "lowell, mi", "byron center"
    )
    if any(x in loc for x in grand_rapids):
        return 0, "Michigan: Grand Rapids"

    # Howell and west, including the Lansing and Jackson areas.
    metro_lansing = ('lansing', 'east lansing', 'okemos', 'haslett', 'holt', 'dewitt, mi', 'howell', 'brighton', 'jackson', 'albion', 'marshall, mi', 'charlotte, mi', 'eaton rapids', 'grand ledge', 'portland, mi', 'ionia', 'st. johns, mi')
    if any(x in loc for x in metro_lansing):
        return 1, "Michigan: Metro Lansing"

    # East of Brighton, including Ann Arbor and Metro Detroit.
    metro_detroit = ('ann arbor', 'ypsilanti', 'detroit', 'dearborn', 'royal oak', 'novi', 'livonia', 'troy, mi', 'southfield', 'farmington hills', 'sterling heights', 'warren, mi', 'auburn hills', 'pontiac, mi', 'rochester hills', 'romulus', 'canton, mi', 'westland', 'shelby township', 'flint')
    if any(x in loc for x in metro_detroit):
        return 2, "Michigan: Metro Detroit"

    michigan_names = (
        "michigan", "muskegon", "saginaw", "midland",
        "bay city", "traverse city", "marquette", "petoskey",
        "cheboygan", "alpena", "cadillac"
    )
    if (
        any(x in loc for x in michigan_names)
        or has_state_abbreviation(("MI",))
    ):
        return 3, "Michigan: Other"

    # 2. Chicago and surrounding Chicagoland communities
    chicago = (
        "chicago", "evanston", "naperville", "schaumburg",
        "oak brook", "aurora, il", "elgin, il", "wheaton",
        "downers grove", "arlington heights", "des plaines",
        "tinley park", "rosemont", "joliet", "bolingbrook",
        "orland park", "oak lawn", "palatine", "skokie"
    )
    if any(x in loc for x in chicago):
        return 4, "Chicagoland"

    # 3. Indiana and Ohio
    indiana_ohio = (
        "indiana", "ohio", "indianapolis", "fort wayne",
        "south bend", "evansville", "bloomington, in",
        "columbus", "cleveland", "cincinnati", "dayton",
        "toledo", "akron", "youngstown"
    )
    if (
        any(x in loc for x in indiana_ohio)
        or has_state_abbreviation(("IN", "OH"))
    ):
        return 5, "Indiana and Ohio"

    # 4. Wisconsin
    wisconsin = (
        "wisconsin", "milwaukee", "madison", "green bay",
        "kenosha", "racine", "appleton", "waukesha"
    )
    if any(x in loc for x in wisconsin) or has_state_abbreviation(("WI",)):
        return 6, "Wisconsin"

    # 5. Minnesota
    minnesota = (
        "minnesota", "minneapolis", "st. paul", "saint paul",
        "rochester, mn", "duluth", "bloomington, mn"
    )
    if any(x in loc for x in minnesota) or has_state_abbreviation(("MN",)):
        return 7, "Minnesota"

    # 6. Pittsburgh, Louisville, and Lexington
    next_markets = (
        "pittsburgh", "pennsylvania", "louisville",
        "lexington", "kentucky"
    )
    if any(x in loc for x in next_markets) or has_state_abbreviation(("PA", "KY")):
        return 8, "Pittsburgh, Louisville, and Lexington"

    # 7. More distant Midwest markets
    outer_midwest = (
        "omaha", "nebraska", "kansas city", "kansas",
        "des moines", "iowa", "missouri", "st. louis",
        "saint louis", "north dakota", "south dakota",
        "fargo", "sioux falls", "topeka", "wichita",
        "springfield, mo", "peoria", "rockford"
    )
    if (
        any(x in loc for x in outer_midwest)
        or has_state_abbreviation(("NE", "KS", "IA", "MO", "ND", "SD"))
        or has_state_abbreviation(("IL",))
    ):
        return 9, "Other Midwest"

    international_terms = (
        "canada", "united kingdom", "england", "scotland",
        "ireland", "germany", "france", "netherlands", "australia",
        "new zealand", "singapore", "europe", "sweden", "denmark",
        "switzerland", "japan"
    )
    is_international = (
        any(x in combined for x in international_terms)
        or bool(re.search(r"\buk\b", combined))
    )

    if is_international:
        if support_confirmed(
            job.get("visa_sponsorship_status"), job.get("visa_evidence")
        ):
            return 12, "International: visa sponsorship evidenced"
        return 13, "Exclude: visa sponsorship not verified"

    is_remote = "remote" in combined or "work from home" in combined
    remote_us_terms = (
        "united states", "usa", "u.s.", "us only",
        "remote us", "us remote", "remote, us",
        "remote - us", "remote, united states",
        "remote (us)", "united states -remote"
    )
    remote_us = (
        any(term in combined for term in remote_us_terms)
        or work.strip() == "us"
    )

    if is_remote:
        if remote_us:
            return 10, "U.S. remote: eligibility stated"
        return 13, "Hold: confirm U.S. remote-work eligibility"

    if support_confirmed(
        job.get("relocation_status"), job.get("relocation_evidence")
    ):
        return 11, "U.S. relocation: assistance evidenced"

    return 13, "Exclude: relocation assistance not verified"


def _posting_now(now=None):
    if now is None:
        return datetime.now().astimezone()
    if now.tzinfo is None:
        return now.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return now


def _parse_posting_datetime(value, now=None):
    if not value:
        return None

    current = _posting_now(now)
    text = str(value).strip()
    folded = text.casefold()

    if folded in {"just now", "just posted", "today"}:
        return current
    if folded == "yesterday":
        return current - timedelta(days=1)

    relative = re.search(
        r"(\d+)\+?\s*(minute|min|hour|hr|day|week|month)s?\s+ago",
        folded
    )
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2)
        multipliers = {
            "minute": 1, "min": 1, "hour": 60, "hr": 60,
            "day": 1440, "week": 10080, "month": 43200
        }
        return current - timedelta(minutes=amount * multipliers[unit])

    parsed = None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        for fmt in (
            "%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y",
            "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d"
        ):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue

    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=current.tzinfo)
    if parsed > current + timedelta(days=1):
        return None
    return parsed


def posting_age_minutes(value, now=None):
    current = _posting_now(now)
    posted = _parse_posting_datetime(value, current)
    if posted is None:
        return None

    age = (current - posted).total_seconds() / 60
    if age < -1440:
        return None
    return max(0, age)


def is_fast_track_job(job):
    """Strong, actionable posting discovered within the last 24 hours.

    Requires a trustworthy publication timestamp and a secure employer link;
    recent discovery alone never makes a job Fast Track.
    """
    # Only an exact, timezone-aware source timestamp qualifies. A date-only
    # value must never be treated as midnight and mistaken for a fresh post.
    posted_at = job.get('posted_at')
    age = posting_age_minutes(posted_at) if posted_at else None
    if age is None or age > 24 * 60:
        return False
    if job.get('is_active') != 1 or job.get('queue') != 'actionable':
        return False
    if job.get('decision') not in {'strong_match', 'qualified'}:
        return False
    parsed = urlparse(str(job.get('url') or '').strip())
    return (
        parsed.scheme == 'https'
        and bool(parsed.hostname)
        and not parsed.username
        and not parsed.password
    )


def is_first_look_job(job):
    """A Fast Track job published within the first 12 hours."""
    if not is_fast_track_job(job):
        return False
    posted_at = job.get('posted_at')
    age = posting_age_minutes(posted_at) if posted_at else None
    return age is not None and age <= 12 * 60


def posted_sort_value(value):
    age = posting_age_minutes(value)
    return date.min if age is None else date.today()



def _dashboard_now():
    # Single clock for dashboard classification; tests replace this hook.
    return _posting_now()


def dashboard_age_days(value, now):
    # Whole calendar days since the posting date, or None when unverifiable.
    posted = _parse_posting_datetime(value, now)
    if posted is None:
        return None
    return calendar_age_days(posted, now)


@app.url_defaults
def preserve_dashboard_queue(endpoint, values):
    # Carry the selected queue through queue navigation, but never let it
    # override an explicit classic listing filter such as Inactive or Stale.
    classic_filter_names = ('lifecycle', 'decision', 'application', 'saved')
    classic_filter_requested = any(
        values.get(name) or request.args.get(name)
        for name in classic_filter_names
    )
    if (
        endpoint == 'index'
        and 'queue' not in values
        and not classic_filter_requested
    ):
        queue = getattr(g, 'dashboard_queue', '')
        if queue:
            values['queue'] = queue


def contract_estimates(job):
    """Return transparent contract estimates, or None when data is insufficient."""
    title = str(job.get('title', '') or '').lower()
    employment = str(job.get('employment_type', '') or '').lower()
    description = str(job.get('description', '') or '')
    salary = str(job.get('salary', '') or '').lower()

    contract_employment = bool(re.search(
        r'\b(?:contract|contractor|temporary|temp|fixed[- ]term)\b',
        employment
    ))
    contract_title = bool(re.search(
        r'\bcontractor\b|\bcontract\s+(?:hr|human resources|talent|recruit|people)\b',
        title
    ))
    contract_description = bool(re.search(
        r'\b(?:contract|temporary|fixed[- ]term)\s+(?:position|role|employment)\b'
        r'|\b(?:position|role|employment)\s+is\s+(?:a\s+)?(?:contract|temporary|fixed[- ]term)\b'
        r'|\bon\s+a\s+contract\s+basis\b'
        r'|\b\d+(?:\.\d+)?\s*[- ]?\s*(?:weeks?|wks?|months?|mos?|years?|yrs?)\s*(?:long\s+)?contract\b',
        description.lower()
    ))
    structured_duration = str(job.get('contract_duration', '') or '').strip()

    if not (
        contract_employment or contract_title or contract_description
        or structured_duration
    ):
        return {}

    # Do not calculate estimates from foreign-currency amounts.
    if re.search(r'\b(?:eur|gbp|cad|aud|nzd|sgd)\b|[€£]', salary):
        return {}

    # Remove separately identified bonus and incentive amounts.
    salary_base = re.sub(
        r'\s*(?:\+\s*)?\$?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:k|%)?\s*(?:(?:sign[- ]on|annual)\s+)?(?=(?:bonus|commission|ote)\b)',
        '',
        salary
    )
    salary_base = re.split(
        r'\b(?:bonus|commission|ote|on[- ]target earnings|incentive pay)\b',
        salary_base,
        maxsplit=1
    )[0].replace(',', '')

    if _salary_range_is_reversed(salary_base):
        return {}

    amounts = []
    for match in re.finditer(
        r'(?<![a-z])\$?\s*(\d+(?:\.\d+)?)\s*(k)?',
        salary_base
    ):
        value = float(match.group(1))
        if match.group(2):
            value *= 1000
        amounts.append(value)

    if not amounts:
        return {}

    low, high = min(amounts), max(amounts)

    # Only treat a duration as contract length when it is explicitly
    # connected to the contract. General experience requirements elsewhere
    # in the description must never become contract duration.
    duration_patterns = (
        r'\b(\d+(?:\.\d+)?)\s*[- ]?\s*(weeks?|wks?|months?|mos?|years?|yrs?)\s*(?:long\s+)?contract\b',
        r'\bcontract\s+(?:for|lasting)\s+(\d+(?:\.\d+)?)\s*[- ]?\s*(weeks?|wks?|months?|mos?|years?|yrs?)\b',
        r'\bcontract\s+(?:duration|term)\s*(?:of|is|:)?\s*(\d+(?:\.\d+)?)\s*[- ]?\s*(weeks?|wks?|months?|mos?|years?|yrs?)\b',
        r'\b(?:duration|term)\s+of\s+(?:the\s+)?contract\s*(?:is|:)?\s*(\d+(?:\.\d+)?)\s*[- ]?\s*(weeks?|wks?|months?|mos?|years?|yrs?)\b',
    )
    duration_match = None
    if structured_duration:
        duration_match = re.search(
            r'(\d+(?:\.\d+)?)\s*[- ]?\s*(weeks?|wks?|months?|mos?|years?|yrs?)',
            structured_duration.lower()
        )
    else:
        for pattern in duration_patterns:
            duration_match = re.search(pattern, description.lower())
            if duration_match:
                break

    duration_weeks = None
    if duration_match:
        duration_value = float(duration_match.group(1))
        unit = duration_match.group(2)

        if unit.startswith(('week', 'wk')):
            duration_weeks = duration_value
        elif unit.startswith(('month', 'mo')):
            duration_weeks = duration_value * 52 / 12
        else:
            duration_weeks = duration_value * 52

        if duration_weeks <= 0 or duration_weeks > 520:
            duration_weeks = None

    # Weekly hours may be supplied directly or found in the description.
    hours_value = job.get('weekly_hours')
    try:
        hours = float(hours_value) if str(hours_value or '').strip() else None
    except (TypeError, ValueError):
        hours = None

    if hours is None:
        hours_match = re.search(
            r'(\d+(?:\.\d+)?)\s*(?:hours|hrs|hr)\s*(?:per|a|/)\s*week',
            description.lower()
        )
        if hours_match:
            hours = float(hours_match.group(1))

    is_hourly = bool(re.search(
        r'/\s*(?:hour|hr)\b|\b(?:hourly|per hour|an hour)\b',
        salary
    ))
    is_weekly = bool(re.search(r'/\s*week\b|\bper week\b|\bweekly pay\b', salary))
    is_monthly = bool(re.search(r'/\s*month\b|\bper month\b|\bmonthly pay\b', salary))

    if is_hourly:
        if hours is None:
            # Do not invent a 40-hour schedule for hourly contract estimates.
            return {}

        if hours <= 0 or hours > 168:
            return {}

        annual_factor = hours * 52
        total_factor = hours * duration_weeks if duration_weeks is not None else None

    elif is_weekly:
        annual_factor = 52
        total_factor = duration_weeks

    elif is_monthly:
        annual_factor = 12
        total_factor = duration_weeks / (52 / 12) if duration_weeks is not None else None

    else:
        annual_factor = 1
        total_factor = duration_weeks / 52 if duration_weeks is not None else None

    return {
        'contract_duration_weeks': round(duration_weeks, 2) if duration_weeks is not None else None,
        'weekly_hours': hours,
        'annualized_min': round(low * annual_factor, 2),
        'annualized_max': round(high * annual_factor, 2),
        'contract_total_min': round(low * total_factor, 2) if total_factor is not None else None,
        'contract_total_max': round(high * total_factor, 2) if total_factor is not None else None,
    }

def save_job(job):
    title, url = normalized_listing_fields(job)
    if not title or not is_valid_http_url(url):
        return 'invalid'

    job = dict(job)
    job['title'] = title
    job['url'] = url
    source = job.get('source', 'CSV import')

    if blocked_source(source, url):
        return 'blocked'

    if is_internship_job(job):
        return 'internship'

    existing_salary = str(job.get('salary') or '').strip()
    generic_salary_values = {
        'competitive',
        'competitive salary',
        'market rate',
        'market competitive',
        'not disclosed',
        'undisclosed',
        'not specified',
        'unknown',
        'n/a',
        'na',
        '-'
    }

    if existing_salary.lower() in generic_salary_values:
        extracted_salary = extract_description_salary(
            job.get('description')
        )
        if extracted_salary:
            job = dict(job)
            job['salary'] = extracted_salary
    elif not existing_salary:
        extracted_salary = extract_description_salary(
            job.get('description')
        )
        if extracted_salary:
            job = dict(job)
            job['salary'] = extracted_salary

    ev = evaluate_job(job)
    estimates = contract_estimates(job)
    normalized_url = canonical_job_url(url)

    with db() as c:
        if normalized_url:
            duplicate = c.execute(
                'SELECT * FROM jobs WHERE canonical_url=? LIMIT 1',
                (normalized_url,)
            ).fetchone()

            if duplicate:
                if job.get('_discovery_platform') and job.get('_discovery_token'):
                    c.execute(
                        """UPDATE jobs SET
                           discovery_platform=?, discovery_token=?,
                           missing_scan_count=0, is_active=1, last_seen_at=?
                           WHERE id=?""",
                        (
                            job['_discovery_platform'],
                            job['_discovery_token'],
                            datetime.now().astimezone().isoformat(timespec='seconds'),
                            duplicate['id']
                        )
                    )

                merged = dict(duplicate)
                changed = False

                for field in (
                    'description', 'salary', 'employment_type',
                    'posted_date', 'posted_at', 'location', 'work_location',
                    'weekly_hours'
                ):
                    incoming = str(job.get(field) or '').strip()
                    existing = str(merged.get(field) or '').strip()

                    if field == 'salary':
                        existing_is_generic = (
                            not existing
                            or existing.lower() in generic_salary_values
                        )
                        incoming_is_actual = (
                            bool(incoming)
                            and incoming.lower() not in generic_salary_values
                        )

                        if existing_is_generic and incoming_is_actual:
                            merged[field] = incoming
                            changed = True

                    elif incoming and not existing:
                        merged[field] = incoming
                        changed = True

                if not changed:
                    return 'duplicate'

                updated_ev = evaluate_job(merged)
                updated_estimates = contract_estimates(merged)

                c.execute("""UPDATE jobs SET
                    description=?, salary=?, employment_type=?,
                    posted_date=?,
                    posted_at=COALESCE(NULLIF(?, ''), posted_at),
                    location=?, work_location=?,
                    discovered_at=COALESCE(NULLIF(discovered_at, ''), ?),
                    score=?, decision=?, salary_status=?,
                    reasons=?, gaps=?,
                    contract_duration_weeks=?, weekly_hours=?,
                    annualized_min=?, annualized_max=?,
                    contract_total_min=?, contract_total_max=?
                    WHERE id=?""", (
                    merged.get('description', ''),
                    merged.get('salary', ''),
                    merged.get('employment_type', ''),
                    merged.get('posted_date', ''),
                    merged.get('posted_at', ''),
                    merged.get('location', ''),
                    merged.get('work_location', ''),
                    job.get('_discovered_at') or None,
                    updated_ev.score,
                    updated_ev.decision,
                    updated_ev.salary_status,
                    json.dumps(updated_ev.reasons),
                    json.dumps(updated_ev.missing_or_unclear),
                    updated_estimates.get('contract_duration_weeks'),
                    merged.get('weekly_hours'),
                    updated_estimates.get('annualized_min'),
                    updated_estimates.get('annualized_max'),
                    updated_estimates.get('contract_total_min'),
                    updated_estimates.get('contract_total_max'),
                    merged['id']
                ))

                return 'updated'

        insert_result = c.execute("""INSERT OR IGNORE INTO jobs
        (title,company,location,salary,employment_type,source,url,canonical_url,description,
         score,decision,salary_status,reasons,gaps,posted_date,posted_at,discovered_at,source_type,
         relocation_status,relocation_evidence,visa_sponsorship_status,
         visa_evidence,work_location,contract_duration_weeks,weekly_hours,
         annualized_min,annualized_max,contract_total_min,contract_total_max)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            job.get('title',''), job.get('company',''),
            job.get('location',''), job.get('salary',''),
            job.get('employment_type',''), source, url, normalized_url,
            job.get('description',''), ev.score, ev.decision,
            ev.salary_status, json.dumps(ev.reasons),
            json.dumps(ev.missing_or_unclear),
            job.get('posted_date',''),
            job.get('posted_at',''),
            job.get('_discovered_at',''),
            job.get('source_type',''),
            job.get('relocation_status',''),
            job.get('relocation_evidence',''),
            job.get('visa_sponsorship_status',''),
            job.get('visa_evidence',''),
            job.get('work_location',''),
            estimates.get('contract_duration_weeks'),
            (
                job.get('weekly_hours')
                if job.get('weekly_hours') not in (None, '')
                else estimates.get('weekly_hours')
            ),
            estimates.get('annualized_min'),
            estimates.get('annualized_max'),
            estimates.get('contract_total_min'),
            estimates.get('contract_total_max')
        ))
        if insert_result.rowcount:
            if job.get('_discovery_platform') and job.get('_discovery_token'):
                c.execute(
                    """UPDATE jobs SET
                       discovery_platform=?, discovery_token=?,
                       missing_scan_count=0, is_active=1, last_seen_at=?
                       WHERE id=?""",
                    (
                        job['_discovery_platform'],
                        job['_discovery_token'],
                        datetime.now().astimezone().isoformat(timespec='seconds'),
                        insert_result.lastrowid
                    )
                )
            return 'saved'

        return 'duplicate'


@app.route('/')
def index():
    decision = request.args.get('decision', '')
    application_filter = request.args.get('application', '')
    allowed_application_filters = {
        'Interested', 'Preparing Application', 'Applied',
        'Interviewing', 'Offer', 'Rejected', 'Withdrawn'
    }
    if application_filter not in allowed_application_filters:
        application_filter = ''

    saved_filter = request.args.get('saved', '')
    if saved_filter not in {'', '1', '0'}:
        saved_filter = ''

    search_query = request.args.get('q', '').strip()
    sort_order = request.args.get('sort', 'recommended')
    if sort_order not in {'recommended', 'newest', 'salary', 'score', 'location', 'application'}:
        sort_order = 'recommended'
    lifecycle_filter = request.args.get('lifecycle', 'active')
    if lifecycle_filter not in {'active', 'missing', 'inactive', 'stale', 'all'}:
        lifecycle_filter = 'active'

    # No explicit queue and no classic filter: show the actionable shortlist.
    # Any classic filter keeps the previous listing behavior unchanged.
    requested_queue = request.args.get('queue', '')
    if requested_queue not in ALL_QUEUE_KEYS:
        requested_queue = ''
    classic_filters_requested = any(
        request.args.get(name)
        for name in ('lifecycle', 'decision', 'application', 'saved', 'q')
    )
    if requested_queue:
        selected_queue = requested_queue
    elif classic_filters_requested:
        selected_queue = ''
    else:
        selected_queue = 'actionable'
    selected_queue = reconcile_queue_with_stage(
        selected_queue, application_filter
    )
    g.dashboard_queue = selected_queue
    dashboard_now = _dashboard_now()

    try:
        page = max(1, int(request.args.get('page', 1)))
    except (TypeError, ValueError):
        page = 1

    try:
        page_size = int(request.args.get('page_size', 20))
    except (TypeError, ValueError):
        page_size = 20
    if page_size not in {10, 20, 25, 50}:
        page_size = 20

    with db() as c:
        if decision == 'salary_overlap_review':
            rows = c.execute(
                "SELECT * FROM jobs WHERE salary_status='overlap'"
            ).fetchall()
        elif decision == 'salary_verification':
            rows = c.execute(
                "SELECT * FROM jobs WHERE salary_status='verify'"
            ).fetchall()
        elif decision:
            rows = c.execute(
                'SELECT * FROM jobs WHERE decision=?', (decision,)
            ).fetchall()
        else:
            rows = c.execute('SELECT * FROM jobs').fetchall()
        # Unfiltered record set captured before any in-memory filter rebinds
        # rows; without a decision filter it also serves the queue counts.
        full_rows = None if decision else rows

        lifecycle_counts = {
            'active': 0,
            'missing': 0,
            'inactive': 0,
            'stale': 0
        }

        lifecycle_rows = c.execute(
            """SELECT
                 SUM(CASE WHEN is_active=1 THEN 1 ELSE 0 END) AS active,
                 SUM(CASE WHEN is_active=1 AND discovery_platform IS NOT NULL
                               AND missing_scan_count=1 THEN 1 ELSE 0 END) AS missing,
                 SUM(CASE WHEN is_active=0 THEN 1 ELSE 0 END) AS inactive
               FROM jobs"""
        ).fetchone()

        for key in ('active', 'missing', 'inactive'):
            lifecycle_counts[key] = lifecycle_rows[key] or 0

        stale_posting_rows = c.execute(
            "SELECT posted_date, posted_at FROM jobs WHERE is_active=1"
        ).fetchall()

        lifecycle_counts['stale'] = sum(
            1 for row in stale_posting_rows
            if (
                (age := posting_age_minutes(row['posted_at'] or row['posted_date'])) is not None
                and age > 45 * 1440
            )
        )

        if selected_queue:
            # Queue views classify every record, listing state included.
            pass
        elif lifecycle_filter == 'active':
            rows = [r for r in rows if r['is_active'] == 1]
        elif lifecycle_filter == 'missing':
            rows = [
                r for r in rows
                if r['is_active'] == 1
                and r['discovery_platform'] is not None
                and r['missing_scan_count'] == 1
            ]
        elif lifecycle_filter == 'inactive':
            rows = [r for r in rows if r['is_active'] == 0]
        elif lifecycle_filter == 'stale':
            rows = [r for r in rows if r['is_active'] == 1]

        if saved_filter:
            saved_value = int(saved_filter)
            rows = [
                row for row in rows
                if row['is_saved'] == saved_value
            ]

        if application_filter:
            rows = [
                row for row in rows
                if (row['application_status'] or 'Interested') == application_filter
            ]

        saved_count = c.execute(
            'SELECT COUNT(*) FROM jobs WHERE is_saved=1'
        ).fetchone()[0]
        if full_rows is not None:
            classified_rows = full_rows
        else:
            # A decision filter narrows the display only. Queue counts stay
            # global, so read just the columns classification needs.
            classified_rows = c.execute(
                'SELECT id, is_saved, application_status, is_active, '
                'decision, salary_status, gaps, posted_date, location, '
                'work_location, visa_sponsorship_status, visa_evidence, '
                'relocation_status, relocation_evidence FROM jobs'
            ).fetchall()

        application_counts = {
            r['application_status']: r['n']
            for r in c.execute(
                """SELECT COALESCE(NULLIF(application_status, ''), 'Interested')
                   AS application_status, COUNT(*) n
                   FROM jobs GROUP BY COALESCE(NULLIF(application_status, ''), 'Interested')"""
            )
        }


        applications_sent = c.execute(
            """SELECT COUNT(*) FROM jobs
               WHERE application_date IS NOT NULL
                 AND TRIM(application_date) != ''"""
        ).fetchone()[0]
        interviewed_applications = c.execute(
            """SELECT COUNT(DISTINCT j.id)
               FROM jobs j
               JOIN application_events e ON e.job_id=j.id
               WHERE j.application_date IS NOT NULL
                 AND TRIM(j.application_date) != ''
                 AND e.event_type IN ('interview', 'phone_screen')
                 AND COALESCE(e.event_status, '') != 'cancelled'
                 AND e.event_date IS NOT NULL
                 AND date(e.event_date) >= date(j.application_date)"""
        ).fetchone()[0]
        offers_received = c.execute(
            """SELECT COUNT(*) FROM jobs
               WHERE application_date IS NOT NULL
                 AND TRIM(application_date) != ''
                 AND application_status='Offer'"""
        ).fetchone()[0]
        average_days_row = c.execute(
            """WITH first_interviews AS (
                   SELECT e.job_id, MIN(date(e.event_date)) AS first_interview_date
                   FROM application_events e
                   WHERE e.event_type IN ('interview', 'phone_screen')
                     AND COALESCE(e.event_status, '') != 'cancelled'
                     AND e.event_date IS NOT NULL
                   GROUP BY e.job_id
               )
               SELECT AVG(
                   julianday(f.first_interview_date) - julianday(j.application_date)
               )
               FROM jobs j
               JOIN first_interviews f ON f.job_id=j.id
               WHERE j.application_date IS NOT NULL
                 AND TRIM(j.application_date) != ''
                 AND date(j.application_date) IS NOT NULL
                 AND f.first_interview_date >= date(j.application_date)"""
        ).fetchone()[0]
        job_search_metrics = {
            "applications_sent": applications_sent,
            "interviewed": interviewed_applications,
            "offers": offers_received,
            "interview_rate": round(
                interviewed_applications * 100 / applications_sent, 1
            ) if applications_sent else None,
            "average_days_to_interview": round(average_days_row, 1)
            if average_days_row is not None else None
        }

        counts = {
            r['decision']: r['n']
            for r in c.execute(
                'SELECT decision,COUNT(*) n FROM jobs GROUP BY decision'
            )
        }
        salary_counts = {
            r['salary_status']: r['n']
            for r in c.execute(
                'SELECT salary_status,COUNT(*) n FROM jobs GROUP BY salary_status'
            )
        }

        follow_up_rows = c.execute(
            """SELECT id, title, company, follow_up_date, application_status
               FROM jobs
               WHERE follow_up_date IS NOT NULL
                 AND TRIM(follow_up_date) != ''"""
        ).fetchall()
        follow_up_history = c.execute(
            """SELECT h.id, h.job_id, h.job_title, h.company, h.action,
                      h.previous_due_date, h.new_due_date, h.recorded_at,
                      j.id AS current_job_id
               FROM follow_up_history h
               LEFT JOIN jobs j ON j.id = h.job_id
               ORDER BY h.recorded_at DESC, h.id DESC
               LIMIT 20"""
        ).fetchall()
        upcoming_interviews = c.execute(
            """SELECT e.id, e.job_id, e.event_type, e.title, e.notes,
                      e.event_date, e.event_time, e.event_location,
                      e.event_format, c.name AS contact_name,
                      c.role AS contact_role, j.title AS job_title, j.company,
                      j.application_status,
                      p.completed_tasks AS prep_completed_tasks,
                      COALESCE(
                          e.event_status,
                          CASE WHEN e.event_date < ? THEN 'completed' ELSE 'scheduled' END
                      ) AS event_status
               FROM application_events e
               JOIN jobs j ON j.id = e.job_id
               LEFT JOIN job_contacts c
                 ON c.id=e.contact_id AND c.job_id=e.job_id
               LEFT JOIN interview_preparations p
                 ON p.event_id=e.id AND p.job_id=e.job_id
               WHERE e.event_type IN ('interview', 'phone_screen')
                 AND e.event_date >= ?
                 AND COALESCE(
                     e.event_status,
                     CASE WHEN e.event_date < ? THEN 'completed' ELSE 'scheduled' END
                 ) = 'scheduled'
                 AND COALESCE(j.application_status, 'Interested')
                     NOT IN ('Rejected', 'Withdrawn')
               ORDER BY e.event_date ASC, e.id ASC
               LIMIT 30""",
            (
                date.today().isoformat(),
                date.today().isoformat(),
                date.today().isoformat()
            )
        ).fetchall()
        upcoming_interviews = [dict(row) for row in upcoming_interviews]
        for interview in upcoming_interviews:
            try:
                completed_tasks = json.loads(
                    interview.get("prep_completed_tasks") or "[]"
                )
            except (TypeError, ValueError):
                completed_tasks = []
            if not isinstance(completed_tasks, list):
                completed_tasks = []
            completed_tasks = set(completed_tasks).intersection(
                INTERVIEW_PREP_TASK_IDS
            )
            interview["prep_completed_count"] = len(completed_tasks)
            interview["prep_total_count"] = len(INTERVIEW_PREP_CHECKLIST)
            interview["prep_percent"] = round(
                len(completed_tasks) * 100 / len(INTERVIEW_PREP_CHECKLIST)
            ) if INTERVIEW_PREP_CHECKLIST else 0

        interview_scorecards = c.execute(
            """WITH scored_debriefs AS (
                   SELECT
                       job_id,
                       (COALESCE(role_fit_score, 0) +
                        COALESCE(manager_fit_score, 0) +
                        COALESCE(culture_fit_score, 0) +
                        COALESCE(compensation_fit_score, 0) +
                        COALESCE(growth_fit_score, 0)) * 1.0 /
                       NULLIF(
                           (role_fit_score IS NOT NULL) +
                           (manager_fit_score IS NOT NULL) +
                           (culture_fit_score IS NOT NULL) +
                           (compensation_fit_score IS NOT NULL) +
                           (growth_fit_score IS NOT NULL),
                           0
                       ) AS interview_average,
                       role_fit_score, manager_fit_score, culture_fit_score,
                       compensation_fit_score, growth_fit_score
                   FROM interview_debriefs
               )
               SELECT
                   j.id AS job_id, j.title, j.company,
                   COUNT(*) AS debrief_count,
                   ROUND(AVG(s.interview_average), 1) AS average_score,
                   ROUND(AVG(s.role_fit_score), 1) AS role_fit_score,
                   ROUND(AVG(s.manager_fit_score), 1) AS manager_fit_score,
                   ROUND(AVG(s.culture_fit_score), 1) AS culture_fit_score,
                   ROUND(AVG(s.compensation_fit_score), 1) AS compensation_fit_score,
                   ROUND(AVG(s.growth_fit_score), 1) AS growth_fit_score
               FROM scored_debriefs s
               JOIN jobs j ON j.id = s.job_id
               WHERE s.interview_average IS NOT NULL
               GROUP BY j.id, j.title, j.company
               ORDER BY average_score DESC, debrief_count DESC,
                        j.company COLLATE NOCASE, j.title COLLATE NOCASE
               LIMIT 20"""
        ).fetchall()
        interview_scorecards = [dict(row) for row in interview_scorecards]

    today = date.today()
    follow_up_groups = {
        'overdue': [],
        'today': [],
        'upcoming': []
    }

    for row in follow_up_rows:
        job = dict(row)
        status = job.get('application_status') or 'Interested'

        if status in ('Rejected', 'Withdrawn'):
            continue

        try:
            follow_up = date.fromisoformat(job['follow_up_date'])
        except (TypeError, ValueError):
            continue

        job['follow_up_label'] = follow_up.strftime('%b %d, %Y')

        if follow_up < today:
            follow_up_groups['overdue'].append(job)
        elif follow_up == today:
            follow_up_groups['today'].append(job)
        else:
            follow_up_groups['upcoming'].append(job)

    for group in follow_up_groups.values():
        group.sort(key=lambda job: job['follow_up_date'])

    queue_counts = {key: 0 for key in ALL_QUEUE_KEYS}
    # One classification and at most one location ranking per job and
    # request, keyed by id and reused when the displayed cards are built.
    placements = {}
    location_memo = []

    def memoized_location_label(item):
        if not location_memo:
            location_memo.append(location_priority(item))
        return location_memo[0][1]

    for record in classified_rows:
        record_fields = dict(record)
        location_memo.clear()
        record_placement = classify_job(
            record_fields, dashboard_now, dashboard_age_days,
            memoized_location_label
        )
        placements[record_fields['id']] = (
            location_memo[0] if location_memo else None, record_placement
        )
        queue_counts[record_placement['queue']] += 1
        queue_counts['all'] += 1
        if record_fields.get('is_saved') == 1:
            queue_counts['saved'] += 1

    # Eligibility first, then exact posting age, qualification, and location.
    jobs = []
    for row in rows:
        job = dict(row)
        job['gaps_parsed'] = json.loads(job.get('gaps') or '[]')
        cached = placements.get(job['id'])
        if cached is not None and cached[0] is not None:
            job['location_rank'], job['location_label'] = cached[0]
        else:
            job['location_rank'], job['location_label'] = (
                location_priority(job)
            )
        job['posting_age_minutes'] = posting_age_minutes(
            job.get('posted_at') or job.get('posted_date')
        )
        job['posting_time_verified'] = (
            bool(job.get('posted_at'))
            and posting_age_minutes(job.get('posted_at')) is not None
        )
        discovered_age = posting_age_minutes(job.get('discovered_at'))
        if discovered_age is None:
            job['discovery_recency_label'] = ''
        elif discovered_age < 60:
            job['discovery_recency_label'] = (
                f"First found {int(discovered_age)} minutes ago"
            )
        elif discovered_age < 1440:
            job['discovery_recency_label'] = (
                f"First found {int(discovered_age // 60)} hours ago"
            )
        else:
            job['discovery_recency_label'] = (
                f"First found {int(discovered_age // 1440)} days ago"
            )
        if cached is not None:
            placement = cached[1]
        else:
            placement = classify_job(
                job, dashboard_now, dashboard_age_days,
                lambda item: item['location_label']
            )
        job['queue'] = placement['queue']
        job['queue_reason'] = placement['reason']
        job['board_presence'] = board_presence_label(job)

        age = job['posting_age_minutes']
        job['posting_age_warning'] = ''

        if age is not None:
            age_days = int(age // 1440)
            if age_days > 90:
                job['posting_age_warning'] = (
                    f"Potentially stale: posted {age_days} days ago"
                )
            elif age_days > 45:
                job['posting_age_warning'] = (
                    f"Review listing age: posted {age_days} days ago"
                )

        if age is None:
            job['posting_recency_label'] = "Posting date unverified"
        elif not job['posting_time_verified']:
            age_days = int(age // 1440)
            if age_days == 0:
                job['posting_recency_label'] = "Posted today · time unverified"
            else:
                job['posting_recency_label'] = (
                    f"Posted {age_days} days ago · time unverified"
                )
        elif age < 60:
            job['posting_recency_label'] = f"Posted {int(age)} minutes ago"
        elif age < 1440:
            job['posting_recency_label'] = f"Posted {int(age // 60)} hours ago"
        elif age < 10080:
            job['posting_recency_label'] = f"Posted {int(age // 1440)} days ago"
        elif age < 43200:
            job['posting_recency_label'] = f"Posted {int(age // 10080)} weeks ago"
        elif age < 259200:
            job['posting_recency_label'] = f"Posted {int(age // 43200)} months ago"
        else:
            job['posting_recency_label'] = "Very old listing"

        location_label = job.get('location_label', '')

        if job.get('decision') == 'reject':
            job['eligibility_rank'] = 3
        elif location_label.startswith('Exclude:'):
            job['eligibility_rank'] = 2
        elif location_label.startswith('Hold:'):
            job['eligibility_rank'] = 1
        elif job.get('salary_status') == 'verify':
            job['eligibility_rank'] = 1
        else:
            job['eligibility_rank'] = 0

        jobs.append(job)

    for job in jobs:
        job['is_fast_track'] = is_fast_track_job(job)
        job['is_first_look'] = is_first_look_job(job)
    fast_track_count = sum(1 for job in jobs if job['is_fast_track'])
    first_look_count = sum(1 for job in jobs if job['is_first_look'])
    fast_track_filter = request.args.get('fast_track') == '1'
    first_look_filter = request.args.get('first_look') == '1'

    if selected_queue == 'saved':
        jobs = [job for job in jobs if job.get('is_saved') == 1]
    elif selected_queue and selected_queue != 'all':
        jobs = [job for job in jobs if job['queue'] == selected_queue]

    if first_look_filter:
        jobs = [job for job in jobs if job['is_first_look']]
    elif fast_track_filter:
        jobs = [job for job in jobs if job['is_fast_track']]

    if not selected_queue and lifecycle_filter == 'stale':
        jobs = [
            job for job in jobs
            if job['posting_age_minutes'] is not None
            and job['posting_age_minutes'] > 45 * 1440
        ]

    if search_query:
        needle = search_query.casefold()
        searchable_fields = (
            'title', 'company', 'location', 'source', 'description'
        )
        jobs = [
            job for job in jobs
            if any(
                needle in str(job.get(field) or '').casefold()
                for field in searchable_fields
            )
        ]

    def sort_key(job):
        eligibility = job['eligibility_rank']
        age = job['posting_age_minutes']
        location = job['location_rank']
        score = int(job.get('score') or 0)
        salary = job.get('annualized_min')
        salary_known = salary is not None and float(salary) > 0

        if sort_order == 'newest':
            return (age is None, age if age is not None else float('inf'), eligibility, location, -score)
        if sort_order == 'salary':
            return (eligibility, not salary_known, -float(salary) if salary_known else 0, location, age is None, age if age is not None else float('inf'))
        if sort_order == 'score':
            return (eligibility, -score, location, age is None, age if age is not None else float('inf'))
        if sort_order == 'location':
            return (eligibility, location, age is None, age if age is not None else float('inf'), -score)
        if sort_order == 'application':
            stage_order = {
                'Interested': 0,
                'Preparing Application': 1,
                'Applied': 2,
                'Interviewing': 3,
                'Offer': 4,
                'Rejected': 5,
                'Withdrawn': 6,
            }
            stage = job.get('application_status') or 'Interested'
            return (stage_order.get(stage, len(stage_order)), eligibility, location, age is None, age if age is not None else float('inf'), -score)

        return (
            eligibility,
            location,
            age is None,
            age if age is not None else float('inf'),
            -score
        )

    jobs.sort(key=sort_key)

    total_jobs = len(jobs)
    total_pages = max(1, (total_jobs + page_size - 1) // page_size)
    page = min(page, total_pages)
    start = (page - 1) * page_size
    jobs = jobs[start:start + page_size]

    employer_boards = load_boards()

    with db() as c:
        history_rows = c.execute(
            'SELECT * FROM employer_scan_history'
        ).fetchall()
        latest_scan_row = None
        latest_scan_board_rows = []
        try:
            latest_scan_row = c.execute(
                'SELECT * FROM scan_runs ORDER BY id DESC LIMIT 1'
            ).fetchone()
            if latest_scan_row:
                latest_scan_board_rows = c.execute(
                    """SELECT * FROM scan_board_results
                       WHERE scan_id=?
                       ORDER BY company COLLATE NOCASE, platform, token, id""",
                    (latest_scan_row['scan_id'],)
                ).fetchall()
        except sqlite3.OperationalError:
            latest_scan_row = None
            latest_scan_board_rows = []

    history = {
        (
            str(row['platform']).strip().lower(),
            str(row['token']).strip(),
        ): dict(row)
        for row in history_rows
    }

    latest_scan = None
    latest_scan_boards = {}
    if latest_scan_row:
        latest_scan = dict(latest_scan_row)
        latest_scan["board_results"] = [
            dict(row) for row in latest_scan_board_rows
        ]
        latest_scan["state_label"] = {
            "success": "Success",
            "partial_failure": "Partial failure",
            "failure": "Failure",
        }.get(latest_scan.get("state"), "Unknown")
        latest_scan_boards = {
            (
                str(row["platform"]).strip().lower(),
                str(row["token"]).strip(),
            ): row
            for row in latest_scan["board_results"]
        }

    with db() as c:
        successful_rows = c.execute(
            """SELECT platform, token, listings_found
               FROM employer_scan_runs
               WHERE status='success'
               ORDER BY id DESC"""
        ).fetchall()

    recent_successes = {}
    for row in successful_rows:
        key = (
            str(row['platform']).strip().lower(),
            str(row['token']).strip(),
        )
        values = recent_successes.setdefault(key, [])
        if len(values) < 2:
            values.append(int(row['listings_found'] or 0))

    for board in employer_boards:
        board_platform = str(board.get('platform', '')).strip().lower()
        board_token = str(board.get('token', '')).strip()
        record = history.get((board_platform, board_token), {})

        board['last_checked'] = record.get('last_checked')
        board['scan_status'] = record.get('status')
        board['listings_found'] = record.get('listings_found', 0)
        board['scan_error'] = record.get('error')
        latest_board = latest_scan_boards.get((board_platform, board_token))
        board['latest_scan_status'] = (
            latest_board.get('status') if latest_board else None
        )
        board['latest_listings_received'] = (
            latest_board.get('listings_received') if latest_board else None
        )
        board['latest_eligible'] = (
            latest_board.get('eligible_after_normalization') if latest_board else None
        )
        board['latest_relevance_accepted'] = (
            int(latest_board.get('relevance_accepted') or 0) if latest_board else None
        )
        board['latest_inserted_new'] = (
            int(latest_board.get('inserted_new') or 0) if latest_board else None
        )
        board['latest_updated_existing'] = (
            int(latest_board.get('updated_existing') or 0) if latest_board else None
        )
        board['latest_duplicates'] = (
            int(latest_board.get('unchanged_duplicate') or 0) if latest_board else None
        )

        error_text = str(board.get('scan_error') or '').lower()

        if not board['last_checked']:
            board['scan_diagnostic'] = 'Never scanned'
            board['scan_issue_type'] = 'never'
        elif board['scan_status'] == 'success' and board['listings_found'] == 0:
            board['scan_diagnostic'] = 'Successful, zero listings'
            board['scan_issue_type'] = 'empty'
        elif board['scan_status'] == 'success':
            board['scan_diagnostic'] = 'Successful, listings found'
            board['scan_issue_type'] = 'success'
        elif 'timeout' in error_text or 'timed out' in error_text:
            board['scan_diagnostic'] = 'Request timed out'
            board['scan_issue_type'] = 'timeout'
        else:
            board['scan_diagnostic'] = 'Scan failed'
            board['scan_issue_type'] = 'error'

        board['scan_drop_percent'] = None
        board['previous_listings_found'] = None
        key = (board_platform, board_token)
        previous = recent_successes.get(key, [])

        if board['scan_status'] == 'success' and len(previous) >= 2:
            current_count = int(board['listings_found'] or 0)
            previous_count = previous[1]
            board['previous_listings_found'] = previous_count

            if previous_count > 0:
                decline = round(
                    (previous_count - current_count) * 100 / previous_count
                )
                if decline >= 50:
                    board['scan_drop_percent'] = decline
                    board['scan_issue_type'] = 'drop'
                    if current_count == 0:
                        board['scan_diagnostic'] = (
                            f'Zero listings, previously {previous_count}'
                        )
                    else:
                        board['scan_diagnostic'] = (
                            f'Listings down {decline}% '
                            f'({previous_count} to {current_count})'
                        )

    scan_diagnostics = {
        'configured': len(employer_boards),
        'successful': sum(1 for b in employer_boards if b['scan_issue_type'] in ('success', 'empty', 'drop')),
        'with_listings': sum(1 for b in employer_boards if b['scan_issue_type'] in ('success', 'drop') and b['listings_found'] > 0),
        'empty': sum(1 for b in employer_boards if b['scan_issue_type'] == 'empty'),
        'declines': sum(1 for b in employer_boards if b['scan_issue_type'] == 'drop'),
        'failed': sum(1 for b in employer_boards if b['scan_issue_type'] in ('timeout', 'error')),
        'timeouts': sum(1 for b in employer_boards if b['scan_issue_type'] == 'timeout'),
        'never': sum(1 for b in employer_boards if b['scan_issue_type'] == 'never')
    }

    # Put actionable problems first, then boards that produced tracker value.
    # Keep this presentation-only: scan diagnostics above still count every board.
    issue_rank = {'error': 0, 'timeout': 0, 'never': 1, 'empty': 2, 'drop': 3, 'success': 4}
    employer_boards.sort(key=lambda board: (
        issue_rank.get(board.get('scan_issue_type'), 5),
        -(int(board.get('latest_inserted_new') or 0) +
          int(board.get('latest_updated_existing') or 0)),
        -(int(board.get('latest_listings_received') or 0)),
        str(board.get('company') or '').casefold(),
    ))

    return render_template(
        'index.html', jobs=jobs, counts=counts,
        salary_counts=salary_counts, selected=decision,
        application_counts=application_counts,
        job_search_metrics=job_search_metrics,
        selected_application=application_filter,
        follow_up_groups=follow_up_groups,
        follow_up_history=follow_up_history,
        upcoming_interviews=upcoming_interviews,
        interview_scorecards=interview_scorecards,
        search_query=search_query,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
        total_jobs=total_jobs,
        total_pages=total_pages,
        lifecycle_counts=lifecycle_counts,
        selected_lifecycle=None if selected_queue else lifecycle_filter,
        selected_queue=selected_queue,
        queue_counts=queue_counts,
        queue_definitions=queue_definitions(),
        queue_labels=queue_labels(),
        fast_track_filter=fast_track_filter,
        fast_track_count=fast_track_count,
        first_look_filter=first_look_filter,
        first_look_count=first_look_count,
        saved_filter=saved_filter,
        saved_count=saved_count,
        sources=SOURCE_CATALOG,
        role_searches=ROLE_SEARCHES,
        employer_boards=employer_boards,
        scan_diagnostics=scan_diagnostics,
        latest_scan=latest_scan
    )




HR_RESOURCE_TYPES = (
    "Professional Association",
    "Certification",
    "Employer Association",
    "Local/State Chapter",
    "HR Job Board",
    "Career Resource",
    "Networking",
    "Employment Law & Compliance",
    "HR Knowledge & Research",
    "Compensation & Workforce Data",
    "Education & Training",
    "Events & Conferences",
)
HR_RESOURCE_STATUSES = ("unverified", "verified", "needs_review")


@app.route("/hr-resources", methods=["GET", "POST"])
def hr_resources():
    if request.method == "POST":
        resource_id_raw = request.form.get("resource_id", "").strip()
        try:
            resource_id = int(resource_id_raw) if resource_id_raw else None
        except ValueError:
            flash("Invalid resource record.", "error")
            return redirect(url_for("hr_resources"))

        name = request.form.get("name", "").strip()[:160]
        resource_type = request.form.get("resource_type", "").strip()
        region = request.form.get("region", "").strip()[:120]
        description = request.form.get("description", "").strip()[:2000]
        url = request.form.get("url", "").strip()[:500]
        status = request.form.get("verification_status", "unverified").strip()
        evidence = request.form.get("verification_evidence", "").strip()[:2000]

        parsed = urlparse(url)
        valid_url = (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and "." in parsed.hostname
            and not parsed.username
            and not parsed.password
        )

        errors = []
        if not name:
            errors.append("A resource name is required.")
        if resource_type not in HR_RESOURCE_TYPES:
            errors.append("Choose a valid resource type.")
        if not valid_url:
            errors.append("Enter a valid HTTPS website address.")
        if status not in HR_RESOURCE_STATUSES:
            errors.append("Choose a valid verification status.")
        if status == "verified" and not evidence:
            errors.append("Verified resources require verification evidence.")

        if errors:
            for message in errors:
                flash(message, "error")
            return redirect(
                url_for("hr_resources", edit=resource_id)
                if resource_id else url_for("hr_resources")
            )

        verified_at = (
            datetime.now().isoformat(timespec="seconds")
            if status == "verified" else None
        )
        try:
            with db() as c:
                if resource_id:
                    result = c.execute(
                        """UPDATE hr_resources
                           SET name=?, resource_type=?, region=?, description=?,
                               url=?, verification_status=?,
                               verification_evidence=?, verified_at=?,
                               updated_at=CURRENT_TIMESTAMP
                           WHERE id=?""",
                        (name, resource_type, region, description, url,
                         status, evidence or None, verified_at, resource_id)
                    )
                    if result.rowcount != 1:
                        flash("Resource record was not found.", "error")
                        return redirect(url_for("hr_resources"))
                    flash("Resource updated.", "success")
                else:
                    c.execute(
                        """INSERT INTO hr_resources
                           (name, resource_type, region, description, url,
                            verification_status, verification_evidence,
                            verified_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (name, resource_type, region, description, url,
                         status, evidence or None, verified_at)
                    )
                    flash("Resource added.", "success")
        except sqlite3.IntegrityError:
            flash("That website is already in the directory.", "error")

        return redirect(url_for("hr_resources"))

    filters = {
        "q": request.args.get("q", "").strip()[:120],
        "type": request.args.get("type", "").strip(),
        "region": request.args.get("region", "").strip()[:120],
        "status": request.args.get("status", "").strip(),
    }

    clauses = []
    params = []
    if filters["q"]:
        pattern = f"%{filters['q']}%"
        clauses.append(
            "(name LIKE ? OR description LIKE ? OR region LIKE ? OR resource_type LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern])
    if filters["type"] in HR_RESOURCE_TYPES:
        clauses.append("resource_type=?")
        params.append(filters["type"])
    if filters["region"]:
        clauses.append("region=?")
        params.append(filters["region"])
    if filters["status"] in HR_RESOURCE_STATUSES:
        clauses.append("verification_status=?")
        params.append(filters["status"])

    sql = "SELECT * FROM hr_resources"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += """ ORDER BY CASE verification_status
                   WHEN 'verified' THEN 0
                   WHEN 'needs_review' THEN 1
                   ELSE 2 END, name COLLATE NOCASE"""

    with db() as c:
        resources = c.execute(sql, params).fetchall()
        stats_row = c.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN verification_status='verified' THEN 1 ELSE 0 END) AS verified,
                      SUM(CASE WHEN verification_status='needs_review' THEN 1 ELSE 0 END) AS needs_review
               FROM hr_resources"""
        ).fetchone()
        regions = [
            row["region"] for row in c.execute(
                """SELECT DISTINCT region FROM hr_resources
                   WHERE region IS NOT NULL AND region != ''
                   ORDER BY region COLLATE NOCASE"""
            ).fetchall()
        ]
        edit_resource = None
        edit_raw = request.args.get("edit", "").strip()
        if edit_raw:
            try:
                edit_resource = c.execute(
                    "SELECT * FROM hr_resources WHERE id=?",
                    (int(edit_raw),)
                ).fetchone()
            except ValueError:
                edit_resource = None

    stats = {
        "total": stats_row["total"] or 0,
        "verified": stats_row["verified"] or 0,
        "needs_review": stats_row["needs_review"] or 0,
    }
    return render_template(
        "hr_resources.html",
        resources=resources,
        stats=stats,
        regions=regions,
        filters=filters,
        edit_resource=edit_resource,
        resource_types=HR_RESOURCE_TYPES,
        verification_statuses=HR_RESOURCE_STATUSES,
    )


@app.route('/regional-employers')
def regional_employers():
    data_path = BASE / "regional_employer_targets.json"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    targets = data.get("targets", [])
    q = request.args.get("q", "").strip().lower()
    region = request.args.get("region", "").strip()
    status = request.args.get("status", "").strip()
    industry = request.args.get("industry", "").strip()

    filtered = []
    for i, target in enumerate(targets):
        target["_index"] = i
        searchable = " ".join(str(target.get(k, "")) for k in
                              ("company", "city", "industry", "notes")).lower()
        if q and q not in searchable:
            continue
        if region and target.get("group") != region:
            continue
        if status and target.get("status") != status:
            continue
        if industry and target.get("industry") != industry:
            continue
        filtered.append(target)

    statuses = ["research_required", "careers_page_found",
                 "ats_identified", "feed_verified", "not_relevant"]
    industries = sorted(set(t.get("industry", "") for t in targets if t.get("industry")))
    counts = {}
    for target in targets:
        key = target.get("status", "research_required")
        counts[key] = counts.get(key, 0) + 1

    return render_template("regional_employers.html",
        targets=filtered, total=len(targets), counts=counts,
        statuses=statuses, industries=industries,
        q=q, region=region, status=status, industry=industry)





@app.route('/regional-employers/research', methods=['POST'])
def batch_research_regional_employers():
    from employer_research import research_career_page
    from career_discovery import discover_career_page, career_discovery_due

    data_path = BASE / "regional_employer_targets.json"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    targets = data.get("targets", [])

    batch_size = 3
    processed = found = no_match = failed = skipped = 0

    for target in targets:
        if processed >= batch_size:
            break
        if not isinstance(target, dict):
            skipped += 1
            continue
        if target.get("status") == "not_relevant":
            skipped += 1
            continue
        if target.get("ats_url") and target.get("board_token"):
            skipped += 1
            continue
        if target.get("research_checked_at"):
            skipped += 1
            continue

        career_url = str(target.get("career_url", "")).strip()

        if not career_url and not career_discovery_due(target.get("career_discovery_checked_at")):
            skipped += 1
            continue

        processed += 1

        if not career_url:
            discovery = discover_career_page(
                str(target.get("company", "")).strip()
            )
            target["career_discovery_checked_at"] = datetime.now().isoformat(timespec="seconds")
            target["career_discovery_message"] = str(
                discovery.get("message", "")
            )[:300]

            if discovery.get("found"):
                career_url = discovery["url"]
                target["career_url"] = career_url
                target["career_url_candidate"] = True
                target["career_url_candidate_title"] = discovery.get("title", "")
                target["status"] = "careers_page_found"

        if not career_url:
            continue

        result = research_career_page(career_url)
        target["research_checked_at"] = datetime.now().isoformat(timespec="seconds")
        target["research_final_url"] = result.get("final_url", "")
        target["research_message"] = str(result.get("message", ""))[:300]

        if result.get("ats_found"):
            found += 1
            target["ats_platform"] = result["platform"]
            target["ats_url"] = result["ats_url"]
            target["board_token"] = result["token"]
            target["status"] = "ats_identified"
            target["research_result"] = "ats_found"
        elif result.get("success"):
            no_match += 1
            target["research_result"] = "no_supported_ats_found"
        else:
            failed += 1
            target["research_result"] = "research_failed"

    data_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )

    remaining = sum(
        1 for t in targets
        if isinstance(t, dict)
        and t.get("status") != "not_relevant"
        and not t.get("research_checked_at")
        and not (t.get("ats_url") and t.get("board_token"))
        and (
            str(t.get("career_url", "")).strip()
            or career_discovery_due(t.get("career_discovery_checked_at"))
        )
    )

    summary = (
        "Employer research: " + str(processed) + " inspected, "
        + str(found) + " ATS boards found, "
        + str(no_match) + " no supported ATS found, "
        + str(failed) + " errors, " + str(skipped) + " skipped. "
        + str(remaining) + " employers remain with unresearched career URLs."
    )
    summary += (
        " Run another batch to continue."
        if remaining else
        " Research queue is clear for currently available career URLs."
    )
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return Response(
            json.dumps({
                "processed": processed,
                "found": found,
                "no_match": no_match,
                "failed": failed,
                "skipped": skipped,
                "remaining": remaining,
                "summary": summary
            }),
            mimetype="application/json"
        )

    flash(summary, "success")
    return redirect(url_for("regional_employers"))


@app.route('/regional-employers/verify', methods=['POST'])
def batch_verify_regional_employers():
    from discovery import verify_board_feed
    from employer_research import identify_ats

    data_path = BASE / "regional_employer_targets.json"
    config_path = BASE / "job_boards.json"

    data = json.loads(data_path.read_text(encoding="utf-8"))
    targets = data.get("targets", [])
    boards = json.loads(config_path.read_text(encoding="utf-8"))

    if not isinstance(boards, list):
        flash("Board configuration is invalid. No employers were promoted.", "error")
        return redirect(url_for("regional_employers"))

    active = [
        b for b in boards
        if isinstance(b, dict) and b.get("active", True)
    ]

    platform_map = {
        "greenhouse": "greenhouse",
        "lever": "lever",
        "ashby": "ashby",
        "smartrecruiters": "smartrecruiters",
        "workday": "workday"
    }

    host_platforms = {
        "boards.greenhouse.io": "greenhouse",
        "job-boards.greenhouse.io": "greenhouse",
        "jobs.lever.co": "lever",
        "jobs.eu.lever.co": "lever",
        "jobs.ashbyhq.com": "ashby",
        "careers.smartrecruiters.com": "smartrecruiters"
    }

    checked = verified = failed = skipped = promoted = duplicate = 0

    ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if ajax:
        try:
            offset = max(0, int(request.form.get("offset", 0)))
        except (TypeError, ValueError):
            offset = 0
        batch_size = 3
        batch_targets = targets[offset:offset + batch_size]
    else:
        offset = 0
        batch_targets = targets

    for target in batch_targets:
        if not isinstance(target, dict):
            skipped += 1
            continue

        ats = str(target.get("ats_platform", "")).strip().lower()
        platform = platform_map.get(ats)

        if not platform or target.get("status") == "not_relevant":
            skipped += 1
            continue

        career_url = str(target.get("ats_url") or target.get("career_url", "")).strip()
        identified = identify_ats(career_url)

        if (
            not identified
            or str(identified.get("platform", "")).lower() != platform
        ):
            skipped += 1
            continue

        token = str(target.get("board_token") or identified.get("token") or "").strip()
        source_token = str(identified.get("token") or "").strip()
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]+", token)
            or token.casefold() != source_token.casefold()
        ):
            skipped += 1
            continue

        checked += 1
        board_candidate = {
            "company": str(target.get("company", "")).strip(),
            "platform": platform,
            "token": token
        }
        if platform == "workday":
            board_candidate.update({
                "host": (urlparse(career_url).hostname or "").lower(),
                "tenant": identified.get("tenant", ""),
                "data_center": identified.get("data_center", ""),
                "site": identified.get("site", ""),
                "locale": identified.get("locale") or "en-US",
            })
        result = verify_board_feed(board_candidate)

        if not result.get("verified"):
            failed += 1
            target["verification_result"] = "failed"
            target["verification_message"] = str(result.get("message", "Verification failed"))[:300]
            continue

        verified += 1
        count = int(result.get("listing_count", 0))
        target["status"] = "feed_verified"
        target["public_feed_url"] = str(result.get("endpoint", ""))
        target["verification_result"] = "verified"
        target["verification_message"] = str(result.get("message", ""))[:300]

        def same_active_board(existing):
            if (
                str(existing.get("platform", "")).lower() != platform
                or str(existing.get("token", "")).casefold() != token.casefold()
            ):
                return False
            if platform == "workday":
                return (
                    str(existing.get("host", "")).lower()
                    == board_candidate["host"]
                    and str(existing.get("site", ""))
                    == board_candidate["site"]
                )
            return True

        already_active = any(same_active_board(b) for b in active)

        if already_active:
            duplicate += 1
            continue

        if count <= 0:
            skipped += 1
            continue

        if len(active) >= 40:
            skipped += 1
            target["verification_message"] += " Active scan capacity is full."
            continue

        active_board = {
            "company": str(target.get("company", "")).strip(),
            "platform": platform,
            "token": token,
            "active": True
        }
        if platform == "workday":
            active_board.update({
                "host": board_candidate["host"],
                "tenant": board_candidate["tenant"],
                "data_center": board_candidate["data_center"],
                "site": board_candidate["site"],
                "locale": board_candidate["locale"],
            })
        boards.append(active_board)
        active.append(active_board)
        promoted += 1

    data_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )
    config_path.write_text(
        json.dumps(boards, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )

    if ajax:
        next_offset = offset + len(batch_targets)
        return Response(
            json.dumps({
                "checked": checked,
                "verified": verified,
                "promoted": promoted,
                "already_active": duplicate,
                "failed": failed,
                "skipped": skipped,
                "offset": next_offset,
                "remaining": max(0, len(targets) - next_offset),
                "complete": next_offset >= len(targets)
            }),
            mimetype="application/json"
        )

    flash(
        "Batch verification complete: "
        + str(checked) + " checked, "
        + str(verified) + " verified, "
        + str(promoted) + " promoted, "
        + str(duplicate) + " already active, "
        + str(failed) + " failed, "
        + str(skipped) + " skipped.",
        "success"
    )
    return redirect(url_for("regional_employers"))


@app.route('/regional-employers/update/<int:target_index>', methods=['POST'])
def update_regional_employer(target_index):
    data_path = BASE / "regional_employer_targets.json"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    targets = data.get("targets", [])

    if not 0 <= target_index < len(targets):
        flash("Employer record not found.", "error")
        return redirect("/regional-employers")

    allowed_statuses = {"research_required", "careers_page_found",
                        "ats_identified", "feed_verified", "not_relevant"}
    allowed_ats = {"", "Greenhouse", "Lever", "Ashby", "SmartRecruiters",
                   "Workday", "Phenom", "iCIMS", "Oracle", "UKG", "Taleo", "Other"}

    status_value = request.form.get("status", "").strip()
    ats_value = request.form.get("ats_platform", "").strip()
    career_url = request.form.get("career_url", "").strip()
    feed_url = request.form.get("public_feed_url", "").strip()

    if status_value not in allowed_statuses or ats_value not in allowed_ats:
        flash("Invalid status or ATS selection.", "error")
        return redirect("/regional-employers")

    if any(value and not value.startswith("https://")
           for value in (career_url, feed_url)):
        flash("URLs must use https://.", "error")
        return redirect("/regional-employers")

    target = targets[target_index]
    target.update({
        "status": status_value,
        "ats_platform": ats_value,
        "career_url": career_url,
        "public_feed_url": feed_url,
        "notes": request.form.get("notes", "").strip()
    })

    data_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    flash("Employer record updated.", "success")
    return redirect("/regional-employers")

@app.route('/expansion-intelligence/<int:project_id>/track-employer', methods=['POST'])
def track_expansion_employer(project_id):
    """Explicitly link an expansion signal to the separate employer research queue."""
    data_path = BASE / "regional_employer_targets.json"
    with db() as connection:
        project = connection.execute(
            "SELECT * FROM expansion_projects WHERE id=?", (project_id,)
        ).fetchone()
        evidence = connection.execute(
            """SELECT source_name, source_url, evidence_summary
               FROM expansion_evidence WHERE project_id=?
               ORDER BY COALESCE(published_date, created_at) DESC, id DESC
               LIMIT 1""",
            (project_id,),
        ).fetchone()

    if not project:
        return "Expansion project not found.", 404

    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        flash("Employer research data could not be read. No record was changed.", "error")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))

    targets = data.get("targets")
    if not isinstance(targets, list):
        flash("Employer research data has an invalid structure. No record was changed.", "error")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))

    def company_key(value):
        normalized = re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold())
        parts = normalized.split()
        legal_suffixes = {
            "inc", "incorporated", "llc", "ltd", "limited", "corp",
            "corporation", "co", "company", "plc", "lp", "llp",
            "gmbh", "ag", "sa", "sarl", "bv", "nv",
        }
        while parts and parts[-1] in legal_suffixes:
            parts.pop()
        return "".join(parts)

    company = str(project["company"] or "").strip()
    city = str(project["city"] or "").strip()
    state = str(project["state"] or "").strip().upper()
    if not company:
        flash("The expansion project has no company name. It cannot be tracked.", "error")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))

    target = next((
        item for item in targets
        if isinstance(item, dict)
        and company_key(item.get("company")) == company_key(company)
        and str(item.get("city") or "").strip().casefold() == city.casefold()
        and str(item.get("state") or "").strip().upper() == state
    ), None)

    signal = {
        "project_id": int(project["id"]),
        "project_name": str(project["project_name"] or "")[:180],
        "project_type": str(project["project_type"] or "")[:100],
        "lifecycle_stage": str(project["lifecycle_stage"] or "")[:60],
        "projected_jobs": project["projected_jobs"],
        "hiring_priority_score": int(project["hiring_priority_score"] or 0),
        "source_name": str(evidence["source_name"] if evidence else "")[:180],
        "source_url": str(evidence["source_url"] if evidence else "")[:500],
        "source_summary": str(evidence["evidence_summary"] if evidence else "")[:1000],
    }

    created = target is None
    if created:
        target = {
            "company": company,
            "region": str(project["region"] or state or "Expansion intelligence")[:120],
            "state": state,
            "city": city,
            "industry": "Unclassified expansion employer",
            "priority": "A" if signal["hiring_priority_score"] >= 70 else (
                "B" if signal["hiring_priority_score"] >= 40 else "C"
            ),
            "group": "expansion_intelligence",
            "ats_platform": "",
            "career_url": str(project["career_url"] or "").strip(),
            "public_feed_url": "",
            "status": "research_required",
            "notes": "Added from a manually tracked expansion project. Expansion job estimates are not confirmed vacancies.",
            "expansion_projects": [],
        }
        # Put newly tracked expansion employers first so the next small research batch reaches them.
        targets.insert(0, target)

    linked = target.setdefault("expansion_projects", [])
    if not isinstance(linked, list):
        linked = []
        target["expansion_projects"] = linked
    if any(
        isinstance(item, dict) and item.get("project_id") == signal["project_id"]
        for item in linked
    ):
        flash("This expansion project is already linked to the employer research record.", "success")
        return redirect(url_for("regional_employers"))

    linked.append(signal)
    data_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    flash(
        ("Employer added to" if created else "Expansion signal linked to")
        + " the employer research queue. Career-page and ATS research remain separate; no job was created.",
        "success",
    )
    return redirect(url_for("regional_employers"))


@app.route('/discover/boards', methods=['POST'])
def add_discovery_board():
    company = request.form.get('company', '').strip()
    board_url = request.form.get('board_url', '').strip()

    if not company or not board_url:
        flash('Enter both the employer name and its careers-page URL.')
        return redirect(url_for('index'))

    parsed = urlparse(board_url)
    host = (parsed.hostname or '').lower()
    parts = [part for part in parsed.path.split('/') if part]

    if parsed.scheme != 'https' or not parts:
        flash('Use a complete HTTPS careers-page URL from a supported platform.')
        return redirect(url_for('index'))

    if host in ('boards.greenhouse.io', 'job-boards.greenhouse.io'):
        platform = 'greenhouse'
    elif host in ('jobs.lever.co', 'jobs.eu.lever.co'):
        platform = 'lever'
    elif host == 'jobs.ashbyhq.com':
        platform = 'ashby'
    elif host == 'careers.smartrecruiters.com':
        platform = 'smartrecruiters'
    else:
        flash('That URL is not a recognized supported employer job board.')
        return redirect(url_for('index'))

    token = parts[0]

    if not re.fullmatch(r'[A-Za-z0-9_-]+', token):
        flash('The employer board identifier in that URL is invalid.')
        return redirect(url_for('index'))

    config_path = BASE / 'job_boards.json'

    try:
        boards = json.loads(config_path.read_text(encoding='utf-8'))
        if not isinstance(boards, list):
            boards = []
    except (OSError, json.JSONDecodeError):
        boards = []

    duplicate = any(
        str(board.get('platform', '')).lower() == platform
        and str(board.get('token', '')).lower() == token.lower()
        for board in boards if isinstance(board, dict)
    )

    if duplicate:
        flash(company + ' is already in your employer-board list.')
        return redirect(url_for('index'))

    boards.append({
        'company': company,
        'platform': platform,
        'token': token,
        'active': True
    })

    config_path.write_text(
        json.dumps(boards, indent=2),
        encoding='utf-8'
    )

    flash(company + ' was added to live discovery.')
    return redirect(url_for('index'))


@app.route('/discover/boards/remove', methods=['POST'])
def remove_discovery_board():
    platform = request.form.get('platform', '').strip().lower()
    token = request.form.get('token', '').strip()

    config_path = BASE / 'job_boards.json'

    try:
        boards = json.loads(config_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        boards = []

    remaining = [
        board for board in boards
        if not (
            str(board.get('platform', '')).lower() == platform
            and str(board.get('token', '')) == token
        )
    ]

    config_path.write_text(
        json.dumps(remaining, indent=2),
        encoding='utf-8'
    )

    flash('Employer board removed.')
    return redirect(url_for('index'))


def _scan_board_key(platform, token):
    return (
        str(platform or "").strip().lower(),
        str(token or "").strip(),
    )


def _board_outcome(board_result):
    board_result = board_result or {}
    outcome = str(board_result.get("outcome") or "").strip().lower()
    if outcome in {
        "success", "empty", "partial_failure", "failure", "skipped"
    }:
        return outcome

    status = str(board_result.get("status") or "").strip().lower()
    if status == "skipped":
        return "skipped"
    if status == "success":
        return "success" if int(board_result.get("listings_found") or 0) else "empty"
    if status == "empty":
        return "empty"
    if status == "partial_failure":
        return "partial_failure"
    return "failure"


def _legacy_board_status(board_result, outcome):
    if outcome in {"success", "empty"}:
        return "success"
    if outcome == "skipped":
        return "skipped"
    if outcome in {"failure", "partial_failure"}:
        return "error"
    status = str((board_result or {}).get("status") or "").strip().lower()
    if status in {"success", "error"}:
        return status
    return "error"


def _previous_board_scan_facts(connection, board_results):
    facts = {}
    for board_result in board_results:
        platform, token = _scan_board_key(
            board_result.get("platform"), board_result.get("token")
        )
        if (platform, token) in facts:
            continue
        accounting_row = connection.execute(
            """SELECT COALESCE(b.finished_at, s.finished_at) AS last_success
               FROM scan_board_results b
               JOIN scan_runs s ON s.scan_id=b.scan_id
               WHERE lower(trim(b.platform))=? AND trim(b.token)=?
                 AND b.status IN ('success', 'empty')
               ORDER BY b.id DESC LIMIT 1""",
            (platform, token),
        ).fetchone()
        last_success = accounting_row["last_success"] if accounting_row else None
        if not last_success:
            success_row = connection.execute(
                """SELECT checked_at FROM employer_scan_runs
                   WHERE lower(trim(platform))=? AND trim(token)=?
                     AND status='success'
                   ORDER BY id DESC LIMIT 1""",
                (platform, token),
            ).fetchone()
            last_success = success_row["checked_at"] if success_row else None

        attempt_row = connection.execute(
            """SELECT COALESCE(last_attempt_at, finished_at, started_at)
                      AS last_attempt
               FROM scan_board_results
               WHERE lower(trim(platform))=? AND trim(token)=?
                 AND attempted=1
               ORDER BY id DESC LIMIT 1""",
            (platform, token),
        ).fetchone()
        last_attempt = attempt_row["last_attempt"] if attempt_row else None
        if not last_attempt:
            history_row = connection.execute(
                """SELECT last_checked FROM employer_scan_history
                   WHERE lower(trim(platform))=? AND trim(token)=?
                   LIMIT 1""",
                (platform, token),
            ).fetchone()
            last_attempt = (
                history_row["last_checked"] if history_row else None
            )
        facts[(platform, token)] = {
            "last_success_at": last_success,
            "last_attempt_at": last_attempt,
        }
    return facts


@app.route('/discover/scan', methods=['POST'])
def run_live_discovery():
    result = scan_boards() or {}
    checked_at = datetime.now().astimezone().isoformat(timespec='seconds')
    scan_id = str(result.get("scan_id") or ("scan-" + uuid.uuid4().hex))
    board_results = []
    seen_board_keys = set()
    for item in (result.get("board_results") or []):
        if not isinstance(item, dict):
            continue
        key = _scan_board_key(item.get("platform"), item.get("token"))
        if key in seen_board_keys:
            continue
        seen_board_keys.add(key)
        board_results.append(dict(item))

    with db() as c:
        previous_facts = _previous_board_scan_facts(c, board_results)

    if (
        not board_results
        and not result.get("errors")
        and not any(int(result.get(field) or 0) for field in (
            "boards_configured", "boards_attempted", "boards_checked",
            "boards_skipped",
        ))
    ):
        flash('No active employer boards are configured. Add a supported Greenhouse, Lever, Ashby, or SmartRecruiters careers-page URL first.')
        return redirect(url_for('index'))

    counts = {
        'saved': 0,
        'updated': 0,
        'duplicate': 0,
        'blocked': 0,
        'internship': 0,
        'other': 0,
        'irrelevant': 0
    }

    board_rows = []
    board_row_by_key = {}
    for board_result in board_results:
        outcome = _board_outcome(board_result)
        platform, token = _scan_board_key(
            board_result.get("platform"), board_result.get("token")
        )
        previous = previous_facts.get((platform, token), {})

        listings_received = board_result.get("listings_received")
        if listings_received is None and outcome in {"success", "empty"}:
            listings_received = int(board_result.get("listings_found") or 0)
        if listings_received is not None:
            listings_received = max(0, int(listings_received))

        attempted = 0 if outcome == "skipped" else 1
        finished_at = board_result.get("finished_at")
        if finished_at is None and attempted:
            finished_at = checked_at

        if outcome in {"success", "empty"}:
            last_success_at = board_result.get("finished_at") or checked_at
        else:
            last_success_at = previous.get("last_success_at")

        error_code = board_result.get("error_code")
        error_detail = board_result.get("error_detail")
        if outcome in {"failure", "partial_failure"}:
            error_code = bounded_error_code(error_code)
            error_detail = bounded_error_detail(error_detail)
            if not error_code:
                error_code = "BOARD_ERROR"
            if not error_detail:
                error_detail = bounded_error_detail(
                    board_result.get("error")
                ) or None
        else:
            error_code = None
            error_detail = None

        row = {
            "scan_id": scan_id,
            "platform": platform,
            "token": token,
            "company": board_result.get("company"),
            "status": outcome,
            "attempted": attempted,
            "started_at": board_result.get("started_at"),
            "finished_at": finished_at,
            "duration_ms": board_result.get("duration_ms"),
            "listings_received": listings_received,
            "eligible_after_normalization": (
                0 if outcome in {"success", "empty"} else None
            ),
            "relevance_accepted": 0,
            "rejected_relevance": 0,
            "rejected_validation": 0,
            "missing_required_fields": 0,
            "inserted_new": 0,
            "updated_existing": 0,
            "unchanged_duplicate": 0,
            "lifecycle_deactivated": None,
            "error_code": error_code,
            "error_detail": error_detail,
            "last_success_at": last_success_at,
            "last_attempt_at": (
                finished_at if attempted else previous.get("last_attempt_at")
            ),
        }
        board_rows.append(row)
        board_row_by_key.setdefault((platform, token), row)

    scan_totals = {
        "eligible_after_normalization": 0,
        "relevance_accepted": 0,
        "rejected_relevance": 0,
        "rejected_validation": 0,
        "missing_required_fields": 0,
        "inserted_new": 0,
        "updated_existing": 0,
        "unchanged_duplicate": 0,
    }

    for job in result.get('jobs', []):
        platform = str(job.get("_discovery_platform") or "").strip().lower()
        token = str(job.get("_discovery_token") or "").strip()
        row = board_row_by_key.get((platform, token))
        if (
            row is None
            and len(board_rows) == 1
            and board_rows[0].get("attempted")
        ):
            row = board_rows[0]

        def record(field):
            scan_totals[field] += 1
            if row is not None:
                if field == "eligible_after_normalization" and row.get(field) is None:
                    row[field] = 0
                row[field] = int(row.get(field) or 0) + 1

        title, url = normalized_listing_fields(job)
        if not title or not url:
            counts['other'] += 1
            record("missing_required_fields")
            continue

        job = dict(job)
        job['title'] = title
        job['url'] = url
        if not is_valid_http_url(url):
            counts['other'] += 1
            record("rejected_validation")
            continue

        # Count structurally valid normalized listings before relevance and
        # persistence gates; this is a funnel stage, not a save outcome.
        record("eligible_after_normalization")

        if not is_relevant_job(job):
            counts['irrelevant'] += 1
            record("rejected_relevance")
            continue

        record("relevance_accepted")
        outcome = save_job(job)

        if outcome in counts:
            counts[outcome] += 1
        else:
            counts['other'] += 1

        if outcome == "saved":
            record("inserted_new")
        elif outcome == "updated":
            record("updated_existing")
        elif outcome == "duplicate":
            record("unchanged_duplicate")
        elif outcome in {"blocked", "internship"}:
            record("rejected_validation")

    lifecycle_deactivated = 0
    lifecycle_boards_checked = 0
    lifecycle_checked_at = datetime.now().astimezone().isoformat(timespec='seconds')

    with db() as c:
        for board_result in board_results:
            outcome = _board_outcome(board_result)
            if outcome == "skipped":
                continue
            platform, token = _scan_board_key(
                board_result.get("platform"), board_result.get("token")
            )
            legacy_status = _legacy_board_status(board_result, outcome)
            listings_found = max(
                0, int(board_result.get("listings_found") or 0)
            )
            error = bounded_error_detail(board_result.get("error")) or ""
            company = board_result.get("company")
            c.execute(
                """INSERT INTO employer_scan_runs
                   (platform, token, company, checked_at, status, listings_found, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    platform, token, company, checked_at,
                    legacy_status, listings_found, error
                )
            )
            c.execute(
                """INSERT INTO employer_scan_history
                   (platform, token, company, last_checked, status,
                    listings_found, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(platform, token) DO UPDATE SET
                       company=excluded.company,
                       last_checked=excluded.last_checked,
                       status=excluded.status,
                       listings_found=excluded.listings_found,
                       error=excluded.error""",
                (
                    platform, token, company, checked_at,
                    legacy_status, listings_found, error
                )
            )

        for board_result in board_results:
            outcome = _board_outcome(board_result)
            if outcome != 'success':
                continue

            # An empty response is not reliable evidence that all jobs closed.
            if not int(board_result.get('listings_found') or 0):
                continue

            platform, token = _scan_board_key(
                board_result.get("platform"), board_result.get("token")
            )

            seen_urls = {
                canonical_job_url(job.get('url'))
                for job in result.get('jobs', [])
                if str(job.get('_discovery_platform') or '').strip().lower() == platform
                and str(job.get('_discovery_token') or '').strip() == token
                and canonical_job_url(job.get('url'))
            }

            lifecycle = reconcile_successful_board_scan(
                c, platform, token, seen_urls, lifecycle_checked_at
            )
            newly_inactive = int(lifecycle.get("newly_inactive") or 0)
            lifecycle_deactivated += newly_inactive
            lifecycle_boards_checked += 1
            row = board_row_by_key.get((platform, token))
            if row is not None:
                row["lifecycle_deactivated"] = newly_inactive

        boards_configured = int(result.get("boards_configured") or 0)
        if not boards_configured:
            boards_configured = len(board_rows)
        if not board_rows:
            boards_configured = max(
                boards_configured,
                int(result.get("boards_attempted")
                    or result.get("boards_checked") or 0),
            )

        boards_attempted = sum(
            1 for row in board_rows if row.get("attempted")
        )
        boards_succeeded = sum(
            1 for row in board_rows if row.get("status") == "success"
        )
        boards_empty = sum(
            1 for row in board_rows if row.get("status") == "empty"
        )
        boards_failed = sum(
            1 for row in board_rows
            if row.get("status") in {"failure", "partial_failure"}
        )
        boards_skipped = sum(
            1 for row in board_rows if row.get("status") == "skipped"
        )
        if not board_rows:
            boards_attempted = int(
                result.get("boards_attempted")
                or result.get("boards_checked") or 0
            )
            boards_succeeded = int(result.get("boards_succeeded") or 0)
            boards_empty = int(result.get("boards_empty") or 0)
            boards_failed = int(
                result.get("boards_failed")
                or len(result.get("errors") or []) or 0
            )
            boards_skipped = int(result.get("boards_skipped") or 0)
            boards_configured = max(
                boards_configured, boards_attempted + boards_skipped
            )

        state = determine_scan_state(
            boards_configured, boards_attempted, boards_failed, boards_skipped
        )

        if board_rows:
            completed_rows = [
                row for row in board_rows
                if row.get("status") in {"success", "empty"}
            ]
            if completed_rows and all(
                row.get("listings_received") is not None
                for row in completed_rows
            ):
                listings_received = sum(
                    int(row.get("listings_received") or 0)
                    for row in completed_rows
                )
            else:
                listings_received = None
        else:
            listings_received = result.get("listings_received")

        eligible_total = (
            None if listings_received is None
            else scan_totals["eligible_after_normalization"]
        )

        error_code = None
        error_detail = None
        if state == "partial_failure":
            error_code = "PARTIAL_FAILURE"
            error_detail = (
                f"{boards_failed} of {boards_attempted} attempted boards failed; "
                f"{boards_skipped} skipped."
            )[:200]
        elif state == "failure":
            failed_rows = [
                row for row in board_rows
                if row.get("status") in {"failure", "partial_failure"}
                and row.get("error_code")
            ]
            if failed_rows:
                error_code = failed_rows[0]["error_code"]
                error_detail = failed_rows[0].get("error_detail")
            else:
                error_code = "SCAN_FAILURE"
                error_detail = (
                    f"{boards_failed} of {boards_attempted} attempted boards failed."
                )[:200]

        started_at = result.get("started_at")
        if started_at is None:
            starts = [
                row.get("started_at") for row in board_rows
                if row.get("started_at")
            ]
            started_at = min(starts) if starts else None

        scan_summary = {
            "scan_id": scan_id,
            "started_at": started_at,
            "finished_at": result.get("finished_at") or checked_at,
            "duration_ms": result.get("duration_ms"),
            "state": state,
            "boards_configured": boards_configured,
            "boards_attempted": boards_attempted,
            "boards_succeeded": boards_succeeded,
            "boards_empty": boards_empty,
            "boards_failed": boards_failed,
            "boards_skipped": boards_skipped,
            "listings_received": listings_received,
            "eligible_after_normalization": eligible_total,
            "relevance_accepted": scan_totals["relevance_accepted"],
            "rejected_relevance": scan_totals["rejected_relevance"],
            "rejected_validation": scan_totals["rejected_validation"],
            "missing_required_fields": scan_totals["missing_required_fields"],
            "inserted_new": scan_totals["inserted_new"],
            "updated_existing": scan_totals["updated_existing"],
            "unchanged_duplicate": scan_totals["unchanged_duplicate"],
            "lifecycle_deactivated": lifecycle_deactivated,
            "lifecycle_boards_checked": lifecycle_boards_checked,
            "error_code": error_code,
            "error_detail": error_detail,
        }
        save_scan_accounting(c, scan_summary, board_rows)

    if state == "partial_failure":
        prefix = "Live scan completed with partial failures."
    elif state == "failure":
        prefix = "Live scan failed for all attempted boards."
    else:
        prefix = "Live scan complete."

    listings_found_text = (
        str(result.get('listings_found', 0))
        if scan_summary.get("listings_received") is not None
        else "Unknown"
    )
    flash(
        prefix + ' Boards checked: '
        + str(result.get('boards_checked', 0))
        + '. Total listings found: '
        + listings_found_text
        + '. Relevant HR listings: '
        + str(len(result.get('jobs', [])) - counts['irrelevant'] - counts['other'])
        + '. Irrelevant listings skipped: '
        + str(counts['irrelevant'])
        + '. New jobs saved: '
        + str(counts['saved'])
        + '. Existing jobs enriched: '
        + str(counts['updated'])
        + '. Duplicates skipped: '
        + str(counts['duplicate'])
        + '. Blocked: '
        + str(counts['blocked'])
        + '.'
    )

    for error in result.get('errors', [])[:3]:
        flash('Discovery issue: ' + (bounded_error_detail(error) or ''))

    return redirect(url_for('index'))


@app.route('/import', methods=['POST'])
def import_csv():
    file = request.files.get('file')
    if not file:
        flash('Choose a CSV file first.')
        return redirect(url_for('index'))

    try:
        stream = io.StringIO(file.stream.read().decode('utf-8-sig'))
        reader = csv.DictReader(stream)
        required = {'title', 'company', 'location', 'salary', 'description', 'url'}

        if not reader.fieldnames or not required.issubset(
            {x.strip().lower() for x in reader.fieldnames}
        ):
            raise ValueError(
                'Required columns: title, company, location, salary, description, url. '
                'Optional: employment_type, source, posted_date, source_type, contract_duration, weekly_hours.'
            )

        saved = duplicates = blocked = internships = 0
        for row in reader:
            normalized = {
                str(k).strip().lower(): (v or '').strip()
                for k, v in row.items() if k
            }
            normalized.setdefault('employment_type', '')
            normalized.setdefault('source', 'CSV import')
            normalized.setdefault('source_type', '')
            result = save_job(normalized)
            if result == 'saved':
                saved += 1
            elif result == 'duplicate':
                duplicates += 1
            elif result == 'blocked':
                blocked += 1
            elif result == 'internship':
                internships += 1

        flash(
            f'Imported {saved} new listings. '
            f'{duplicates} duplicates skipped. {blocked} blocked-source listings excluded. '
            f'{internships} internships excluded.'
        )

    except Exception as e:
        flash(f'Import failed: {e}')

    return redirect(url_for('index'))



@app.route('/job/<int:job_id>/save', methods=['POST'])
def toggle_saved_job(job_id):
    saved = request.form.get('saved', '1').strip()

    if saved not in {'0', '1'}:
        return 'Invalid saved-job value.', 400

    with db() as c:
        cursor = c.execute(
            'UPDATE jobs SET is_saved=? WHERE id=?',
            (int(saved), job_id)
        )

        if cursor.rowcount == 0:
            return 'Job not found.', 404

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return {'ok': True, 'saved': saved == '1', 'job_id': job_id}

    if saved == '1':
        return redirect(url_for('index', saved='1'))

    return redirect(url_for('index'))


@app.route('/job/<int:job_id>')
def detail(job_id):
    with db() as c:
        job = c.execute(
            'SELECT * FROM jobs WHERE id=?', (job_id,)
        ).fetchone()
        contacts = c.execute(
            "SELECT * FROM job_contacts WHERE job_id=? ORDER BY name COLLATE NOCASE, id",
            (job_id,)
        ).fetchall()
        events = c.execute(
            """SELECT e.event_type, e.title, e.notes, e.event_date,
                      e.previous_value, e.new_value, e.recorded_at, e.id,
                      COALESCE(e.event_date, substr(e.recorded_at, 1, 10)) AS sort_date,
                      e.event_time, e.event_location, e.event_format,
                      e.contact_id, c.name AS contact_name, c.role AS contact_role,
                      CASE WHEN e.event_type IN ('interview', 'phone_screen')
                           THEN COALESCE(
                               e.event_status,
                               CASE WHEN e.event_date < date('now')
                                    THEN 'completed' ELSE 'scheduled' END
                           )
                           ELSE NULL END AS event_status
               FROM application_events e
               LEFT JOIN job_contacts c
                 ON c.id=e.contact_id AND c.job_id=e.job_id
               WHERE e.job_id=?
               UNION ALL
               SELECT
                   CASE action
                       WHEN 'completed' THEN 'follow_up_completed'
                       ELSE 'follow_up_snoozed'
                   END AS event_type,
                   CASE action
                       WHEN 'completed' THEN 'Follow-up completed'
                       ELSE 'Follow-up snoozed'
                   END AS title,
                   CASE
                       WHEN new_due_date IS NULL
                           THEN 'Previous due date: ' || previous_due_date || '. Reminder cleared.'
                       ELSE 'Previous due date: ' || previous_due_date ||
                            '. New due date: ' || new_due_date || '.'
                   END AS notes,
                   substr(recorded_at, 1, 10) AS event_date,
                   previous_due_date AS previous_value,
                   new_due_date AS new_value,
                   recorded_at,
                   id,
                   substr(recorded_at, 1, 10) AS sort_date,
                   NULL AS event_time, NULL AS event_location,
                   NULL AS event_format, NULL AS contact_id,
                   NULL AS contact_name, NULL AS contact_role,
                   NULL AS event_status
               FROM follow_up_history
               WHERE job_id=?
               ORDER BY sort_date DESC, recorded_at DESC, id DESC
               LIMIT 100""",
            (job_id, job_id)
        ).fetchall()
        preparation_rows = c.execute(
            "SELECT * FROM interview_preparations WHERE job_id=?",
            (job_id,)
        ).fetchall()
        debrief_rows = c.execute(
            "SELECT * FROM interview_debriefs WHERE job_id=?",
            (job_id,)
        ).fetchall()
        master_resume = c.execute(
            """SELECT id, display_name, original_filename, extracted_text
               FROM resumes WHERE is_master=1 LIMIT 1"""
        ).fetchone()
    if not job:
        return 'Job not found', 404

    interview_prep_by_event = {}
    for row in preparation_rows:
        preparation = dict(row)
        try:
            completed_tasks = json.loads(preparation.get("completed_tasks") or "[]")
        except (TypeError, ValueError):
            completed_tasks = []
        if not isinstance(completed_tasks, list):
            completed_tasks = []
        preparation["completed_tasks"] = [
            task_id for task_id in completed_tasks
            if task_id in INTERVIEW_PREP_TASK_IDS
        ]
        interview_prep_by_event[preparation["event_id"]] = preparation

    interview_debrief_by_event = {
        row["event_id"]: dict(row) for row in debrief_rows
    }

    def evaluation_items(raw):
        try:
            items = json.loads(raw or '[]')
        except (TypeError, ValueError):
            return []
        if not isinstance(items, list):
            return []
        return [
            str(item) for item in items
            if item is not None and str(item).strip()
        ]

    reasons = evaluation_items(job['reasons'])
    gaps = evaluation_items(job['gaps'])
    resume_match = None
    if master_resume:
        resume_match = compare_resume_to_job(
            master_resume['extracted_text'] or '',
            job['description'] or '',
            job['title'] or ''
        )
    return render_template(
        'detail.html', job=job, reasons=reasons, gaps=gaps,
        master_resume=master_resume, resume_match=resume_match,
        application_events=events, job_contacts=contacts,
        interview_prep_by_event=interview_prep_by_event,
        interview_prep_checklist=INTERVIEW_PREP_CHECKLIST,
        interview_debrief_by_event=interview_debrief_by_event,
        today_date=date.today().isoformat()
    )


@app.route('/job/<int:job_id>/timeline', methods=['POST'])
def add_application_timeline_event(job_id):
    allowed_types = {
        'note': 'Note',
        'phone_screen': 'Phone screen',
        'interview': 'Interview',
        'recruiter_contact': 'Recruiter contact',
        'offer': 'Offer update',
        'other': 'Other'
    }
    event_type = request.form.get('event_type', 'note').strip()
    title = request.form.get('title', '').strip()
    notes = request.form.get('notes', '').strip()
    event_date = request.form.get('event_date', '').strip()
    event_time = request.form.get('event_time', '').strip()
    event_location = request.form.get('event_location', '').strip()
    event_format = request.form.get('event_format', '').strip()
    contact_value = request.form.get('contact_id', '').strip()

    if event_type not in allowed_types:
        return "Invalid timeline event type.", 400
    if not title:
        return "A timeline title is required.", 400
    if len(title) > 160 or len(notes) > 5000:
        return "Timeline entry is too long.", 400
    if len(event_location) > 240:
        return "Interview location must be 240 characters or fewer.", 400
    if event_format not in {"", "In person", "Video", "Phone", "Other"}:
        return "Invalid interview format.", 400
    if event_time:
        try:
            datetime.strptime(event_time, "%H:%M")
        except ValueError:
            return "Invalid interview time.", 400
    if event_date:
        try:
            date.fromisoformat(event_date)
        except ValueError:
            return "Invalid timeline date.", 400
    has_interview_logistics = bool(event_time or event_location or event_format)
    if (has_interview_logistics or contact_value) and not event_date:
        return "Contact or interview details require an event date.", 400
    if has_interview_logistics and event_type not in {"interview", "phone_screen"}:
        return "Scheduling details can only be added to interviews or phone screens.", 400
    if contact_value and event_type not in {"interview", "phone_screen", "recruiter_contact"}:
        return "Contacts can only be linked to interviews, phone screens, or recruiter contact entries.", 400
    if contact_value:
        try:
            contact_id = int(contact_value)
        except ValueError:
            return "Invalid contact selection.", 400
    else:
        contact_id = None

    with db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE id=?", (job_id,)).fetchone() is None:
            return "Job not found.", 404
        if contact_id is not None and c.execute(
            "SELECT 1 FROM job_contacts WHERE id=? AND job_id=?",
            (contact_id, job_id)
        ).fetchone() is None:
            return "Selected contact does not belong to this job.", 400
        record_application_event(
            c, job_id, event_type, title, notes, event_date,
            event_time=event_time, event_location=event_location,
            event_format=event_format, contact_id=contact_id,
            event_status="scheduled" if event_type in {"interview", "phone_screen"} else None
        )

    return redirect(url_for('detail', job_id=job_id) + '#application-timeline')




def validate_job_contact_form():
    name = request.form.get("name", "").strip()
    role = request.form.get("role", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    linkedin_url = request.form.get("linkedin_url", "").strip()
    notes = request.form.get("notes", "").strip()
    if not name:
        return None, "A contact name is required."
    if len(name) > 120 or len(role) > 120:
        return None, "Name and role must be 120 characters or fewer."
    if len(email) > 254 or len(phone) > 40 or len(linkedin_url) > 500 or len(notes) > 2000:
        return None, "One or more contact fields exceed the allowed length."
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return None, "Enter a valid email address."
    if linkedin_url:
        parsed = urlparse(linkedin_url)
        if parsed.scheme != "https" or parsed.hostname not in {"linkedin.com", "www.linkedin.com"}:
            return None, "LinkedIn URL must use https://www.linkedin.com."
    return {
        "name": name, "role": role, "email": email, "phone": phone,
        "linkedin_url": linkedin_url, "notes": notes
    }, None



@app.route('/job/<int:job_id>/timeline/<int:event_id>/status', methods=['POST'])
def update_interview_status(job_id, event_id):
    requested_status = request.form.get("status", "").strip()
    if requested_status not in {"completed", "cancelled"}:
        return "Invalid interview status.", 400

    with db() as c:
        event = c.execute(
            """SELECT id, event_type, title, event_date, event_status
               FROM application_events WHERE id=? AND job_id=?""",
            (event_id, job_id)
        ).fetchone()
        if event is None:
            return "Interview event not found.", 404
        if event["event_type"] not in {"interview", "phone_screen"}:
            return "Only interviews and phone screens have scheduling status.", 400
        current_status = event["event_status"]
        if current_status is None:
            current_status = (
                "completed"
                if event["event_date"] and event["event_date"] < date.today().isoformat()
                else "scheduled"
            )
        if current_status != "scheduled":
            return "Only scheduled interviews can be updated.", 409

        c.execute(
            "UPDATE application_events SET event_status=? WHERE id=? AND job_id=?",
            (requested_status, event_id, job_id)
        )
        label = "Interview completed" if requested_status == "completed" else "Interview cancelled"
        record_application_event(
            c, job_id, "interview_status", label,
            event["title"], date.today().isoformat(),
            previous_value=current_status, new_value=requested_status
        )

    return redirect(url_for("detail", job_id=job_id) + "#application-timeline")


@app.route('/job/<int:job_id>/timeline/<int:event_id>/debrief', methods=['POST'])
def save_interview_debrief(job_id, event_id):
    overall_impression = request.form.get("overall_impression", "").strip()
    if overall_impression not in {"positive", "mixed", "negative"}:
        return "Choose a valid overall interview impression.", 400

    fields = {
        "went_well": request.form.get("went_well", "").strip(),
        "concerns": request.form.get("concerns", "").strip(),
        "next_steps": request.form.get("next_steps", "").strip()
    }
    score_fields = {}
    for name in (
        "role_fit_score", "manager_fit_score", "culture_fit_score",
        "compensation_fit_score", "growth_fit_score"
    ):
        raw_score = request.form.get(name, "").strip()
        if not raw_score:
            score_fields[name] = None
            continue
        try:
            score = int(raw_score)
        except ValueError:
            return "Interview scorecard ratings must be whole numbers from 1 to 5.", 400
        if score < 1 or score > 5:
            return "Interview scorecard ratings must be from 1 to 5.", 400
        score_fields[name] = score
    follow_up_date = request.form.get("follow_up_date", "").strip()
    if follow_up_date:
        try:
            parsed_follow_up_date = date.fromisoformat(follow_up_date)
        except ValueError:
            return "Enter a valid follow-up date.", 400
        if parsed_follow_up_date < date.today():
            return "A follow-up reminder cannot be scheduled in the past.", 400
    if any(len(value) > 5000 for value in fields.values()):
        return "Interview debrief fields must be 5,000 characters or fewer.", 400

    with db() as c:
        event = c.execute(
            """SELECT event_type, event_date, event_status
               FROM application_events WHERE id=? AND job_id=?""",
            (event_id, job_id)
        ).fetchone()
        if event is None:
            return "Interview event not found.", 404
        if event["event_type"] not in {"interview", "phone_screen"}:
            return "Debriefs can only be saved for interviews or phone screens.", 400
        current_status = event["event_status"]
        if current_status is None:
            current_status = (
                "completed"
                if event["event_date"] and event["event_date"] < date.today().isoformat()
                else "scheduled"
            )
        if current_status != "completed":
            return "Complete the interview before saving a debrief.", 409

        c.execute(
            """INSERT INTO interview_debriefs
               (job_id, event_id, overall_impression, went_well, concerns, next_steps,
                role_fit_score, manager_fit_score, culture_fit_score,
                compensation_fit_score, growth_fit_score)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(event_id) DO UPDATE SET
                   overall_impression=excluded.overall_impression,
                   went_well=excluded.went_well,
                   concerns=excluded.concerns,
                   next_steps=excluded.next_steps,
                   role_fit_score=excluded.role_fit_score,
                   manager_fit_score=excluded.manager_fit_score,
                   culture_fit_score=excluded.culture_fit_score,
                   compensation_fit_score=excluded.compensation_fit_score,
                   growth_fit_score=excluded.growth_fit_score,
                   updated_at=CURRENT_TIMESTAMP""",
            (
                job_id, event_id, overall_impression,
                fields["went_well"], fields["concerns"], fields["next_steps"],
                score_fields["role_fit_score"], score_fields["manager_fit_score"],
                score_fields["culture_fit_score"], score_fields["compensation_fit_score"],
                score_fields["growth_fit_score"]
            )
        )
        if follow_up_date:
            job = c.execute(
                "SELECT follow_up_date FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
            if job is None:
                return "Job not found.", 404
            previous_follow_up_date = (job["follow_up_date"] or "").strip()
            if previous_follow_up_date != follow_up_date:
                c.execute(
                    "UPDATE jobs SET follow_up_date=? WHERE id=?",
                    (follow_up_date, job_id)
                )
                record_application_event(
                    c, job_id, "follow_up_date_changed",
                    "Follow-up date updated",
                    f"{previous_follow_up_date or 'Not set'} -> {follow_up_date}",
                    follow_up_date,
                    previous_follow_up_date or None, follow_up_date
                )

    return redirect(url_for("detail", job_id=job_id) + f"#timeline-event-{event_id}")


@app.route('/job/<int:job_id>/timeline/<int:event_id>/prep', methods=['POST'])
def save_interview_preparation(job_id, event_id):
    fields = {
        "company_research": request.form.get("company_research", "").strip(),
        "talking_points": request.form.get("talking_points", "").strip(),
        "star_examples": request.form.get("star_examples", "").strip(),
        "questions_to_ask": request.form.get("questions_to_ask", "").strip(),
        "compensation_notes": request.form.get("compensation_notes", "").strip()
    }
    if any(len(value) > 5000 for value in fields.values()):
        return "Interview preparation fields must be 5,000 characters or fewer.", 400
    completed_tasks = request.form.getlist("completed_tasks")
    if not set(completed_tasks).issubset(INTERVIEW_PREP_TASK_IDS):
        return "Invalid interview preparation checklist item.", 400
    checklist_json = json.dumps(sorted(set(completed_tasks)))

    with db() as c:
        event = c.execute(
            """SELECT event_type, event_date, event_status
               FROM application_events WHERE id=? AND job_id=?""",
            (event_id, job_id)
        ).fetchone()
        if event is None:
            return "Interview event not found.", 404
        if event["event_type"] not in {"interview", "phone_screen"}:
            return "Preparation notes can only be saved for interviews or phone screens.", 400
        current_status = event["event_status"]
        if current_status is None:
            current_status = (
                "completed"
                if event["event_date"] and event["event_date"] < date.today().isoformat()
                else "scheduled"
            )
        if current_status != "scheduled":
            return "Preparation notes can only be updated for scheduled interviews.", 409

        c.execute(
            """INSERT INTO interview_preparations
               (job_id, event_id, company_research, talking_points,
                star_examples, questions_to_ask, compensation_notes,
                completed_tasks)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(event_id) DO UPDATE SET
                   company_research=excluded.company_research,
                   talking_points=excluded.talking_points,
                   star_examples=excluded.star_examples,
                   questions_to_ask=excluded.questions_to_ask,
                   compensation_notes=excluded.compensation_notes,
                   completed_tasks=excluded.completed_tasks,
                   updated_at=CURRENT_TIMESTAMP""",
            (
                job_id, event_id, fields["company_research"],
                fields["talking_points"], fields["star_examples"],
                fields["questions_to_ask"], fields["compensation_notes"],
                checklist_json
            )
        )

    return redirect(url_for("detail", job_id=job_id) + f"#timeline-event-{event_id}")


@app.route('/job/<int:job_id>/timeline/<int:event_id>/schedule', methods=['POST'])
def update_interview_schedule(job_id, event_id):
    event_date = request.form.get("event_date", "").strip()
    event_time = request.form.get("event_time", "").strip()
    event_format = request.form.get("event_format", "").strip()
    event_location = request.form.get("event_location", "").strip()
    contact_value = request.form.get("contact_id", "").strip()

    if not event_date:
        return "An interview date is required.", 400
    try:
        parsed_date = date.fromisoformat(event_date)
    except ValueError:
        return "Invalid interview date.", 400
    if parsed_date < date.today():
        return "A scheduled interview cannot be moved to a past date.", 400
    if event_time:
        try:
            datetime.strptime(event_time, "%H:%M")
        except ValueError:
            return "Invalid interview time.", 400
    if event_format not in {"", "In person", "Video", "Phone", "Other"}:
        return "Invalid interview format.", 400
    if len(event_location) > 240:
        return "Interview location must be 240 characters or fewer.", 400
    if contact_value:
        try:
            contact_id = int(contact_value)
        except ValueError:
            return "Invalid contact selection.", 400
    else:
        contact_id = None

    with db() as c:
        event = c.execute(
            """SELECT id, event_type, title, event_date, event_time,
                      event_format, event_location, contact_id, event_status
               FROM application_events WHERE id=? AND job_id=?""",
            (event_id, job_id)
        ).fetchone()
        if event is None:
            return "Interview event not found.", 404
        if event["event_type"] not in {"interview", "phone_screen"}:
            return "Only interviews and phone screens can be rescheduled.", 400
        current_status = event["event_status"]
        if current_status is None:
            current_status = (
                "completed"
                if event["event_date"] and event["event_date"] < date.today().isoformat()
                else "scheduled"
            )
        if current_status != "scheduled":
            return "Only scheduled interviews can be rescheduled.", 409
        if contact_id is not None and c.execute(
            "SELECT 1 FROM job_contacts WHERE id=? AND job_id=?",
            (contact_id, job_id)
        ).fetchone() is None:
            return "Selected contact does not belong to this job.", 400

        previous = {
            "date": event["event_date"],
            "time": event["event_time"] or "",
            "format": event["event_format"] or "",
            "location": event["event_location"] or "",
            "contact_id": event["contact_id"]
        }
        updated = {
            "date": event_date,
            "time": event_time,
            "format": event_format,
            "location": event_location,
            "contact_id": contact_id
        }
        if previous != updated:
            c.execute(
                """UPDATE application_events
                   SET event_date=?, event_time=?, event_format=?,
                       event_location=?, contact_id=?
                   WHERE id=? AND job_id=?""",
                (event_date, event_time or None, event_format or None,
                 event_location or None, contact_id, event_id, job_id)
            )
            record_application_event(
                c, job_id, "interview_rescheduled", "Interview schedule updated",
                event["title"], date.today().isoformat(),
                previous_value=json.dumps(previous, sort_keys=True),
                new_value=json.dumps(updated, sort_keys=True)
            )

    return redirect(url_for("detail", job_id=job_id) + f"#timeline-event-{event_id}")


@app.route('/job/<int:job_id>/contacts', methods=['POST'])
def add_job_contact(job_id):
    values, error = validate_job_contact_form()
    if error:
        return error, 400
    with db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE id=?", (job_id,)).fetchone() is None:
            return "Job not found.", 404
        c.execute(
            """INSERT INTO job_contacts
               (job_id, name, role, email, phone, linkedin_url, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (job_id, values["name"], values["role"], values["email"],
             values["phone"], values["linkedin_url"], values["notes"])
        )
        record_application_event(
            c, job_id, "contact_added", "Contact added: " + values["name"],
            values["role"]
        )
    return redirect(url_for("detail", job_id=job_id) + "#job-contacts")


@app.route('/job/<int:job_id>/contacts/<int:contact_id>', methods=['POST'])
def update_job_contact(job_id, contact_id):
    values, error = validate_job_contact_form()
    if error:
        return error, 400
    with db() as c:
        contact = c.execute(
            "SELECT id, name FROM job_contacts WHERE id=? AND job_id=?",
            (contact_id, job_id)
        ).fetchone()
        if contact is None:
            return "Contact not found.", 404
        c.execute(
            """UPDATE job_contacts
               SET name=?, role=?, email=?, phone=?, linkedin_url=?, notes=?,
                   updated_at=CURRENT_TIMESTAMP
               WHERE id=? AND job_id=?""",
            (values["name"], values["role"], values["email"], values["phone"],
             values["linkedin_url"], values["notes"], contact_id, job_id)
        )
        record_application_event(
            c, job_id, "contact_updated", "Contact updated: " + values["name"],
            "Previous name: " + contact["name"]
        )
    return redirect(url_for("detail", job_id=job_id) + "#job-contacts")


@app.route('/job/<int:job_id>/contacts/<int:contact_id>/delete', methods=['POST'])
def delete_job_contact(job_id, contact_id):
    with db() as c:
        contact = c.execute(
            "SELECT name FROM job_contacts WHERE id=? AND job_id=?",
            (contact_id, job_id)
        ).fetchone()
        if contact is None:
            return "Contact not found.", 404
        c.execute("DELETE FROM job_contacts WHERE id=? AND job_id=?", (contact_id, job_id))
        record_application_event(
            c, job_id, "contact_removed", "Contact removed: " + contact["name"]
        )
    return redirect(url_for("detail", job_id=job_id) + "#job-contacts")


@app.route('/export.csv')
def export_csv():
    """Export every tracked job and all stored fields as CSV."""
    with db() as c:
        cursor = c.execute("SELECT * FROM jobs ORDER BY id DESC")
        columns = [item[0] for item in cursor.description]
        rows = cursor.fetchall()

    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()

    for row in rows:
        writer.writerow(dict(row))

    response = Response(
        output.getvalue().encode("utf-8-sig"),
        mimetype="text/csv"
    )
    response.headers["Content-Disposition"] = (
        "attachment; filename=midwest_hr_job_hunter_export.csv"
    )
    return response



@app.route('/job/<int:job_id>/application', methods=['POST'])
def update_application_tracking(job_id):
    status = request.form.get('application_status', 'Interested').strip()
    allowed = {
        'Interested', 'Preparing Application', 'Applied',
        'Interviewing', 'Offer', 'Rejected', 'Withdrawn'
    }

    if status not in allowed:
        return "Invalid application status.", 400

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        with db() as c:
            job = c.execute(
                "SELECT application_status FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
            if job is None:
                return {'ok': False, 'error': 'Job not found.'}, 404
            previous_status = job['application_status'] or 'Interested'
            c.execute(
                'UPDATE jobs SET application_status=? WHERE id=?',
                (status, job_id)
            )
            if previous_status != status:
                record_application_event(
                    c, job_id, 'status_changed', 'Application stage changed',
                    f"{previous_status} -> {status}",
                    date.today().isoformat(), previous_status, status
                )
        return {'ok': True, 'status': status}

    application_date = request.form.get('application_date', '').strip()
    follow_up_date = request.form.get('follow_up_date', '').strip()
    application_notes = request.form.get('application_notes', '').strip()

    for field_name, value in (
        ('application date', application_date),
        ('follow-up date', follow_up_date)
    ):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                return f"Invalid {field_name}.", 400

    with db() as c:
        job = c.execute(
            """SELECT application_status, application_date,
                      follow_up_date, application_notes
               FROM jobs WHERE id=?""",
            (job_id,)
        ).fetchone()
        if job is None:
            return "Job not found.", 404

        previous_status = job['application_status'] or 'Interested'
        previous_application_date = job['application_date'] or ''
        previous_follow_up_date = job['follow_up_date'] or ''
        previous_notes = job['application_notes'] or ''

        c.execute("""
            UPDATE jobs
            SET application_status=?,
                application_date=?,
                follow_up_date=?,
                application_notes=?
            WHERE id=?
        """, (
            status, application_date, follow_up_date,
            application_notes, job_id
        ))

        event_date = date.today().isoformat()
        if previous_status != status:
            record_application_event(
                c, job_id, 'status_changed', 'Application stage changed',
                f"{previous_status} -> {status}", event_date,
                previous_status, status
            )
        if previous_application_date != application_date:
            record_application_event(
                c, job_id, 'application_date_changed',
                'Application date updated',
                f"{previous_application_date or 'Not set'} -> {application_date or 'Cleared'}",
                application_date or event_date,
                previous_application_date or None, application_date or None
            )
        if previous_follow_up_date != follow_up_date:
            record_application_event(
                c, job_id, 'follow_up_date_changed',
                'Follow-up date updated',
                f"{previous_follow_up_date or 'Not set'} -> {follow_up_date or 'Cleared'}",
                follow_up_date or event_date,
                previous_follow_up_date or None, follow_up_date or None
            )
        if previous_notes != application_notes and application_notes:
            record_application_event(
                c, job_id, 'notes_updated', 'Application notes updated',
                'The application notes field was edited.', event_date
            )

    return redirect(f"/job/{job_id}")




@app.route('/job/<int:job_id>/follow-up', methods=['POST'])
def update_follow_up_action(job_id):
    action = request.form.get('action', '').strip()

    if action == 'complete':
        follow_up_date = ''
    elif action == 'snooze_7':
        follow_up_date = (date.today() + timedelta(days=7)).isoformat()
    else:
        return "Invalid follow-up action.", 400

    with db() as c:
        job = c.execute(
            """SELECT id, title, company, follow_up_date
               FROM jobs WHERE id=?""",
            (job_id,)
        ).fetchone()
        if job is None:
            return "Job not found.", 404
        previous_due_date = (job['follow_up_date'] or '').strip()
        if not previous_due_date:
            return "No scheduled follow-up exists for this job.", 409

        c.execute(
            """INSERT INTO follow_up_history
               (job_id, job_title, company, action, previous_due_date, new_due_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                job_id, job['title'] or 'Untitled job', job['company'] or '',
                'completed' if action == 'complete' else 'snoozed',
                previous_due_date, follow_up_date or None
            )
        )
        c.execute(
            'UPDATE jobs SET follow_up_date=? WHERE id=?',
            (follow_up_date, job_id)
        )
        record_application_event(
            c, job_id,
            'follow_up_completed' if action == 'complete' else 'follow_up_snoozed',
            'Follow-up completed' if action == 'complete' else 'Follow-up snoozed',
            f"Previous due date: {previous_due_date}. "
            + (f"New due date: {follow_up_date}." if follow_up_date else "Reminder cleared."),
            date.today().isoformat(), previous_due_date, follow_up_date or None
        )

    return redirect('/#follow-up')


# ---------------------------------------------------------------------------
# Private resume library
# ---------------------------------------------------------------------------

def extract_resume_text(data, extension):
    """Validate and extract text from PDF or DOCX."""
    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF header.")
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")
        if len(reader.pages) > 100:
            raise ValueError("PDF exceeds the 100-page limit.")
        return "\n\n".join(
            page.extract_text() or "" for page in reader.pages
        ).strip()

    if extension == ".docx":
        stream = io.BytesIO(data)
        if not zipfile.is_zipfile(stream):
            raise ValueError("Invalid DOCX archive.")

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            total_size = sum(item.file_size for item in archive.infolist())
            if (
                "[Content_Types].xml" not in names
                or "word/document.xml" not in names
                or len(names) > 2000
                or total_size > 30 * 1024 * 1024
            ):
                raise ValueError("Invalid or oversized DOCX.")

        document = Document(io.BytesIO(data))
        parts = [
            paragraph.text for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]
        for table in document.tables:
            for row in table.rows:
                parts.append(
                    " | ".join(cell.text.strip() for cell in row.cells)
                )
        return "\n".join(parts).strip()

    raise ValueError("Only PDF and DOCX are supported.")


@app.route("/resumes", methods=["GET", "POST"])
def resume_manager():
    if request.method == "POST":
        uploaded = request.files.get("resume")

        if uploaded is None or not uploaded.filename:
            flash("Choose a PDF or DOCX resume.", "error")
            return redirect(url_for("resume_manager"))

        original = uploaded.filename.replace("\\", "/").split("/")[-1].strip()
        extension = Path(original).suffix.lower()

        if extension not in {".pdf", ".docx"}:
            flash("Unsupported file type. Upload PDF or DOCX.", "error")
            return redirect(url_for("resume_manager"))

        data = uploaded.stream.read(MAX_RESUME_BYTES + 1)

        if not data:
            flash("The selected file is empty.", "error")
            return redirect(url_for("resume_manager"))

        if len(data) > MAX_RESUME_BYTES:
            flash("Resume files must be 10 MB or smaller.", "error")
            return redirect(url_for("resume_manager"))

        try:
            extracted = extract_resume_text(data, extension)
        except Exception:
            flash(
                "The document could not be read. Check that it is a valid, "
                "unprotected PDF or DOCX file.",
                "error",
            )
            return redirect(url_for("resume_manager"))

        storage = Path(RESUME_STORAGE)
        storage.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(storage, 0o700)
        except OSError:
            pass

        stored_name = uuid.uuid4().hex + extension
        destination = storage / stored_name

        try:
            with destination.open("xb") as output:
                output.write(data)
            try:
                os.chmod(destination, 0o600)
            except OSError:
                pass

            with db() as c:
                is_first = (
                    c.execute("SELECT COUNT(*) FROM resumes").fetchone()[0] == 0
                )
                c.execute("""
                    INSERT INTO resumes (
                        original_filename, stored_filename, display_name,
                        content_type, file_size_bytes, sha256,
                        extracted_text, parse_status, is_master
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    original,
                    stored_name,
                    request.form.get("display_name", "").strip()
                    or Path(original).stem,
                    "application/pdf" if extension == ".pdf"
                    else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    len(data),
                    hashlib.sha256(data).hexdigest(),
                    extracted,
                    "parsed" if extracted else "no_text",
                    1 if is_first else 0,
                ))
        except Exception:
            destination.unlink(missing_ok=True)
            raise

        if extracted:
            flash("Resume uploaded and text extracted.", "success")
        else:
            flash(
                "Resume uploaded, but no selectable text was found. "
                "Scanned PDFs may require OCR.",
                "warning",
            )
        return redirect(url_for("resume_manager"))

    with db() as c:
        resumes = c.execute("""
            SELECT id, original_filename, display_name, file_size_bytes,
                   parse_status, is_master, created_at
            FROM resumes
            ORDER BY is_master DESC, created_at DESC, id DESC
        """).fetchall()

        selected_id = request.args.get("id", type=int)
        selected = None

        if selected_id:
            selected = c.execute(
                "SELECT * FROM resumes WHERE id=?", (selected_id,)
            ).fetchone()

        if selected is None and resumes:
            selected = c.execute("""
                SELECT * FROM resumes
                ORDER BY is_master DESC, created_at DESC, id DESC
                LIMIT 1
            """).fetchone()

    return render_template(
        "resumes.html",
        resumes=resumes,
        selected=selected,
        analysis=analyze_resume_text(selected["extracted_text"] or "") if selected else None,
    )


@app.route("/resumes/<int:resume_id>/master", methods=["POST"])
def set_master_resume(resume_id):
    with db() as c:
        exists = c.execute(
            "SELECT id FROM resumes WHERE id=?", (resume_id,)
        ).fetchone()

        if not exists:
            return "Resume not found.", 404

        c.execute("UPDATE resumes SET is_master=0")
        c.execute("""
            UPDATE resumes
            SET is_master=1, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
        """, (resume_id,))

    flash("Master resume updated.", "success")
    return redirect(url_for("resume_manager", id=resume_id))


@app.route("/resumes/<int:resume_id>/delete", methods=["POST"])
def delete_resume(resume_id):
    with db() as c:
        record = c.execute(
            "SELECT stored_filename FROM resumes WHERE id=?", (resume_id,)
        ).fetchone()

        if not record:
            return "Resume not found.", 404

        stored_name = record["stored_filename"]
        if stored_name != Path(stored_name).name:
            return "Invalid stored filename.", 400

        target = Path(RESUME_STORAGE) / stored_name
        c.execute("DELETE FROM resumes WHERE id=?", (resume_id,))

    try:
        target.unlink(missing_ok=True)
    except OSError:
        flash(
            "Resume record deleted, but its private file could not be removed.",
            "warning",
        )
        return redirect(url_for("resume_manager"))

    flash("Resume deleted.", "success")
    return redirect(url_for("resume_manager"))


@app.errorhandler(413)
def resume_upload_too_large(error):
    flash("The upload is too large. Maximum size is 10 MB.", "error")
    return redirect(url_for("resume_manager")), 413


# Initialize the database only when launching the application directly.
if __name__ == '__main__':
    init_db()
    app.run(host='127.0.0.1', port=5055, debug=False)
