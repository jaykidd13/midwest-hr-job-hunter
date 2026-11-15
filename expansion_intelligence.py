"""Expansion intelligence records, evidence handling, and transparent priority scoring.

Expansion projects are deliberately separate from job postings and employer ATS feeds.
The score is a research-priority heuristic, not a probability of an HR vacancy.
"""
import hashlib
import json
import math
import re
import sqlite3
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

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


STARTER_PROJECTS = (
    {"company":"Niowave","project_name":"Clinton County radiopharmaceutical manufacturing facility","city":"Clinton County","region":"Lansing region","state":"MI","project_type":"New facility","lifecycle_stage":"construction","lifecycle_stage_update":"construction","announcement_date":"2026-09-28","investment_amount":85000000,"investment_qualifier":"at_least","projected_jobs":73,"description":"MEDC reports more than $85 million in capital investment and at least 73 new jobs. The planned 80,000-square-foot facility adds production space, clean rooms, radiochemistry labs, warehousing, and offices. The investment is a reported minimum, not an exact total.","source_name":"Michigan Economic Development Corporation","source_url":"https://www.michiganbusiness.org/press-releases/2026/09/business-expansions-in-ingham-kent-oakland-counties/","evidence_summary":"MEDC's September 28, 2026 announcement says Niowave plans a new Clinton County facility, more than $85 million in capital investment, and at least 73 new jobs.","career_url":"https://niowaveinc.com/careers/","additional_evidence":{"source_name":"Niowave October 22, 2026 press release","source_type":"Company press release","source_url":"https://niowaveinc.com/u-s-labor-secretary-highlights-advanced-manufacturing-and-biotech-jobs-during-visit-to-niowave/","published_date":"2026-10-22","summary":"Niowave's October 22, 2026 release describes progress on construction of its second medical radioisotope production facility, with more than $85 million in investment, at least 73 expected jobs, and operations targeted for 2028."}},
    {"company":"Prism Controls","project_name":"Vergennes Township facility expansion","city":"Vergennes Township","region":"Kent County","state":"MI","project_type":"Facility expansion","lifecycle_stage":"announcement","announcement_date":"2026-09-28","investment_amount":3824583,"investment_qualifier":"exact","projected_jobs":28,"description":"MEDC reports a planned expansion that will nearly double the company's existing 15,000-square-foot facility and add equipment and production capacity.","source_name":"Michigan Economic Development Corporation","source_url":"https://www.michiganbusiness.org/press-releases/2026/09/business-expansions-in-ingham-kent-oakland-counties/","evidence_summary":"MEDC reports a $3,824,583 capital investment and 28 new jobs for Prism Controls' Vergennes Township facility expansion."},
    {"company":"Geotab","project_name":"Madison Heights engineering and automotive laboratory facility","city":"Madison Heights","region":"Oakland County","state":"MI","project_type":"New facility","lifecycle_stage":"announcement","announcement_date":"2026-09-28","investment_amount":1800000,"investment_qualifier":"approximately","projected_jobs":26,"description":"MEDC reports a new facility for automotive reverse engineering, embedded systems, and advanced software development. The investment is approximate.","source_name":"Michigan Economic Development Corporation","source_url":"https://www.michiganbusiness.org/press-releases/2026/09/business-expansions-in-ingham-kent-oakland-counties/","evidence_summary":"MEDC reports approximately $1.8 million in capital investment and at least 26 new jobs for Geotab's Madison Heights facility."},
    {"company":"Taylor Entrance Systems","project_name":"West Branch business development project","city":"West Branch","region":"Michigan","state":"MI","project_type":"Other","lifecycle_stage":"announcement","announcement_date":"2026-08-31","investment_amount":41940000,"investment_qualifier":"up_to","projected_jobs":92,"description":"The MEDC project report lists up to $41.94 million in project investment and 92 projected jobs. Project type is not specified in the report.","evidence_published_date":"2026-11-12","source_name":"Michigan Business Development Program project report","source_url":"https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/","evidence_summary":"MEDC's project report lists Taylor Entrance Systems in West Branch, approved August 31, 2026, with up to $41.94 million in investment and 92 projected jobs."},
    {"company":"Cooper Standard","project_name":"Fairview business development project","city":"Fairview","region":"Michigan","state":"MI","project_type":"Other","lifecycle_stage":"announcement","announcement_date":"2026-08-31","investment_amount":2000000,"investment_qualifier":"up_to","projected_jobs":36,"description":"The MEDC project report lists up to $2 million in project investment and 36 projected jobs. Project type is not specified in the report.","source_name":"Michigan Business Development Program project report","source_url":"https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/","evidence_summary":"MEDC's project report lists Cooper Standard's Fairview project, approved August 31, 2026, with up to $2 million in investment and 36 projected jobs."},
    {"company":"R.W. LaPine","project_name":"Kalamazoo business development project","city":"Kalamazoo","region":"Kalamazoo County","state":"MI","project_type":"Other","lifecycle_stage":"announcement","announcement_date":"2026-07-21","investment_amount":9500000,"investment_qualifier":"up_to","projected_jobs":70,"description":"The MEDC project report lists up to $9.5 million in project investment and 70 projected jobs. Project type is not specified in the report.","source_name":"Michigan Business Development Program project report","source_url":"https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/","evidence_summary":"MEDC's project report lists R.W. LaPine in Kalamazoo, approved July 21, 2026, with up to $9.5 million in investment and 70 projected jobs."},
    {"company":"Shoulder Innovations","project_name":"Byron Township headquarters and distribution center","city":"Byron Township","region":"Kent County","state":"MI","project_type":"Headquarters relocation","lifecycle_stage":"construction","lifecycle_stage_update":"construction","announcement_date":"2026-08-11","investment_amount":4935646,"investment_qualifier":"at_least","projected_jobs":42,"description":"MEDC's August 11, 2026 announcement says Shoulder Innovations plans to move its existing Grand Rapids headquarters to a new Byron Township site, bringing office, distribution, and corporate functions together. The project is expected to create at least 42 jobs with starting wages of at least $24 per hour plus benefits across Accounting and Finance, IT, Quality, Supply Chain, and Administrative functions. These are project-level wage details, not salary information for a specific vacancy. The MEDC performance-based commitment may be amended or cancelled if milestones are not met.","career_url":"https://shoulderinnovations.com/careers/","evidence_published_date":"2026-08-11","source_name":"Michigan Economic Development Corporation","source_url":"https://www.michiganbusiness.org/press-releases/2026/08/182-new-jobs-three-business-expansions-coming-to-mid-and-west-michigan/","evidence_summary":"MEDC's August 11, 2026 announcement says the Byron Township headquarters project includes at least $4,935,646 in capital investment and at least 42 new jobs.","additional_evidence":{"source_name":"Shoulder Innovations SEC Exhibit 10.2","source_type":"SEC filing exhibit","source_url":"https://ir.shoulderinnovations.com/financial-information/sec-filings/content/0001699350-26-000052/exhibit102-secondamendment.htm","published_date":"2026-08-06","summary":"The lease amendment states that the landlord was already building a new approximately 15,200-square-foot facility for Shoulder Innovations in Byron Township, Michigan, for use as the company's office and warehouse headquarters."}},
    {"company":"Vertical Autonomy","project_name":"Jackson business development project","city":"Jackson","region":"Jackson County","state":"MI","project_type":"Other","lifecycle_stage":"announcement","announcement_date":"2026-06-24","investment_amount":27820000,"investment_qualifier":"up_to","projected_jobs":70,"description":"The MEDC project report lists up to $27.82 million in project investment and 70 projected jobs. Project type is not specified in the report.","source_name":"Michigan Business Development Program project report","source_url":"https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/","evidence_summary":"MEDC's project report lists Vertical Autonomy in Jackson, approved June 24, 2026, with up to $27.82 million in investment and 70 projected jobs."},
    {"company":"Slate Auto","project_name":"Troy business development project","city":"Troy","region":"Oakland County","state":"MI","project_type":"Other","lifecycle_stage":"announcement","announcement_date":"2026-05-19","investment_amount":10400000,"investment_qualifier":"up_to","projected_jobs":392,"description":"The MEDC project report lists up to $10.4 million in project investment and 392 projected jobs. Project type is not specified in the report.","source_name":"Michigan Business Development Program project report","source_url":"https://www.michiganbusiness.org/reports-data/michigan-business-development-program-projects/","evidence_summary":"MEDC's project report lists Slate Auto in Troy, approved May 19, 2026, with up to $10.4 million in investment and 392 projected jobs."},
    {"company":"Sweetwater","project_name":"Fort Wayne distribution center expansion","city":"Fort Wayne","region":"Allen County","state":"IN","project_type":"Facility expansion","lifecycle_stage":"construction","announcement_date":"2026-02-12","investment_amount":36700000,"investment_qualifier":"exact","projected_jobs":300,"description":"IEDC reported a 170,000-square-foot distribution-center expansion and a $36.7 million investment that also includes U.S. 30-related campus changes. The City of Fort Wayne separately reported 300 new jobs and 75 temporary construction jobs; only the 300 new jobs are recorded as projected jobs here.","evidence_published_date":"2026-11-05","source_name":"Indiana Economic Development Corporation","source_url":"https://iedc.in.gov/events/news/details/2026/11/05/indiana-is-open-for-business-october%27s-jobs-and-wages-wins","evidence_summary":"IEDC's November 5, 2026 update says Sweetwater reached a construction milestone on a 170,000-square-foot distribution-center expansion and describes a $36.7 million investment in the distribution center and campus improvements.","additional_evidence":{"source_name":"City of Fort Wayne","source_url":"https://www.cityoffortwayne.in.gov/m/newsflash?cat=1&searchTerms=&sortBy=0","published_date":"2026-02-12","summary":"The City of Fort Wayne reported that the Sweetwater campus expansion is projected to create 75 temporary construction jobs and enable 300 new jobs."}},
    {"company":"OPmobility","project_name":"Rossford automotive exterior components manufacturing facility","city":"Rossford","region":"Wood County","state":"OH","project_type":"New facility","lifecycle_stage":"announcement","announcement_date":"2026-06-01","evidence_published_date":"2026-06-01","investment_amount":None,"investment_qualifier":"exact","projected_jobs":541,"description":"Ohio's June 1, 2026 project announcement says OPmobility plans a build-to-suit manufacturing facility in Rossford to produce automotive exterior parts under a new major OEM contract. The source reports 541 full-time-equivalent positions and does not state a project-specific investment amount.","source_name":"Ohio Department of Development","source_url":"https://development.ohio.gov/home/news-and-events/all-news/2026-0601-governor-dewine-announces-eight-projects-set-to-create-1618-jobs-more-than-1-8-billion-in-investments","evidence_summary":"Ohio's June 1, 2026 announcement says OPmobility expects to create 541 full-time-equivalent positions at a new manufacturing facility in Rossford, Wood County."},
    {"company":"Whirlpool Corporation","project_name":"Perrysburg subassembly and plastic injection molding facility","city":"Perrysburg","region":"Wood County","state":"OH","project_type":"New facility","lifecycle_stage":"announcement","announcement_date":"2026-06-01","evidence_published_date":"2026-06-01","investment_amount":None,"investment_qualifier":"exact","projected_jobs":100,"description":"Ohio's June 1, 2026 announcement says Whirlpool plans a new subassembly and plastic injection molding facility in Perrysburg to support U.S. manufacturing. The source reports 100 full-time-equivalent positions and does not state a project-specific investment amount.","source_name":"Ohio Department of Development","source_url":"https://development.ohio.gov/home/news-and-events/all-news/2026-0601-governor-dewine-announces-eight-projects-set-to-create-1618-jobs-more-than-1-8-billion-in-investments","evidence_summary":"Ohio's June 1, 2026 announcement says Whirlpool expects to create 100 full-time-equivalent positions at a new Perrysburg facility."},
    {"company":"Polyethics Industries","project_name":"First U.S. manufacturing facility","city":"Antwerp","region":"Paulding County","state":"OH","project_type":"New facility","lifecycle_stage":"announcement","announcement_date":"2026-09-28","evidence_published_date":"2026-09-28","investment_amount":None,"investment_qualifier":"exact","projected_jobs":250,"description":"Ohio's September 28, 2026 announcement says Polyethics Industries plans its first U.S. manufacturing operation in Antwerp, with 250 full-time-equivalent positions. The source does not state a project-specific investment amount.","source_name":"Ohio Department of Development","source_url":"https://development.ohio.gov/home/news-and-events/all-news/2026-0928-Governor-DeWine-Announces-5-Projects-Set-to-Create-1173-Jobs-More-Than-431-Million-in-Investments","evidence_summary":"Ohio's September 28, 2026 announcement says Polyethics Industries plans its first U.S. manufacturing facility in Antwerp, Paulding County, with 250 full-time-equivalent positions."},
    {"company":"Arc Solutions / Novamatiq","project_name":"Hicksville operations expansion and consolidation","city":"Hicksville","region":"Defiance County","state":"OH","project_type":"Facility expansion","lifecycle_stage":"announcement","announcement_date":"2026-08-24","evidence_published_date":"2026-08-24","investment_amount":None,"investment_qualifier":"exact","projected_jobs":65,"description":"Ohio's August 24, 2026 announcement says the project expands Arc Solutions' Ohio operations and consolidates Novamatiq's operations previously located in Indiana. The source reports 65 full-time-equivalent positions and does not state a project-specific investment amount.","source_name":"Ohio Department of Development","source_url":"https://development.ohio.gov/home/news-and-events/all-news/2026-0824-governor-dewine-announces-13-projects-set-to-create-3553-jobs-more-than-1-1-billion-in-investments","evidence_summary":"Ohio's August 24, 2026 announcement says Arc Solutions and Novamatiq expect to create 65 full-time-equivalent positions in Hicksville, Defiance County, through expansion and consolidation."},
    {"company":"Hansae Mobility USA Manufacturing","parent_company":"Hansae Mobility Co., Ltd.","operating_name":"Hansae Mobility USA Manufacturing, LLC","project_name":"Chesterfield Township manufacturing facility expansion","city":"Chesterfield Township","region":"Macomb County","state":"MI","project_type":"Facility expansion","lifecycle_stage":"announcement","announcement_date":"2026-09-15","investment_amount":93214535,"investment_qualifier":"exact","projected_jobs":102,"description":"The MEDC announcement describes a 400,000-square-foot manufacturing facility bringing expanded assembly and machining together. The project is expected to retain 171 existing Michigan jobs and create approximately 102 new positions. The $93,214,535 capital investment is anticipated and tied to a performance-based agreement, so commitments remain subject to amendment or cancellation.","career_url":"https://recruitingbypaycor.com/career/CareerHome.action?clientId=8a7883c694d8dc7001951acee3b0215e","evidence_published_date":"2026-09-15","source_name":"Michigan Economic Development Corporation","source_url":"https://www.michiganbusiness.org/press-releases/2026/09/new-jobs-coming-to-chesterfield-township-hansae-mobility/","evidence_summary":"The September 15, 2026 MEDC announcement says Hansae Mobility USA Manufacturing plans a larger 400,000-square-foot Chesterfield Township facility, $93,214,535 in anticipated capital investment, approximately 102 new jobs, and retention of 171 existing Michigan jobs."},
    {"company":"Methode Electronics","operating_name":"Methode Electronics, Inc.","project_name":"Southfield headquarters relocation and expansion","city":"Southfield","region":"Oakland County","state":"MI","project_type":"Headquarters relocation","lifecycle_stage":"announcement","announcement_date":"2026-10-06","investment_amount":3700000,"investment_qualifier":"exact","projected_jobs":90,"description":"Methode relocated its headquarters and principal office presence from Chicago to Southfield. The company projects 90 additional Michigan jobs by 2030. The state announcement reports starting wages of $29.41 per hour plus benefits for the newly created jobs; this is project-level wage context, not a salary claim for any particular vacancy.","career_url":"https://methode.wd5.myworkdayjobs.com/en-US/methode","evidence_published_date":"2026-10-06","source_name":"Michigan Economic Development Corporation","source_url":"https://www.michiganbusiness.org/press-releases/2026/10/expansion-project-in-oakland-county-creates-90-new-jobs/","evidence_summary":"The October 6, 2026 announcement says Methode relocated its headquarters from Chicago to Southfield, with $3.7 million in capital investment and 90 additional jobs projected by 2030."},
    {"company":"LG Energy Solution Michigan","parent_company":"LG Energy Solution, Ltd.","operating_name":"LG Energy Solution Michigan-Lansing","project_name":"Lansing battery cell manufacturing facility production ramp-up","city":"Lansing","region":"Ingham County","state":"MI","project_type":"New facility","lifecycle_stage":"ramp_up","announcement_date":"2026-08-18","investment_amount":None,"investment_qualifier":"exact","projected_jobs":None,"description":"Production began August 18, 2026 at the new 226-acre Lansing facility, which manufactures battery cells for energy storage systems and electric vehicles. LG Energy Solution reported approximately 900 employees at the Lansing facility as of August 2026 and a target of 1,700 employees at full-scale production. The 1,700 figure is total target facility employment, not 1,700 incremental new jobs, so projected_jobs is intentionally left blank.","career_url":"https://lgenergymi.com/apply-now/","evidence_published_date":"2026-08-19","source_name":"LG Energy Solution","source_url":"https://www.lgensol.com/en/company/newsroom-detail?seq=8779","evidence_summary":"LG Energy Solution's August 19, 2026 newsroom release confirms production began August 18 at its 226-acre Lansing plant and says the facility is expected to employ 1,700 people at full-scale production."},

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
        # Direct HR/recruiting evidence is the strongest actionable signal.
        # The combined maximum can exceed 100, making the final score cap meaningful.
        score += 25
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



class _ExpansionPageParser(HTMLParser):
    """Extract bounded text blocks that look like project or hiring signals."""

    BLOCK_TAGS = {"article", "h2", "h3", "h4", "p", "li", "tr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.completed = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK_TAGS:
            self.blocks.append({"tag": tag, "parts": [], "links": []})
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                for block in self.blocks:
                    block["links"].append(href)

    def handle_data(self, data):
        value = " ".join(str(data or "").split())
        if value:
            for block in self.blocks:
                block["parts"].append(value)

    def handle_endtag(self, tag):
        for index in range(len(self.blocks) - 1, -1, -1):
            if self.blocks[index]["tag"] == tag:
                block = self.blocks.pop(index)
                text = " ".join(block["parts"])
                text = re.sub(r"\s+", " ", text).strip()
                parent_is_container = any(
                    item["tag"] in {"article", "tr"} for item in self.blocks
                )
                if (
                    35 <= len(text) <= 6000
                    and (tag in {"article", "tr"} or not parent_is_container)
                ):
                    self.completed.append({
                        "tag": tag,
                        "parts": [text],
                        "links": block["links"],
                    })
                break

    def candidates(self, source_url):
        signals = re.compile(
            r"\b(expan(?:d|sion|ding)|new facility|new plant|manufactur\w*|"
            r"production|distribution center|headquarters|investment|"
            r"new jobs|jobs created|hiring|workforce|groundbreaking|"
            r"breaks ground|construction|project approval|relocat|"
            r"operations|capital investment|relocat\w*)\b",
            re.IGNORECASE,
        )
        host = (urlparse(source_url).hostname or "").lower()
        found = {}
        for block in self.completed:
            text = block["parts"][0]
            if not signals.search(text):
                continue
            title = text[:180].rsplit(" ", 1)[0] if len(text) > 180 else text
            candidate_url = source_url
            for href in block["links"]:
                resolved = urljoin(source_url, href)
                parsed = urlparse(resolved)
                if parsed.scheme == "https" and (parsed.hostname or "").lower() == host:
                    candidate_url = resolved
                    break
            fingerprint = hashlib.sha256(
                (title.casefold() + "|" + candidate_url.casefold()).encode("utf-8")
            ).hexdigest()
            found[fingerprint] = {
                "title": title,
                "candidate_url": candidate_url,
                "summary": text[:1200],
                "fingerprint": fingerprint,
            }
        return list(found.values())


class _SameHostRedirectHandler(HTTPRedirectHandler):
    """Allow only HTTPS redirects that remain on the source's original host."""

    def redirect_request(self, request, fp, code, message, headers, new_url):
        original = urlparse(request.full_url)
        target = urlparse(new_url)
        if (
            target.scheme != "https"
            or (target.hostname or "").lower() != (original.hostname or "").lower()
        ):
            raise ValueError("Source redirect left its original HTTPS host")
        return super().redirect_request(
            request, fp, code, message, headers, new_url
        )


def scan_expansion_sources(connection, opener=None):
    """Fetch enabled, curated HTTPS sources and queue candidate signals for review."""
    allowed_hosts = {
        (urlparse(item["url"]).hostname or "").lower()
        for item in STARTER_SOURCES
    }
    sources = connection.execute(
        "SELECT * FROM expansion_sources WHERE enabled=1 ORDER BY id"
    ).fetchall()
    result = {
        "checked": 0, "failed": 0, "candidates_added": 0,
        "candidates_changed": 0, "candidates_seen": 0, "not_modified": 0,
    }
    for source in sources:
        source_id = source["id"]
        source_url = source["url"]
        host = (urlparse(source_url).hostname or "").lower()
        checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        result["checked"] += 1
        if not valid_https_url(source_url) or host not in allowed_hosts:
            connection.execute(
                """UPDATE expansion_sources
                   SET last_checked=?, last_status='blocked',
                       last_error='Source URL is not in the curated HTTPS allowlist'
                   WHERE id=?""",
                (checked_at, source_id),
            )
            result["failed"] += 1
            continue
        try:
            request = Request(
                source_url,
                headers={
                    "User-Agent": "MidwestHRJobHunter-ExpansionMonitor/1.0",
                    "Accept": "text/html,application/xhtml+xml",
                    **({"If-None-Match": source["last_etag"]}
                       if source["last_etag"] else {}),
                    **({"If-Modified-Since": source["last_modified"]}
                       if source["last_modified"] else {}),
                },
            )
            if opener is None:
                response = build_opener(_SameHostRedirectHandler()).open(
                    request, timeout=10
                )
            else:
                response = opener(request, timeout=10)
            with response:
                final_url = response.geturl()
                final_host = (urlparse(final_url).hostname or "").lower()
                if urlparse(final_url).scheme != "https" or final_host != host:
                    raise ValueError("Source redirected outside its HTTPS host")
                payload = response.read(2 * 1024 * 1024 + 1)
                if len(payload) > 2 * 1024 * 1024:
                    raise ValueError("Source exceeded the 2 MB response limit")
                content_type = response.headers.get("Content-Type", "")
                if content_type and "html" not in content_type.lower():
                    raise ValueError("Source did not return HTML content")
                encoding = "utf-8"
                match = re.search(r"charset=([A-Za-z0-9._-]+)", content_type, re.I)
                if match:
                    encoding = match.group(1)
                html = payload.decode(encoding, errors="replace")
                digest = hashlib.sha256(payload).hexdigest()
                parser = _ExpansionPageParser()
                parser.feed(html)
                candidates = parser.candidates(source_url)
                for candidate in candidates:
                    cursor = connection.execute(
                        """INSERT OR IGNORE INTO expansion_candidates
                           (source_id, title, candidate_url, summary, fingerprint,
                            first_seen, last_seen, review_status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, 'new')""",
                        (
                            source_id, candidate["title"], candidate["candidate_url"],
                            candidate["summary"], candidate["fingerprint"],
                            checked_at, checked_at,
                        ),
                    )
                    if cursor.rowcount:
                        result["candidates_added"] += 1
                    else:
                        existing_candidate = connection.execute(
                            """SELECT summary FROM expansion_candidates
                               WHERE source_id=? AND fingerprint=?""",
                            (source_id, candidate["fingerprint"]),
                        ).fetchone()
                        changed = (
                            existing_candidate is not None
                            and existing_candidate["summary"] != candidate["summary"]
                        )
                        connection.execute(
                            """UPDATE expansion_candidates
                               SET title=?, summary=?, last_seen=?,
                                   review_status=CASE WHEN ? THEN 'new' ELSE review_status END,
                                   reviewed_at=CASE WHEN ? THEN NULL ELSE reviewed_at END
                               WHERE source_id=? AND fingerprint=?""",
                            (
                                candidate["title"], candidate["summary"], checked_at,
                                int(changed), int(changed), source_id,
                                candidate["fingerprint"],
                            ),
                        )
                        if changed:
                            result["candidates_changed"] += 1
                    result["candidates_seen"] += 1
                etag = response.headers.get("ETag")
                modified = response.headers.get("Last-Modified")
                connection.execute(
                    """UPDATE expansion_sources
                       SET last_checked=?, last_status='ok', last_error=NULL,
                           last_content_hash=?, last_etag=?, last_modified=?
                       WHERE id=?""",
                    (checked_at, digest, etag, modified, source_id),
                )
        except HTTPError as exc:
            if exc.code == 304:
                connection.execute(
                    """UPDATE expansion_sources
                       SET last_checked=?, last_status='not_modified', last_error=NULL
                       WHERE id=?""",
                    (checked_at, source_id),
                )
                result["not_modified"] += 1
                continue
            connection.execute(
                """UPDATE expansion_sources
                   SET last_checked=?, last_status='error', last_error=?
                   WHERE id=?""",
                (checked_at, "HTTP " + str(exc.code) + ": " + str(exc.reason)[:450], source_id),
            )
            result["failed"] += 1
        except Exception as exc:
            connection.execute(
                """UPDATE expansion_sources
                   SET last_checked=?, last_status='error', last_error=?
                   WHERE id=?""",
                (checked_at, str(exc)[:500], source_id),
            )
            result["failed"] += 1
    return result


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
            investment_qualifier TEXT NOT NULL DEFAULT 'exact'
                CHECK (investment_qualifier IN ('exact', 'at_least', 'up_to', 'approximately')),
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
    existing_project_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(expansion_projects)")
    }
    # Upgrade the original location/date-oriented schema additively. Keep all
    # legacy columns and values; the newer dashboard uses normalized fields.
    for column, declaration in (
        ("city", "TEXT"),
        ("region", "TEXT"),
        ("state", "TEXT"),
        ("expected_construction_date", "TEXT"),
        ("expected_opening_date", "TEXT"),
        ("expected_hiring_start_date", "TEXT"),
        ("description", "TEXT"),
        (
            "investment_qualifier",
            "TEXT NOT NULL DEFAULT 'exact' CHECK "
            "(investment_qualifier IN ('exact', 'at_least', 'up_to', 'approximately'))",
        ),
        ("hiring_priority_score", "INTEGER NOT NULL DEFAULT 0"),
        ("hiring_priority_label", "TEXT NOT NULL DEFAULT 'Watch'"),
        ("hiring_priority_reasons", "TEXT NOT NULL DEFAULT '[]'"),
    ):
        if column not in existing_project_columns:
            connection.execute(
                f"ALTER TABLE expansion_projects ADD COLUMN {column} {declaration}"
            )
            existing_project_columns.add(column)

    # Preserve legacy fields when upgrading an older schema. Fresh databases
    # already use normalized columns and do not contain the legacy fields.
    if "location" in existing_project_columns:
        legacy_locations = connection.execute(
            """SELECT id, location FROM expansion_projects
               WHERE location IS NOT NULL AND TRIM(location) != ''
                 AND (city IS NULL OR TRIM(city) = '')"""
        ).fetchall()
        for legacy in legacy_locations:
            parts = [part.strip() for part in legacy["location"].rsplit(",", 1)]
            city = parts[0]
            state = parts[1].upper() if len(parts) == 2 and re.fullmatch(
                r"[A-Za-z]{2}", parts[1]
            ) else None
            connection.execute(
                """UPDATE expansion_projects SET city=?,
                       state=CASE WHEN state IS NULL OR TRIM(state)='' THEN ? ELSE state END
                   WHERE id=?""",
                (city, state, legacy["id"]),
            )

    # Only reference old date columns when they exist in this database.
    for target, source in (
        ("expected_construction_date", "construction_start_date"),
        ("expected_opening_date", "opening_date"),
        ("expected_hiring_start_date", "hiring_start_date"),
    ):
        if source in existing_project_columns:
            connection.execute(
                f"UPDATE expansion_projects SET {target}=COALESCE({target}, {source}) "
                f"WHERE {source} IS NOT NULL"
            )
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_expansion_projects_stage
        ON expansion_projects(lifecycle_stage, hiring_priority_score DESC)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_expansion_projects_company
        ON expansion_projects(company COLLATE NOCASE, city, state)
    """)
    connection.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_expansion_projects_identity
        ON expansion_projects(company COLLATE NOCASE, project_name COLLATE NOCASE, city, state)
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
        CREATE UNIQUE INDEX IF NOT EXISTS idx_expansion_evidence_source
        ON expansion_evidence(project_id, source_url)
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
    existing_source_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(expansion_sources)")
    }
    for column, declaration in (
        ("last_status", "TEXT"),
        ("last_error", "TEXT"),
        ("last_content_hash", "TEXT"),
        ("last_etag", "TEXT"),
        ("last_modified", "TEXT"),
    ):
        if column not in existing_source_columns:
            connection.execute(
                f"ALTER TABLE expansion_sources ADD COLUMN {column} {declaration}"
            )
    connection.execute("""
        CREATE TABLE IF NOT EXISTS expansion_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            candidate_url TEXT NOT NULL,
            summary TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            review_status TEXT NOT NULL DEFAULT 'new'
                CHECK (review_status IN ('new', 'reviewed', 'dismissed')),
            reviewed_at TEXT,
            UNIQUE(source_id, fingerprint),
            FOREIGN KEY(source_id) REFERENCES expansion_sources(id)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_expansion_candidates_review
        ON expansion_candidates(review_status, last_seen DESC)
    """)
    connection.executemany(
        """INSERT OR IGNORE INTO expansion_sources
           (name, region, source_type, url, description)
           VALUES (:name, :region, :source_type, :url, :description)""",
        STARTER_SOURCES,
    )

    for item in STARTER_PROJECTS:
        priority = calculate_hiring_potential({
            "projected_jobs": item["projected_jobs"],
            "lifecycle_stage": item["lifecycle_stage"],
            "project_type": item["project_type"],
        })
        connection.execute(
            """INSERT OR IGNORE INTO expansion_projects
               (company, parent_company, operating_name, project_name,
                city, region, state, project_type, lifecycle_stage,
                announcement_date, expected_construction_date,
                expected_opening_date, expected_hiring_start_date,
                investment_amount, investment_qualifier, projected_jobs,
                description, career_url, hiring_priority_score,
                hiring_priority_label, hiring_priority_reasons)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                item["company"], item.get("parent_company"),
                item.get("operating_name"), item["project_name"],
                item["city"], item["region"], item["state"],
                item["project_type"], item["lifecycle_stage"],
                item["announcement_date"],
                item.get("expected_construction_date"),
                item.get("expected_opening_date"),
                item.get("expected_hiring_start_date"),
                item["investment_amount"], item["investment_qualifier"],
                item["projected_jobs"], item["description"],
                item.get("career_url"), priority["score"], priority["label"],
                json.dumps(priority["reasons"]),
            ),
        )
        project_row = connection.execute(
            """SELECT id FROM expansion_projects
               WHERE company=? AND project_name=? AND city=? AND state=?""",
            (item["company"], item["project_name"], item["city"], item["state"]),
        ).fetchone()
        project_id = project_row["id"]
        connection.execute(
            """INSERT OR IGNORE INTO expansion_evidence
               (project_id, source_name, source_url, source_type,
                published_date, evidence_summary, confidence)
               VALUES (?, ?, ?, ?, ?, ?, 'high')""",
            (
                project_id, item["source_name"], item["source_url"],
                "Official economic development or local government source",
                item.get("evidence_published_date", item["announcement_date"]),
                item["evidence_summary"],
            ),
        )
        extra = item.get("additional_evidence")
        if extra:
            connection.execute(
                """INSERT OR IGNORE INTO expansion_evidence
                   (project_id, source_name, source_url, source_type,
                    published_date, evidence_summary, confidence)
                   VALUES (?, ?, ?, ?, ?, ?, 'high')""",
                (
                    project_id, extra["source_name"], extra["source_url"],
                    extra.get("source_type", "Local government"),
                    extra.get("published_date"), extra["summary"],
                ),
            )
        stage_update = item.get("lifecycle_stage_update")
        if stage_update in PROJECT_STAGES:
            connection.execute(
                """UPDATE expansion_projects
                   SET lifecycle_stage=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND lifecycle_stage='announcement'""",
                (stage_update, project_id),
            )
        evidence = connection.execute(
            "SELECT confidence, evidence_summary FROM expansion_evidence WHERE project_id=?",
            (project_id,),
        ).fetchall()
        project_row = connection.execute(
            "SELECT * FROM expansion_projects WHERE id=?", (project_id,)
        ).fetchone()
        final_priority = calculate_hiring_potential(
            dict(project_row), [dict(row) for row in evidence]
        )
        connection.execute(
            """UPDATE expansion_projects
               SET hiring_priority_score=?, hiring_priority_label=?,
                   hiring_priority_reasons=?
               WHERE id=?""",
            (
                final_priority["score"], final_priority["label"],
                json.dumps(final_priority["reasons"]), project_id,
            ),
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


@expansion_bp.route("/expansion-intelligence/scan", methods=["POST"])
def scan_expansion_sources_route():
    with _database() as connection:
        result = scan_expansion_sources(connection)
    flash(
        f"Source scan finished: {result['checked']} checked, "
        f"{result['candidates_added']} new candidates, "
        f"{result['candidates_changed']} changed candidates, "
        f"{result['not_modified']} unchanged sources, "
        f"{result['failed']} source errors.",
        "success" if result["failed"] == 0 else "warning",
    )
    return redirect(url_for("expansion_intelligence.expansion_dashboard"))


@expansion_bp.route("/expansion-intelligence/candidate/<int:candidate_id>/review", methods=["POST"])
def review_expansion_candidate(candidate_id):
    status = request.form.get("review_status", "").strip()
    if status not in {"reviewed", "dismissed"}:
        flash("Choose reviewed or dismissed.", "error")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))
    with _database() as connection:
        cursor = connection.execute(
            """UPDATE expansion_candidates
               SET review_status=?, reviewed_at=CURRENT_TIMESTAMP
               WHERE id=?""",
            (status, candidate_id),
        )
        if cursor.rowcount == 0:
            return "Expansion candidate not found.", 404
    flash("Candidate review status saved.", "success")
    return redirect(url_for("expansion_intelligence.expansion_dashboard"))


@expansion_bp.route("/expansion-intelligence", methods=["GET", "POST"])
def expansion_dashboard():
    if request.method == "POST":
        form = request.form
        candidate_id_raw = form.get("candidate_id", "").strip()
        company = form.get("company", "").strip()[:160]
        project_name = form.get("project_name", "").strip()[:180]
        project_type = form.get("project_type", "").strip()
        stage = form.get("lifecycle_stage", "announcement").strip()
        state = form.get("state", "").strip().upper()
        numeric_jobs = form.get("projected_jobs", "").strip()
        investment = form.get("investment_amount", "").strip()
        investment_qualifier = form.get("investment_qualifier", "exact").strip()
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
        if investment_qualifier not in {"exact", "at_least", "up_to", "approximately"}:
            errors.append("Choose a valid investment qualifier.")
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
            if investment_amount is not None and (
                not math.isfinite(investment_amount) or investment_amount < 0
            ):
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
        city = form.get("city", "").strip()[:100] or None
        region = form.get("region", "").strip()[:100] or None
        with _database() as connection:
            candidate = None
            if candidate_id_raw:
                try:
                    candidate_id = int(candidate_id_raw)
                except ValueError:
                    flash("Invalid source candidate. Reopen it from the review queue.", "error")
                    return redirect(url_for("expansion_intelligence.expansion_dashboard"))
                candidate = connection.execute(
                    """SELECT c.*, s.name AS source_name, s.source_type
                       FROM expansion_candidates c
                       JOIN expansion_sources s ON s.id=c.source_id
                       WHERE c.id=? AND c.review_status='new'""",
                    (candidate_id,),
                ).fetchone()
                if not candidate:
                    flash("This candidate is no longer awaiting review. Refresh the queue.", "error")
                    return redirect(url_for("expansion_intelligence.expansion_dashboard"))
            duplicate = connection.execute(
                """SELECT id FROM expansion_projects
                   WHERE company=? COLLATE NOCASE
                     AND project_name=? COLLATE NOCASE
                     AND COALESCE(city, '')=COALESCE(?, '')
                     AND COALESCE(state, '')=COALESCE(?, '')""",
                (company, project_name, city, state or None),
            ).fetchone()
            if duplicate:
                flash("This company, project, and location are already tracked. Add evidence to the existing record instead.", "error")
                return redirect(url_for("expansion_intelligence.expansion_dashboard"))
            cursor = connection.execute(
                """INSERT INTO expansion_projects
                   (company, parent_company, operating_name, project_name,
                    city, region, state, project_type, lifecycle_stage,
                    announcement_date, expected_construction_date,
                    expected_opening_date, expected_hiring_start_date,
                    investment_amount, investment_qualifier, projected_jobs,
                    description, career_url, hiring_priority_score,
                    hiring_priority_label, hiring_priority_reasons)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    company, form.get("parent_company", "").strip()[:160] or None,
                    form.get("operating_name", "").strip()[:160] or None,
                    project_name, city, region, state or None,
                    project_type, stage,
                    *(form.get(field, "").strip() or None for field in date_fields),
                    investment_amount, investment_qualifier, projected_jobs,
                    form.get("description", "").strip()[:3000] or None,
                    career_url or None, priority["score"], priority["label"],
                    json.dumps(priority["reasons"]),
                ),
            )
            project_id = cursor.lastrowid
            source_name = (candidate["source_name"] if candidate else form.get("source_name", "").strip())[:180]
            source_url = (candidate["candidate_url"] if candidate else form.get("source_url", "").strip())[:500]
            summary = (candidate["summary"] if candidate else form.get("evidence_summary", "").strip())[:3000]
            source_type = candidate["source_type"] if candidate else form.get("source_type", "").strip()[:100]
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
                     source_type or None,
                     form.get("evidence_published_date", "").strip() or None,
                     summary, confidence),
                )
                _recalculate(connection, project_id)
                if candidate:
                    connection.execute(
                        """UPDATE expansion_candidates
                           SET review_status='reviewed', reviewed_at=CURRENT_TIMESTAMP
                           WHERE id=? AND review_status='new'""",
                        (candidate["id"],),
                    )
        flash("Expansion project and its source evidence saved. Candidate marked reviewed.", "success") if candidate_id_raw else flash("Expansion project saved separately from job listings.", "success")
        return redirect(url_for("expansion_intelligence.expansion_dashboard"))

    search_query = request.args.get("q", "").strip()[:100]
    state_filter = request.args.get("state", "").strip().upper()
    stage_filter = request.args.get("stage", "").strip()
    priority_filter = request.args.get("priority", "").strip()
    where = []
    parameters = []
    if search_query:
        where.append(
            "(p.company LIKE ? OR p.project_name LIKE ? OR p.city LIKE ? "
            "OR p.region LIKE ? OR p.description LIKE ?)"
        )
        pattern = "%" + search_query + "%"
        parameters.extend([pattern] * 5)
    if state_filter in {"MI", "IN", "OH", "IL"}:
        where.append("p.state=?")
        parameters.append(state_filter)
    else:
        state_filter = ""
    if stage_filter in PROJECT_STAGES:
        where.append("p.lifecycle_stage=?")
        parameters.append(stage_filter)
    else:
        stage_filter = ""
    if priority_filter == "high":
        where.append("p.hiring_priority_score>=65")
    elif priority_filter == "moderate":
        where.append("p.hiring_priority_score BETWEEN 40 AND 64")
    elif priority_filter == "watch":
        where.append("p.hiring_priority_score<40")
    else:
        priority_filter = ""
    where_sql = " WHERE " + " AND ".join(where) if where else ""
    with _database() as connection:
        projects = connection.execute(
            """SELECT p.*,
                      COUNT(e.id) AS evidence_count,
                      MAX(e.published_date) AS latest_evidence_date
               FROM expansion_projects p
               LEFT JOIN expansion_evidence e ON e.project_id=p.id"""
            + where_sql +
            """ GROUP BY p.id
                ORDER BY p.hiring_priority_score DESC, p.updated_at DESC, p.id DESC""",
            parameters,
        ).fetchall()
        projects = [dict(row) for row in projects]
        for project in projects:
            try:
                project["priority_reasons"] = json.loads(
                    project.get("hiring_priority_reasons") or "[]"
                )
            except (TypeError, ValueError):
                project["priority_reasons"] = []
        sources = connection.execute(
            "SELECT * FROM expansion_sources WHERE enabled=1 ORDER BY region, name"
        ).fetchall()
        candidate_draft = None
        candidate_draft_id = request.args.get("candidate_id", "").strip()
        if candidate_draft_id.isdigit():
            candidate_draft = connection.execute(
                """SELECT c.*, s.name AS source_name, s.source_type
                   FROM expansion_candidates c
                   JOIN expansion_sources s ON s.id=c.source_id
                   WHERE c.id=? AND c.review_status='new'""",
                (int(candidate_draft_id),),
            ).fetchone()
        candidates = connection.execute(
            """SELECT c.*, s.name AS source_name, s.region AS source_region
               FROM expansion_candidates c
               JOIN expansion_sources s ON s.id=c.source_id
               WHERE c.review_status='new'
               ORDER BY c.last_seen DESC, c.id DESC LIMIT 100"""
        ).fetchall()
        scan_counts = {
            "new": connection.execute(
                "SELECT COUNT(*) FROM expansion_candidates WHERE review_status='new'"
            ).fetchone()[0],
            "reviewed": connection.execute(
                "SELECT COUNT(*) FROM expansion_candidates WHERE review_status='reviewed'"
            ).fetchone()[0],
            "dismissed": connection.execute(
                "SELECT COUNT(*) FROM expansion_candidates WHERE review_status='dismissed'"
            ).fetchone()[0],
            "sources_checked": connection.execute(
                "SELECT COUNT(*) FROM expansion_sources WHERE last_checked IS NOT NULL"
            ).fetchone()[0],
            "sources_failed": connection.execute(
                "SELECT COUNT(*) FROM expansion_sources WHERE last_status='error'"
            ).fetchone()[0],
        }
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
        evidence_rows=evidence_rows, counts=counts, candidates=candidates,
        candidate_draft=candidate_draft,
        scan_counts=scan_counts,
        filters={
            "q": search_query, "state": state_filter,
            "stage": stage_filter, "priority": priority_filter,
        },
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
        duplicate = connection.execute(
            "SELECT id FROM expansion_evidence WHERE project_id=? AND source_url=?",
            (project_id, source_url),
        ).fetchone()
        if duplicate:
            flash("This source is already attached to the project.", "error")
            return redirect(url_for("expansion_intelligence.expansion_dashboard"))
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
