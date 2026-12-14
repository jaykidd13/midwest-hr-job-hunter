"""Real-browser smoke and responsive-layout checks for the Flask application."""

import json
import re
import os
import sqlite3
import subprocess
import sys
import time
import socket
import tempfile
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:5055"
PAGES = (
    "/",
    "/regional-employers",
    "/hr-resources",
    "/expansion-intelligence",
    "/resumes",
)


def wait_for_server(process, timeout=30):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "Flask server exited before becoming ready. "
                f"Exit code: {process.returncode}"
            )
        try:
            with socket.create_connection(("127.0.0.1", 5055), timeout=2):
                return
        except OSError as error:
            last_error = error
        time.sleep(0.25)
    raise RuntimeError(f"Flask server did not become ready: {last_error}")


def main():
    environment = os.environ.copy()
    environment["FLASK_SECRET_KEY"] = "browser-test-only-secret-key"
    temporary_database = tempfile.TemporaryDirectory(
        prefix="hrjh-browser-smoke-"
    )
    database_path = Path(temporary_database.name) / "jobs.db"
    environment["HR_JOB_HUNTER_DB_PATH"] = str(database_path)
    server = None
    failures = []
    try:
        server = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        wait_for_server(server)
        with closing(sqlite3.connect(database_path)) as connection, connection:
            cursor = connection.execute(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    posted_date, posted_at, discovered_at, url)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "Browser Timeline Test Role", "Browser Test Employer",
                    "Lansing, MI", 85, "strong_match", "pass",
                    date.today().isoformat(),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "https://careers.example.com/jobs/browser-timeline-test"
                )
            )
            timeline_job_id = cursor.lastrowid
            connection.execute(
                """INSERT INTO jobs
                   (title, company, location, score, decision, salary_status,
                    posted_date, url)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "Browser Unsafe URL Test Role", "Browser Unsafe Test Employer",
                    "Michigan", 80, "strong_match", "pass",
                    date.today().isoformat(), "javascript:alert(1)"
                )
            )
            cursor = connection.execute(
                """INSERT INTO application_events
                   (job_id, event_type, title, notes, event_date,
                    event_time, event_location, event_format)
                   VALUES (?, 'interview', ?, ?, ?, ?, ?, ?)""",
                (
                    timeline_job_id, "Browser smoke interview agenda",
                    "Upcoming interview agenda browser fixture.",
                    (date.today() + timedelta(days=2)).isoformat(),
                    "13:45", "Conference room A", "In person"
                )
            )
            agenda_event_id = cursor.lastrowid
            connection.execute(
                """INSERT INTO interview_preparations
                   (job_id, event_id, company_research, completed_tasks)
                   VALUES (?, ?, ?, ?)""",
                (
                    timeline_job_id, agenda_event_id,
                    "Browser fixture employer research.",
                    json.dumps(["company_research", "questions"])
                )
            )
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                for viewport in (
                    {"name": "desktop", "width": 1365, "height": 900},
                    {"name": "mobile", "width": 390, "height": 844},
                    {"name": "mobile-narrow", "width": 360, "height": 800},
                ):
                    page = browser.new_page(
                        viewport={
                            "width": viewport["width"],
                            "height": viewport["height"],
                        }
                    )
                    page_errors = []
                    page.on("pageerror", lambda error: page_errors.append(str(error)))

                    for path in PAGES:
                        response = page.goto(
                            BASE_URL + path,
                            wait_until="networkidle",
                            timeout=30000,
                        )
                        if response is None or response.status != 200:
                            status = response.status if response else "no response"
                            failures.append(
                                f"{viewport['name']} {path}: HTTP {status}"
                            )
                            continue

                        nav = page.locator("nav.app-nav")
                        if nav.count() != 1:
                            failures.append(
                                f"{viewport['name']} {path}: expected one shared application navigation"
                            )
                        else:
                            expected_links = {
                                "Dashboard": "/",
                                "Employer research": "/regional-employers",
                                "HR resources": "/hr-resources",
                                "Expansion intelligence": "/expansion-intelligence",
                                "Resume library": "/resumes",
                            }
                            for label, href in expected_links.items():
                                link = nav.get_by_role("link", name=label, exact=True)
                                if link.count() != 1 or link.get_attribute("href") != href:
                                    failures.append(
                                        f"{viewport['name']} {path}: shared navigation link mismatch for {label}"
                                    )
                            expected_active = (
                                "Employer research" if path == "/regional-employers"
                                else "HR resources" if path == "/hr-resources"
                                else "Expansion intelligence" if path == "/expansion-intelligence"
                                else "Resume library" if path == "/resumes"
                                else "Dashboard"
                            )
                            active = nav.locator('a[aria-current="page"]')
                            if active.count() != 1 or active.inner_text().strip() != expected_active:
                                failures.append(
                                    f"{viewport['name']} {path}: incorrect active navigation state"
                                )
                            if viewport["name"].startswith("mobile"):
                                nav_box = nav.bounding_box()
                                if nav_box and nav_box["width"] > viewport["width"]:
                                    failures.append(
                                        f"{viewport['name']} {path}: navigation exceeds viewport width"
                                    )

                        if not page.locator("body").inner_text().strip():
                            failures.append(
                                f"{viewport['name']} {path}: empty page body"
                            )

                        if path == "/":
                            # The original employer posting must be a visible,
                            # safe, direct action on a job card, not buried in
                            # the expandable secondary-details section.
                            page.goto(
                                BASE_URL + "/?queue=all",
                                wait_until="networkidle",
                                timeout=30000,
                            )
                            card = page.locator(
                                f'article[data-job-id="{timeline_job_id}"]'
                            )
                            posting_link = card.get_by_role(
                                "link", name="Open original posting"
                            )
                            if card.get_by_text(
                                re.compile("First found")
                            ).count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: first-discovery age is missing from job card"
                                )
                            if posting_link.count() != 1 or not posting_link.is_visible():
                                failures.append(
                                    f"{viewport['name']} dashboard: missing visible original-posting action"
                                )
                            elif (
                                posting_link.get_attribute("href")
                                != "https://careers.example.com/jobs/browser-timeline-test"
                                or posting_link.get_attribute("target") != "_blank"
                                or "noopener" not in (posting_link.get_attribute("rel") or "")
                            ):
                                failures.append(
                                    f"{viewport['name']} dashboard: original-posting action has incorrect destination or window safety attributes"
                                )
                            unsafe_card = page.locator(
                                'article').filter(has_text="Browser Unsafe URL Test Role"
                            )
                            if unsafe_card.count() != 1 or unsafe_card.locator(
                                ".job-open-posting"
                            ).count() != 0:
                                failures.append(
                                    f"{viewport['name']} dashboard: unsafe javascript URL was rendered as a posting action"
                                )
                            fast_track_card = page.locator(
                                f'article[data-job-id="{timeline_job_id}"]'
                            )
                            fast_track_badge = fast_track_card.get_by_text(
                                "FAST TRACK · posted within 24h"
                            )
                            if fast_track_badge.count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: fresh strong-match job did not receive Fast Track badge"
                                )
                            fast_track_link = page.get_by_role(
                                "link", name=re.compile("Fast Track")
                            )
                            if fast_track_link.count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: Fast Track filter is missing"
                                )
                            else:
                                fast_track_link.click()
                                page.wait_for_load_state("networkidle")
                                if page.locator(
                                    f'article[data-job-id="{timeline_job_id}"]'
                                ).count() != 1:
                                    failures.append(
                                        f"{viewport['name']} dashboard: Fast Track filter did not retain the qualifying fresh job"
                                    )
                            if viewport["name"].startswith("mobile") and posting_link.count() == 1:
                                card_box = card.bounding_box()
                                link_box = posting_link.bounding_box()
                                if (
                                    card_box is None or link_box is None
                                    or link_box["width"] < card_box["width"] - 40
                                ):
                                    failures.append(
                                        f"{viewport['name']} dashboard: primary posting action is not full-width on its own row"
                                    )
                            page.goto(
                                BASE_URL + "/",
                                wait_until="networkidle",
                                timeout=30000,
                            )
                            shell = page.locator("main.dashboard-shell")
                            header = page.locator("header.dashboard-header")
                            tabs = page.locator(".dashboard-quick-nav [data-tab-link]")
                            if shell.count() != 1 or not shell.is_visible():
                                failures.append(
                                    f"{viewport['name']} dashboard: missing visible main shell"
                                )
                            if header.count() != 1 or not header.is_visible():
                                failures.append(
                                    f"{viewport['name']} dashboard: missing visible dashboard header"
                                )
                            if page.locator("h1").inner_text().strip() != "Job search dashboard":
                                failures.append(
                                    f"{viewport['name']} dashboard: unexpected primary heading"
                                )
                            if tabs.count() != 4:
                                failures.append(
                                    f"{viewport['name']} dashboard: expected 4 section tabs, found {tabs.count()}"
                                )
                            else:
                                tab_nav = page.locator(".dashboard-quick-nav")
                                tab_nav_style = tab_nav.evaluate(
                                    "(element) => ({position: getComputedStyle(element).position, top: getComputedStyle(element).top, background: getComputedStyle(element).backgroundColor})"
                                )
                                expected_tab_top = "96px" if viewport["name"].startswith("mobile") else "68px"
                                if (
                                    tab_nav_style["position"] != "sticky"
                                    or tab_nav_style["top"] != expected_tab_top
                                    or tab_nav_style["background"] in ("rgba(0, 0, 0, 0)", "transparent")
                                ):
                                    failures.append(
                                        f"{viewport['name']} dashboard: section navigation is not visibly sticky beneath the application header ({tab_nav_style})"
                                    )
                                search_position = page.locator(".dashboard-search-area").evaluate(
                                    "(element) => getComputedStyle(element).position"
                                )
                                if search_position == "sticky":
                                    failures.append(
                                        f"{viewport['name']} dashboard: search area should not compete with sticky navigation"
                                    )
                                tab_names = ["shortlist", "follow-up", "employer-discovery", "import"]
                                if tabs.first.get_attribute("role") != "tab":
                                    failures.append(
                                        f"{viewport['name']} dashboard: section navigation is not exposed as tabs"
                                    )
                                for tab_name in tab_names:
                                    tab = page.locator(f'[data-tab-link="{tab_name}"]')
                                    if tab.count() != 1 or tab.get_attribute("aria-controls") is None:
                                        failures.append(
                                            f"{viewport['name']} dashboard: missing accessible tab control for {tab_name}"
                                        )
                                visible_panels = page.locator("[data-dashboard-tab]:visible")
                                if visible_panels.count() != 1 or visible_panels.get_attribute("data-dashboard-tab") != "shortlist":
                                    failures.append(
                                        f"{viewport['name']} dashboard: shortlist should be the single initially visible tab panel"
                                    )
                                follow_tab = page.locator('[data-tab-link="follow-up"]')
                                follow_tab.click()
                                if (
                                    page.locator("#follow-up").is_hidden()
                                    or follow_tab.get_attribute("aria-selected") != "true"
                                    or page.locator("#shortlist-panel").is_visible()
                                ):
                                    failures.append(
                                        f"{viewport['name']} dashboard: follow-up tab did not activate its panel"
                                    )
                                follow_tab.press("ArrowRight")
                                discovery_tab = page.locator('[data-tab-link="employer-discovery"]')
                                if (
                                    not discovery_tab.evaluate("(element) => element === document.activeElement")
                                    or discovery_tab.get_attribute("aria-selected") != "true"
                                    or page.locator("#employer-discovery-panel").is_hidden()
                                ):
                                    failures.append(
                                        f"{viewport['name']} dashboard: arrow-key tab navigation failed"
                                    )
                                page.locator('[data-tab-link="import"]').click()
                                if (
                                    page.locator("#import-jobs-panel").is_hidden()
                                    or page.locator('#import-jobs-panel form[action="/import"]').count() != 1
                                ):
                                    failures.append(
                                        f"{viewport['name']} dashboard: import tab does not reveal the import form"
                                    )
                                page.locator('[data-tab-link="shortlist"]').click()
                            if page.locator(".dashboard-header-actions a").count() != 2:
                                failures.append(
                                    f"{viewport['name']} dashboard: expected 2 header actions"
                                )

                            filter_panel = page.locator(".dashboard-filter-panel")
                            if filter_panel.count() != 1 or filter_panel.get_attribute("open") is not None:
                                failures.append(
                                    f"{viewport['name']} dashboard: advanced filters should be available but initially collapsed"
                                )
                            if not page.locator(".dashboard-search-area").is_visible():
                                failures.append(
                                    f"{viewport['name']} dashboard: primary search controls are not visible"
                                )
                            if page.locator(".shortlist-heading").count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing shortlist heading and result summary"
                                )
                            if page.locator(".job-list").count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: job cards are not grouped in the redesigned list"
                                )
                            if page.locator(".job-card").count() < 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: no redesigned job cards are visible"
                                )
                            if page.locator(".job-card-main").count() < 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: job decision details are missing"
                                )
                            if page.locator(".job-card-stage select").count() < 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: application stage control is missing from job cards"
                                )
                            if page.locator(".job-save-form button").count() < 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: save action is missing from job cards"
                                )

                            if page.locator(".pipeline-overview").count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing application pipeline"
                                )
                            scorecard_panel = page.locator("#follow-up .scorecard-comparison-panel")
                            if scorecard_panel.count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing interview scorecard comparison"
                                )
                            if "Interview scorecard comparison" not in scorecard_panel.inner_text():
                                failures.append(
                                    f"{viewport['name']} dashboard: scorecard comparison heading is not visible"
                                )
                            followup_panel = page.locator("#follow-up .followup-panel")
                            if followup_panel.count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing follow-up queue"
                                )
                            if page.locator("#follow-up .followup-column").count() != 3:
                                failures.append(
                                    f"{viewport['name']} dashboard: expected overdue, today, and upcoming follow-up groups"
                                )
                            if page.locator("#follow-up .followup-counts span").count() != 3:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing follow-up summary counts"
                                )
                            if page.locator("#follow-up .followup-history").count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing recent follow-up activity history"
                                )
                            if page.locator("#follow-up .interview-agenda").count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing upcoming interview agenda"
                                )
                            agenda_text = page.locator("#follow-up .interview-agenda").inner_text()
                            if "13:45" not in agenda_text or "Conference room A" not in agenda_text or "In person" not in agenda_text:
                                failures.append(
                                    f"{viewport['name']} dashboard: interview logistics missing from agenda"
                                )
                            if "2/6 complete" not in agenda_text:
                                failures.append(
                                    f"{viewport['name']} dashboard: interview preparation progress missing"
                                )
                            if page.locator("#follow-up .interview-agenda-item").filter(
                                has_text="Browser smoke interview agenda"
                            ).count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: upcoming interview is not visible in agenda"
                                )
                            if page.locator(".job-search-metrics").count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing job search performance metrics"
                                )
                            if page.locator(".job-search-metric").count() != 5:
                                failures.append(
                                    f"{viewport['name']} dashboard: expected five job search metrics"
                                )
                            if page.locator(".pipeline-stage").count() != 7:
                                failures.append(
                                    f"{viewport['name']} dashboard: expected 7 application pipeline stages"
                                )
                            if page.locator('.search-form select[name="sort"] option[value="application"]').count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: missing application-stage sort option"
                                )
                            if page.locator(".job-card").count():
                                if page.locator(".job-card-compensation strong").count() != page.locator(".job-card").count():
                                    failures.append(
                                        f"{viewport['name']} dashboard: job cards missing visible compensation"
                                    )
                                if page.locator(".job-match-score strong").count() != page.locator(".job-card").count():
                                    failures.append(
                                        f"{viewport['name']} dashboard: job cards missing visible match score"
                                    )

                            stage_filter = page.locator(
                                '.search-form select[name="application"]'
                            )
                            if stage_filter.count() != 1:
                                failures.append(
                                    f"{viewport['name']} dashboard: expected one server-side application stage filter"
                                )
                            if page.locator("#application-status-filter").count():
                                failures.append(
                                    f"{viewport['name']} dashboard: obsolete client-side status filter remains"
                                )
                            if stage_filter.count() == 1:
                                try:
                                    with page.expect_navigation(wait_until="networkidle"):
                                        stage_filter.select_option("Applied")
                                    if stage_filter.input_value() != "Applied":
                                        failures.append(
                                            f"{viewport['name']} dashboard: application stage selection was not retained"
                                        )
                                except Exception as error:
                                    failures.append(
                                        f"{viewport['name']} dashboard: application stage filter failed: {error}"
                                    )

                        overflow = page.evaluate(
                            "document.documentElement.scrollWidth > "
                            "document.documentElement.clientWidth + 1"
                        )
                        if viewport["name"].startswith("mobile"):
                            undersized_targets = page.locator(
                                ".app-nav-links a, .dashboard-quick-nav a, .queue-chip, "
                                ".job-open-posting, .job-save-form button, .search-form button, "
                                ".search-form input, .search-form select, .job-card-stage select, "
                                ".dashboard-header-actions a"
                            ).evaluate_all("""elements => elements
                                .filter(element => {
                                    const style = getComputedStyle(element);
                                    const rect = element.getBoundingClientRect();
                                    return style.display !== "none" &&
                                        style.visibility !== "hidden" && rect.height > 0 &&
                                        rect.height < 40;
                                })
                                .map(element => ({
                                    selector: element.tagName.toLowerCase(),
                                    className: typeof element.className === "string"
                                        ? element.className : "",
                                    height: Math.round(element.getBoundingClientRect().height)
                                }))""")
                            if undersized_targets:
                                failures.append(
                                    f"{viewport['name']} {path}: undersized touch targets "
                                    f"(minimum 40px) {undersized_targets}"
                                )

                        if overflow:
                            details = page.evaluate("""() => ({
                                widths: {
                                    viewport: document.documentElement.clientWidth,
                                    document: document.documentElement.scrollWidth
                                },
                                offenders: Array.from(document.querySelectorAll("body *"))
                                    .map(element => {
                                        const rect = element.getBoundingClientRect();
                                        return {
                                            tag: element.tagName,
                                            id: element.id,
                                            className: typeof element.className === "string"
                                                ? element.className.slice(0, 100) : "",
                                            left: Math.round(rect.left),
                                            right: Math.round(rect.right),
                                            width: Math.round(rect.width),
                                            scrollWidth: element.scrollWidth,
                                            text: (element.innerText || "").trim().slice(0, 60)
                                        };
                                    })
                                    .filter(item => item.right > innerWidth + 1 || item.left < -1)
                                    .sort((a, b) => b.right - a.right)
                                    .slice(0, 12)
                            })""")
                            failures.append(
                                f"{viewport['name']} {path}: horizontal overflow "
                                f"{details}"
                            )

                    detail_response = page.goto(
                        f"{BASE_URL}/job/{timeline_job_id}",
                        wait_until="networkidle",
                        timeout=30000,
                    )
                    if detail_response is None or detail_response.status != 200:
                        status = detail_response.status if detail_response else "no response"
                        failures.append(
                            f"{viewport['name']} job detail: HTTP {status}"
                        )
                    else:
                        if page.locator("#application-timeline").count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: missing application timeline"
                            )
                        if page.locator(".timeline-entry-form").count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: missing timeline entry form"
                            )
                        if page.locator("#job-contacts").count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: missing job contacts section"
                            )
                        contact_form = page.locator(".job-contacts > .contact-form")
                        contact_form.locator("[name='name']").fill(
                            f"Browser Recruiter {viewport['name']}"
                        )
                        contact_form.locator("[name='role']").fill("Talent Acquisition")
                        contact_form.locator("[name='email']").fill("recruiter@example.com")
                        contact_form.locator("[name='phone']").fill("555-0100")
                        contact_form.locator("[name='linkedin_url']").fill(
                            "https://www.linkedin.com/in/example-recruiter"
                        )
                        contact_form.locator("[name='notes']").fill(
                            "Contact added in browser smoke test."
                        )
                        contact_form.locator("button[type='submit']").click()
                        page.wait_for_load_state("networkidle")
                        contact_card = page.locator(".job-contact-card").filter(
                            has_text=f"Browser Recruiter {viewport['name']}"
                        )
                        if contact_card.count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: submitted contact not visible"
                            )
                        elif contact_card.locator("a[href^='mailto:']").count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: contact email link missing"
                            )
                        contact_card.locator("details summary").click()
                        edit_form = contact_card.locator("details form")
                        edit_form.locator("[name='role']").fill("Senior Recruiter")
                        with page.expect_navigation(wait_until="networkidle"):
                            edit_form.locator("button[type='submit']").click()
                        updated_card = page.locator(".job-contact-card").filter(
                            has_text=f"Browser Recruiter {viewport['name']}"
                        )
                        updated_role = updated_card.locator(".job-contact-heading span")
                        if updated_card.count() != 1 or updated_role.count() != 1 or updated_role.inner_text() != "Senior Recruiter":
                            failures.append(
                                f"{viewport['name']} job detail: contact edit not saved; "
                                f"cards={page.locator('.job-contact-card').count()}, "
                                f"role={updated_role.all_inner_texts()}"
                            )

                        page.locator("#timeline_event_type").select_option("recruiter_contact")
                        page.locator("#timeline_event_date").fill(date.today().isoformat())
                        contact_options = page.locator("#timeline_contact_id option")
                        page.locator("#timeline_contact_id").select_option(
                            index=contact_options.count() - 1
                        )
                        interaction_title = f"Browser recruiter call {viewport['name']}"
                        page.locator("#timeline_title").fill(interaction_title)
                        page.locator("#timeline_notes").fill(
                            "Discussed process and next steps with recruiter."
                        )
                        page.locator(".timeline-entry-form button[type='submit']").click()
                        page.wait_for_load_state("networkidle")
                        interaction_card = page.locator(".timeline-item").filter(
                            has_text=interaction_title
                        )
                        if interaction_card.count() != 1 or f"Browser Recruiter {viewport['name']}" not in interaction_card.inner_text():
                            failures.append(
                                f"{viewport['name']} job detail: recruiter interaction not linked to saved contact"
                            )

                        page.locator("#timeline_event_type").select_option("interview")
                        page.locator("#timeline_event_date").fill((date.today() + timedelta(days=7)).isoformat())
                        page.locator("#timeline_event_time").fill("14:30")
                        page.locator("#timeline_event_format").select_option("Video")
                        page.locator("#timeline_event_location").fill("Microsoft Teams")
                        contact_options = page.locator("#timeline_contact_id option")
                        page.locator("#timeline_contact_id").select_option(
                            index=contact_options.count() - 1
                        )
                        event_title = f"Browser smoke interview {viewport['name']}"
                        page.locator("#timeline_title").fill(event_title)
                        page.locator("#timeline_notes").fill("Timeline entry submitted in browser smoke test.")
                        page.locator(".timeline-entry-form button[type='submit']").click()
                        page.wait_for_load_state("networkidle")
                        event_card = page.locator(".timeline-item").filter(
                            has_text=event_title
                        )
                        if event_card.count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: submitted timeline event not visible"
                            )
                        else:
                            logistics = event_card.locator(".timeline-event-logistics")
                            if logistics.count() != 1 or "14:30" not in logistics.inner_text() or "Microsoft Teams" not in logistics.inner_text() or f"Browser Recruiter {viewport['name']}" not in logistics.inner_text():
                                failures.append(
                                    f"{viewport['name']} job detail: interview logistics or linked contact missing"
                                )
                        edit_schedule = event_card.locator(".interview-schedule-edit")
                        if edit_schedule.count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: scheduled interview edit form missing"
                            )
                        else:
                            edit_schedule.locator("summary").click()
                            edit_schedule.locator("[name='event_time']").fill("16:15")
                            edit_schedule.locator("[name='event_location']").fill("Updated meeting room")
                            edit_schedule.locator("button[type='submit']").click()
                            page.wait_for_load_state("networkidle")
                            updated_event = page.locator(
                                ".timeline-item:has(.timeline-event-logistics)"
                            ).filter(has_text=event_title)
                            updated_logistics = updated_event.locator(".timeline-event-logistics").inner_text()
                            if "16:15" not in updated_logistics or "Updated meeting room" not in updated_logistics:
                                failures.append(
                                    f"{viewport['name']} job detail: rescheduled interview details not saved"
                                )
                        prep_panel = page.locator(
                            ".timeline-item:has(.interview-prep)"
                        ).filter(has_text=event_title).locator(".interview-prep")
                        if prep_panel.count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: interview preparation panel missing"
                            )
                        else:
                            prep_panel.locator("summary").click()
                            prep_panel.locator("[name='company_research']").fill(
                                "Research notes saved by browser test."
                            )
                            prep_panel.locator("[name='talking_points']").fill(
                                "Discuss recruiting and employee relations experience."
                            )
                            prep_panel.locator("[name='completed_tasks'][value='company_research']").check()
                            prep_panel.locator("[name='completed_tasks'][value='questions']").check()
                            prep_panel.locator("button[type='submit']").click()
                            page.wait_for_load_state("networkidle")
                            saved_prep = page.locator(
                                ".timeline-item:has(.interview-prep)"
                            ).filter(has_text=event_title).locator(".interview-prep")
                            saved_prep.locator("summary").click()
                            saved_research = saved_prep.locator("[name='company_research']").input_value()
                            saved_check = saved_prep.locator(
                                "[name='completed_tasks'][value='company_research']"
                            ).is_checked()
                            if saved_research != "Research notes saved by browser test." or not saved_check:
                                failures.append(
                                    f"{viewport['name']} job detail: interview preparation was not saved"
                                )
                        status_form = event_card.locator(".timeline-status-form")
                        if status_form.count() != 1:
                            failures.append(
                                f"{viewport['name']} job detail: scheduled interview actions missing"
                            )
                        else:
                            with page.expect_response(
                                lambda response: response.request.method == "POST"
                                and "/status" in response.url
                            ) as status_response:
                                status_form.locator("button[value='completed']").click()
                            page.wait_for_load_state("networkidle")
                            response_status = status_response.value.status
                            status_label = page.locator(
                                ".timeline-item:has(.timeline-event-status)"
                            ).filter(has_text=event_title).locator(
                                ".timeline-event-status"
                            ).inner_text()
                            if response_status != 302 or status_label.strip() != "Completed":
                                failures.append(
                                    f"{viewport['name']} job detail: completed interview status "
                                    f"not saved (HTTP {response_status}, label={status_label!r})"
                                )
                            debrief = page.locator(
                                ".timeline-item:has(.interview-debrief)"
                            ).filter(has_text=event_title).locator(".interview-debrief")
                            if debrief.count() != 1:
                                failures.append(
                                    f"{viewport['name']} job detail: completed interview debrief missing"
                                )
                            else:
                                debrief.locator("summary").click()
                                debrief.locator("[name='overall_impression']").select_option("positive")
                                debrief.locator("[name='role_fit_score']").select_option("4")
                                debrief.locator("[name='manager_fit_score']").select_option("3")
                                debrief.locator("[name='culture_fit_score']").select_option("5")
                                debrief.locator("[name='went_well']").fill(
                                    "Strong examples and clear answers."
                                )
                                debrief.locator("[name='next_steps']").fill(
                                    "Recruiter promised an update next week."
                                )
                                debrief_follow_up = (
                                    date.today() + timedelta(days=3)
                                ).isoformat()
                                debrief.locator("[name='follow_up_date']").fill(
                                    debrief_follow_up
                                )
                                with page.expect_response(
                                    lambda response: response.request.method == "POST"
                                    and "/debrief" in response.url
                                ) as debrief_response:
                                    debrief.locator("button[type='submit']").click()
                                page.wait_for_load_state("networkidle")
                                saved_debrief = page.locator(
                                    ".timeline-item:has(.interview-debrief)"
                                ).filter(has_text=event_title).locator(".interview-debrief")
                                saved_went_well = saved_debrief.locator(
                                    "[name='went_well']"
                                ).input_value()
                                saved_follow_up = saved_debrief.locator(
                                    "[name='follow_up_date']"
                                ).input_value()
                                saved_role_fit = saved_debrief.locator(
                                    "[name='role_fit_score']"
                                ).input_value()
                                saved_manager_fit = saved_debrief.locator(
                                    "[name='manager_fit_score']"
                                ).input_value()
                                if (
                                    debrief_response.value.status != 302
                                    or saved_went_well != "Strong examples and clear answers."
                                    or saved_follow_up != debrief_follow_up
                                    or saved_role_fit != "4"
                                    or saved_manager_fit != "3"
                                ):
                                    failures.append(
                                        f"{viewport['name']} job detail: interview debrief not saved "
                                        f"(HTTP {debrief_response.value.status}, value={saved_went_well!r})"
                                    )
                        detail_overflow = page.evaluate(
                            "document.documentElement.scrollWidth > "
                            "document.documentElement.clientWidth + 1"
                        )
                        if detail_overflow:
                            failures.append(
                                f"{viewport['name']} job detail: horizontal overflow"
                            )

                    for error in page_errors:
                        failures.append(
                            f"{viewport['name']} JavaScript page error: {error}"
                        )
                    page.close()
                    print(
                        f"Checked {len(PAGES)} routes at "
                        f"{viewport['name']} ({viewport['width']}px)"
                    )
            finally:
                browser.close()
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        temporary_database.cleanup()

    if failures:
        print("Browser smoke checks failed:")
        for failure in failures:
            print(f" - {failure}")
        return 1

    print(f"Browser smoke checks passed: {len(PAGES)} routes, desktop and mobile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
