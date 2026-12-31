"""Read-only discovery from public Greenhouse, Lever, Ashby, SmartRecruiters, Workable, and Workday job boards."""

import json
import re
import html
import time
import uuid
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from urllib.error import URLError, HTTPError
from http.client import IncompleteRead

from scan_accounting import classify_error, determine_scan_state, sanitize_error_detail
from listing_validation import normalized_listing_fields

BASE = Path(__file__).resolve().parent
CONFIG = BASE / "job_boards.json"

MAX_BOARDS_PER_SCAN = 40
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
TIMEOUT_SECONDS = 15
WORKDAY_PAGE_SIZE = 20
MAX_WORKDAY_RESULTS = 200
MAX_WORKDAY_TARGETED_RESULTS = 240
MAX_WORKDAY_RESULTS_PER_QUERY = 40
WORKDAY_SEARCH_TERMS = (
    "human resources",
    "employee relations",
    "talent acquisition",
    "recruiter",
    "payroll",
    "benefits",
)
MAX_WORKDAY_DETAIL_REQUESTS = 30


def _load_configured_boards():
    with CONFIG.open("r", encoding="utf-8") as f:
        boards = json.load(f)

    if not isinstance(boards, list):
        raise ValueError("job_boards.json must contain a list.")

    return [b for b in boards if isinstance(b, dict)]


def _load_active_boards():
    return [
        b for b in _load_configured_boards() if b.get("active", True)
    ]


def load_boards(include_inactive=False):
    configured = _load_configured_boards()
    active = [
        b for b in configured if b.get("active", True)
    ][:MAX_BOARDS_PER_SCAN]
    if not include_inactive:
        return active
    skipped = [
        b for b in configured if not b.get("active", True)
    ]
    return active + skipped


def clean_html(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_date(value, milliseconds=False):
    if not value:
        return ""

    try:
        if milliseconds:
            dt = datetime.fromtimestamp(
                float(value) / 1000,
                tz=timezone.utc
            )
        else:
            dt = datetime.fromisoformat(
                str(value).replace("Z", "+00:00")
            )

        return dt.date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def normalize_timestamp(value, milliseconds=False):
    """Preserve a source-provided publication timestamp, including its offset.

    Date-only and relative labels are deliberately not promoted to precise
    timestamps; callers should retain those in posted_date/posted_label.
    """
    if value in (None, ""):
        return ""
    try:
        if milliseconds:
            parsed = datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc)
        else:
            raw = str(value).strip()
            if not re.search(r"[Tt ]\d{2}:\d{2}", raw):
                return ""
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return ""
        return parsed.isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def fetch_json(url, payload=None):
    """Fetch JSON with bounded retries and response-size protection.

    Supplying payload sends a JSON POST, used by public Workday job boards.
    """
    import time
    from datetime import datetime, timezone
    from email.utils import parsedate_to_datetime
    from urllib.error import HTTPError, URLError

    max_attempts = 3
    retryable_statuses = {408, 425, 429, 500, 502, 503, 504}

    for attempt in range(max_attempts):
        headers = {
            "User-Agent": "Midwest-HR-Job-Hunter/1.0",
            "Accept": "application/json",
        }
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers)

        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                length = response.info().get("Content-Length")
                if length:
                    try:
                        if int(length) > MAX_RESPONSE_BYTES:
                            raise ValueError(
                                "Response exceeded the 5 MB safety limit."
                            )
                    except (TypeError, ValueError) as exc:
                        if isinstance(exc, ValueError) and str(exc).startswith("Response"):
                            raise

                data = response.read(MAX_RESPONSE_BYTES + 1)

                if len(data) > MAX_RESPONSE_BYTES:
                    raise ValueError(
                        "Response exceeded the 5 MB safety limit."
                    )

                charset = response.info().get_content_charset("utf-8")
                return json.loads(data.decode(charset))

        except HTTPError as exc:
            if exc.code not in retryable_statuses or attempt == max_attempts - 1:
                raise

            delay = min(0.75 * (2 ** attempt), 8.0)
            retry_after = exc.headers.get("Retry-After") if exc.headers else None

            if retry_after:
                try:
                    delay = max(0.0, float(retry_after))
                except (TypeError, ValueError):
                    try:
                        retry_date = parsedate_to_datetime(retry_after)
                        if retry_date.tzinfo is None:
                            retry_date = retry_date.replace(tzinfo=timezone.utc)
                        delay = max(
                            0.0,
                            (retry_date - datetime.now(timezone.utc)).total_seconds(),
                        )
                    except (TypeError, ValueError, OverflowError):
                        pass

            exc.close()
            time.sleep(min(delay, 15.0))

        except (IncompleteRead, URLError, TimeoutError, ConnectionError, OSError):
            if attempt == max_attempts - 1:
                raise
            time.sleep(min(0.75 * (2 ** attempt), 8.0))

    raise RuntimeError("JSON request exhausted its retry attempts.")



def fetch_greenhouse(board):
    token = str(board.get("token", "")).strip()

    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid Greenhouse board token.")

    url = (
        "https://boards-api.greenhouse.io/v1/boards/"
        + token + "/jobs?content=true&pay_transparency=true"
    )

    data = fetch_json(url)
    jobs = []

    for item in data.get("jobs", []):
        location = item.get("location") or {}
        published = item.get("first_published") or item.get("first_published_at")
        salary = ""
        pay_ranges = item.get("pay_input_ranges") or []
        if isinstance(pay_ranges, list):
            for pay_range in pay_ranges:
                if not isinstance(pay_range, dict):
                    continue
                currency = str(pay_range.get("currency_type") or "USD").upper()
                try:
                    low_cents = int(pay_range.get("min_cents"))
                    high_cents = int(pay_range.get("max_cents"))
                except (TypeError, ValueError, OverflowError):
                    continue
                if currency != "USD" or low_cents <= 0 or high_cents < low_cents:
                    continue
                salary = f"${low_cents // 100:,}-${high_cents // 100:,}"
                pay_label = str(pay_range.get("title") or "").lower()
                if "hour" in pay_label:
                    salary += " per hour"
                break

        jobs.append({
            "title": item.get("title", ""),
            "company": board["company"],
            "location": location.get("name", ""),
            "salary": salary,
            "employment_type": "",
            "source": "Greenhouse: " + board["company"],
            "source_type": "Direct employer API",
            "url": item.get("absolute_url", ""),
            "description": clean_html(item.get("content", "")),
            "posted_date": normalize_date(published),
            "posted_at": normalize_timestamp(published),
        })

    return jobs


def fetch_lever(board):
    token = str(board.get("token", "")).strip()

    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid Lever site identifier.")

    url = (
        "https://api.lever.co/v0/postings/"
        + token + "?mode=json"
    )

    data = fetch_json(url)
    jobs = []

    for item in data if isinstance(data, list) else []:
        categories = item.get("categories") or {}

        description_parts = []

        # Prefer plain-text fields, falling back to their HTML equivalents.
        for plain_key, html_key in (
            ("descriptionPlain", "description"),
            ("openingPlain", "opening"),
            ("descriptionBodyPlain", "descriptionBody"),
            ("additionalPlain", "additional"),
        ):
            value = str(item.get(plain_key) or "").strip()
            if not value:
                value = clean_html(item.get(html_key, ""))

            if value and value not in description_parts:
                description_parts.append(value)

        # Lever stores responsibilities and qualifications in separate lists.
        for section in item.get("lists") or []:
            heading = str(section.get("text") or "").strip()
            content = clean_html(section.get("content", ""))

            if heading and heading not in description_parts:
                description_parts.append(heading)

            if content and content not in description_parts:
                description_parts.append(content)

        description = "\n\n".join(description_parts)

        location = categories.get("location", "")

        workplace = item.get("workplaceType", "")
        if workplace:
            location = (location + " " + workplace).strip()

        jobs.append({
            "title": item.get("text", ""),
            "company": board["company"],
            "location": location,
            "salary": "",
            "employment_type": categories.get("commitment", ""),
            "source": "Lever: " + board["company"],
            "source_type": "Direct employer API",
            "url": item.get("hostedUrl", ""),
            "description": clean_html(description),
            "posted_date": normalize_date(
                item.get("createdAt"),
                milliseconds=True
            ),
            "posted_at": normalize_timestamp(item.get("createdAt"), milliseconds=True)
        })

    return jobs




def fetch_ashby(board):
    token = str(board.get("token", "")).strip()

    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid Ashby job-board name.")

    url = (
        "https://api.ashbyhq.com/posting-api/job-board/"
        + token + "?includeCompensation=true"
    )
    data = fetch_json(url)
    jobs = []

    for item in data.get("jobs", []):
        if item.get("isListed") is False:
            continue

        compensation = item.get("compensation") or {}
        salary = (
            compensation.get("scrapeableCompensationSalarySummary")
            or compensation.get("compensationTierSummary")
            or ""
        )

        location_parts = [str(item.get("location") or "").strip()]
        for secondary in item.get("secondaryLocations") or []:
            value = str(secondary.get("location") or "").strip()
            if value and value not in location_parts:
                location_parts.append(value)

        workplace = str(item.get("workplaceType") or "").strip()
        location = "; ".join(x for x in location_parts if x)
        if workplace:
            location = (location + " " + workplace).strip()

        jobs.append({
            "title": item.get("title", ""),
            "company": board["company"],
            "location": location,
            "salary": salary,
            "employment_type": item.get("employmentType", ""),
            "source": "Ashby: " + board["company"],
            "source_type": "Direct employer API",
            "url": item.get("jobUrl") or item.get("applyUrl", ""),
            "description": (
                item.get("descriptionPlain")
                or clean_html(item.get("descriptionHtml", ""))
            ),
            "posted_date": normalize_date(item.get("publishedAt")),
            "posted_at": normalize_timestamp(item.get("publishedAt"))
        })

    return jobs


def _workable_job_url(item):
    """Return only a Workable-hosted HTTPS posting URL."""
    shortcode = str(item.get("shortcode") or "").strip()
    if shortcode and re.fullmatch(r"[A-Za-z0-9_-]+", shortcode):
        return "https://apply.workable.com/j/" + shortcode + "/"

    candidate = str(item.get("url") or item.get("application_url") or "").strip()
    parsed = urlparse(candidate)
    if (
        parsed.scheme == "https"
        and parsed.hostname == "apply.workable.com"
        and not parsed.username
        and not parsed.password
        and re.search(r"/j/[A-Za-z0-9_-]+/?$", parsed.path)
    ):
        return candidate
    return ""


def fetch_workable(board):
    """Read a company's public Workable job-widget feed."""
    token = str(board.get("token", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid Workable account identifier.")

    url = (
        "https://apply.workable.com/api/v1/widget/accounts/"
        + token + "?details=true"
    )
    data = fetch_json(url)
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise ValueError("Workable response did not contain a jobs list.")

    jobs = []
    for item in data["jobs"]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        job_url = _workable_job_url(item)
        if not title or not job_url:
            continue

        location_parts = []
        locations = item.get("locations")
        if isinstance(locations, list):
            for place in locations:
                if isinstance(place, dict):
                    parts = [
                        place.get("city"), place.get("state"),
                        place.get("country")
                    ]
                    label = ", ".join(
                        str(part).strip() for part in parts if part
                    )
                else:
                    label = str(place or "").strip()
                if label and label not in location_parts:
                    location_parts.append(label)

        if not location_parts:
            parts = [item.get("city"), item.get("state"), item.get("country")]
            label = ", ".join(
                str(part).strip() for part in parts if part
            )
            if label:
                location_parts.append(label)

        location = "; ".join(location_parts)
        if item.get("telecommuting") is True:
            location = (location + " Remote").strip()

        department = item.get("department") or ""
        if isinstance(department, dict):
            department = department.get("name") or department.get("label") or ""
        employment_type = str(item.get("employment_type") or "").strip()
        description = re.sub(r"\s+([,.;:!?])", r"\1", clean_html(item.get("description", "")))
        if department:
            department_label = str(department).strip()
            description = (
                "Department: " + department_label + "\n\n" + description
            ).strip()

        published_on = item.get("published_on")
        jobs.append({
            "title": title,
            "company": board["company"],
            "location": location,
            "salary": "",
            "employment_type": employment_type,
            "source": "Workable: " + board["company"],
            "source_type": "Direct employer API",
            "url": job_url,
            "description": description,
            "posted_date": normalize_date(published_on),
            "posted_at": normalize_timestamp(published_on),
        })

    return jobs


def fetch_smartrecruiters(board):
    token = str(board.get("token", "")).strip()

    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid SmartRecruiters company identifier.")

    base = "https://api.smartrecruiters.com/v1/companies/" + token

    # Retrieve all available posting pages, with a safety ceiling.
    page_size = 100
    max_pages = 20
    postings = []
    seen_ids = set()

    for page in range(max_pages):
        offset = page * page_size
        list_url = (
            base + "/postings?limit=" + str(page_size)
            + "&offset=" + str(offset)
        )
        data = fetch_json(list_url)
        page_items = data.get("content", [])

        if not isinstance(page_items, list):
            raise ValueError(
                "SmartRecruiters returned an invalid postings collection."
            )

        if not page_items:
            break

        for item in page_items:
            posting_id = str(item.get("id") or "").strip()
            if posting_id and posting_id not in seen_ids:
                seen_ids.add(posting_id)
                postings.append(item)

        total_found = data.get("totalFound")
        if total_found is not None:
            try:
                if len(postings) >= int(total_found):
                    break
            except (TypeError, ValueError):
                pass

        if len(page_items) < page_size:
            break

    # Fetch full descriptions only for likely HR, recruiting, and people roles.
    likely_hr = re.compile(
        r"\b(hr|human resources|human capital|talent acquisition|"
        r"recruit|people operations|people partner|employee relations|"
        r"labor relations|benefits|compensation|payroll|hris|"
        r"learning and development|organizational development)\b",
        re.IGNORECASE
    )

    jobs = []
    detail_requests = 0
    max_detail_requests = 30

    for item in postings:
        title = str(item.get("name") or "").strip()
        department = item.get("department") or {}
        function = item.get("function") or {}
        department_text = str(department.get("label") or "")
        function_text = str(function.get("label") or "")

        if not likely_hr.search(
            title + " " + department_text + " " + function_text
        ):
            continue

        posting_id = str(item.get("id") or "").strip()
        if not posting_id or not re.fullmatch(r"[A-Za-z0-9_-]+", posting_id):
            continue

        if detail_requests >= max_detail_requests:
            break

        detail_requests += 1
        details = {}

        try:
            details = fetch_json(base + "/postings/" + posting_id)
        except (HTTPError, URLError, TimeoutError, ValueError,
                KeyError, OSError, json.JSONDecodeError):
            details = {}

        job_ad = details.get("jobAd") or {}
        sections = job_ad.get("sections") or {}
        description_parts = []

        for section in sections.values():
            if isinstance(section, dict):
                heading = str(section.get("title") or "").strip()
                content = str(section.get("text") or "").strip()
                if heading:
                    description_parts.append(heading)
                if content:
                    description_parts.append(content)

        location_data = item.get("location") or {}
        location_parts = [
            location_data.get("city", ""),
            location_data.get("region", ""),
            location_data.get("country", "")
        ]
        location = ", ".join(
            str(part).strip() for part in location_parts if part
        )

        if location_data.get("remote"):
            location = (location + " Remote").strip()

        employment = item.get("typeOfEmployment") or {}
        apply_url = details.get("applyUrl") or (
            "https://careers.smartrecruiters.com/"
            + token + "/" + posting_id
        )

        jobs.append({
            "title": title or details.get("name", ""),
            "company": board["company"],
            "location": location,
            "salary": "",
            "employment_type": employment.get("label", ""),
            "source": "SmartRecruiters: " + board["company"],
            "source_type": "Direct employer API",
            "url": apply_url,
            "description": clean_html("\n\n".join(description_parts)),
            "posted_date": normalize_date(item.get("releasedDate")),
            "posted_at": normalize_timestamp(item.get("releasedDate"))
        })

    return jobs




def fetch_phenom(board):
    """Retrieve Mercy Health jobs through its public Phenom search endpoint."""
    endpoint = "https://careers.mercy.com/widgets"
    page_size = 100
    max_pages = 50
    jobs = []
    total_hits = None

    for page in range(max_pages):
        offset = page * page_size

        payload = {
            "ddoKey": "refineSearch",
            "jobs": True,
            "from": offset,
            "size": page_size,
            "sort": {
                "order": "desc",
                "field": "dateCreated"
            }
        }

        request = Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
                "Content-Type": "application/json"
            },
            method="POST"
        )

        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)

        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Mercy Phenom response exceeded the 5 MB safety limit.")

        data = json.loads(raw.decode("utf-8"))
        results = data.get("refineSearch") or {}
        page_jobs = results.get("data", {}).get("jobs") or []

        if total_hits is None:
            total_hits = int(results.get("totalHits", 0))

        if not page_jobs:
            break

        for item in page_jobs:
            parser = item.get("ml_job_parser") or {}

            description_parts = []
            for value in (
                item.get("descriptionTeaser"),
                parser.get("descriptionTeaser_ats"),
                parser.get("descriptionTeaser")
            ):
                cleaned = clean_html(value)
                if cleaned and cleaned not in description_parts:
                    description_parts.append(cleaned)

            city_state = (
                item.get("cityStateCountry")
                or item.get("cityState")
                or ""
            )

            location = (
                city_state
                or item.get("location")
                or item.get("address")
                or ""
            )

            apply_url = item.get("applyUrl", "") or ""
            remote_value = str(item.get("remote") or "").strip()
            remote_flag = (
                bool(remote_value)
                and remote_value.lower() not in (
                    "on-site", "onsite", "false", "none", "no"
                )
            )

            # Some Phenom feeds identify remote work in the application URL.
            any_state_url = "work-at-home---any-state" in apply_url.lower()
            work_location = ""

            if remote_flag or any_state_url:
                if remote_value:
                    location = (
                        str(location) + " | " + remote_value
                    ).strip(" |")

                country_text = str(city_state or location).lower()
                if any_state_url and "united states" in country_text:
                    work_location = "Remote - Any State, United States"
                elif remote_value:
                    work_location = (
                        remote_value if "remote" in remote_value.lower()
                        or "work from home" in remote_value.lower()
                        else "Remote"
                    )
                else:
                    work_location = "Remote"

            schedule = item.get("schedule") or ""
            employment_type = item.get("type") or ""
            if schedule and employment_type:
                employment_type = str(schedule) + " | " + str(employment_type)
            elif schedule:
                employment_type = str(schedule)

            jobs.append({
                "title": item.get("title", ""),
                "company": board["company"],
                "location": location,
                "salary": "",
                "employment_type": employment_type,
                "source": "Phenom: " + board["company"],
                "source_type": "Direct employer API",
                "url": apply_url,
                "work_location": work_location,
                "description": clean_html("\n\n".join(description_parts)),
                "posted_date": normalize_date(item.get("postedDate")),
                "posted_at": normalize_timestamp(item.get("postedDate"))
            })

        if len(jobs) >= total_hits:
            break

    if total_hits is not None and len(jobs) < total_hits and len(jobs) < page_size * max_pages:
        raise ValueError(
            "Mercy feed pagination incomplete: retrieved "
            + str(len(jobs)) + " of " + str(total_hits) + " listings."
        )

    return jobs


def is_relevant_job(job):
    """Keep plausible HR, recruiting, and people-function opportunities."""
    title = str(job.get("title", "")).lower().strip()
    description = str(job.get("description", "")).lower()


    # Exclude physician/provider contracting and payment roles.
    # These are not employee compensation or HR benefits positions.
    provider_admin_terms = (
        "physician/provider compensation arrangements",
        "physician compensation arrangements",
        "provider compensation arrangements",
        "physician network administration",
        "physician contracting process",
        "provider contracting",
        "payments to physicians",
        "physician payment controls",
    )
    provider_admin_title = (
        any(term in title for term in ("physician", "provider", "medical staff"))
        and any(term in title for term in (
            "compensation", "contract", "contracting", "payment"
        ))
    )
    provider_admin_description = (
        any(term in description for term in provider_admin_terms)
        and any(term in title for term in (
            "compensation", "contract", "contracting", "payment"
        ))
    )
    if provider_admin_title or provider_admin_description:
        return False

    excluded_title_patterns = [
        r"\binventory\b",
        r"\bstoreroom\b",
        r"\bmaintenance\b",
        r"\bwarehouse\b",
        r"\bproduction\b",
        r"\blogistics\b",
        r"\bsupply chain\b",
        r"\bbusiness development\b",
        r"\bsales\b",
    ]


    direct_title_patterns = [
        r"\bhr\b",
        r"human resources",
        r"human capital",
        r"talent acquisition",
        r"\brecruit(?:er|ing|ment)\b",
        r"recruiting operations",
        r"talent operations",
        r"people operations",
        r"people ops",
        r"people and culture",
        r"people & culture",
        r"people partner",
        r"employee relations",
        r"labor relations",
        r"labour relations",
        r"benefits",
        r"retirement plans?",
        r"leave administrator",
        r"leave specialist",
        r"compensation",
        r"payroll",
        r"hris",
        r"personnel",
        r"organizational development",
        r"learning and development",
        r"talent management",
        r"talent development",
        r"workforce development",
    ]

    # Preserve specific HR and recruiting occupations when the trailing
    # department or business-unit label happens to match an exclusion.
    # Generic operational titles containing "HR" remain excluded below.
    protected_direct_title_patterns = [
        r"\bhr\s+(?:generalist|business partner|manager|director|specialist|"
        r"coordinator|administrator|assistant|consultant|representative|"
        r"analyst|advisor|adviser|lead)\b",
        r"\b(?:sales\s+)?recruit(?:er|ing|ment)\b",
    ]

    if any(re.search(pattern, title) for pattern in protected_direct_title_patterns):
        return True

    if any(re.search(pattern, title) for pattern in excluded_title_patterns):
        return False

    if any(re.search(pattern, title) for pattern in direct_title_patterns):
        return True

    broad_title = any(term in title for term in (
        "office manager",
        "administrative manager",
        "business partner",
        "coordinator",
        "administrator",
    ))

    if not broad_title:
        return False

    hr_signals = [
        "employee relations",
        "labor relations",
        "labour relations",
        "talent acquisition",
        "recruiting",
        "recruitment",
        "benefits administration",
        "leave administration",
        "fmla",
        "ada accommodation",
        "hris",
        "personnel records",
        "employee records",
        "performance management",
        "corrective action",
        "payroll administration",
        "employment law",
        "employee engagement",
        "workforce planning",
        "hr department",
        "hr team",
    ]

    return sum(signal in description for signal in hr_signals) >= 2


def _workday_config(board):
    """Validate explicit public Workday board identifiers from its career URL."""
    tenant = str(board.get("tenant") or board.get("token") or "").strip()
    site = str(board.get("site") or "").strip()
    host = str(board.get("host") or "").strip().lower().rstrip(".")
    locale = str(board.get("locale") or "en-US").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tenant):
        raise ValueError("Invalid Workday tenant identifier.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", site):
        raise ValueError("Invalid Workday site identifier.")
    if not re.fullmatch(
        re.escape(tenant.lower()) + r"\.wd\d+\.myworkdayjobs\.com", host
    ):
        raise ValueError("Workday host does not match the supplied tenant.")
    if not re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", locale):
        raise ValueError("Invalid Workday locale.")
    return host, tenant, site, locale


def _workday_endpoint(board):
    host, tenant, site, _locale = _workday_config(board)
    return "https://" + host + "/wday/cxs/" + tenant + "/" + site + "/jobs"


def _workday_location_from_path(external_path):
    """Infer a US city/state from Workday's public /job/City-State/ path."""
    match = re.match(r"^/job/([^/]+)/", str(external_path or ""))
    if not match:
        return ""
    segment = match.group(1)
    state_match = re.fullmatch(r"(.+)-([A-Z]{2})", segment)
    if not state_match:
        return ""
    city = state_match.group(1).replace("-", " ").strip()
    state = state_match.group(2)
    if not city:
        return ""
    return city + ", " + state


def fetch_workday(board):
    """Read bounded general and targeted public Workday searches, deduplicated by posting path."""
    host, tenant, site, locale = _workday_config(board)
    endpoint = "https://" + host + "/wday/cxs/" + tenant + "/" + site + "/jobs"
    jobs_by_path = {}
    base_query = str(board.get("search_text") or "").strip()
    queries = [base_query]
    configured_terms = board.get("search_terms")
    search_terms = (
        [str(term).strip() for term in configured_terms if str(term).strip()]
        if isinstance(configured_terms, list)
        else list(WORKDAY_SEARCH_TERMS)
    )[:len(WORKDAY_SEARCH_TERMS)]
    queries.extend(term for term in search_terms if term.lower() != base_query.lower())

    targeted_count = 0
    for query_index, search_text in enumerate(queries):
        if query_index == 0:
            query_limit = MAX_WORKDAY_RESULTS
        else:
            query_limit = min(
                MAX_WORKDAY_RESULTS_PER_QUERY,
                MAX_WORKDAY_TARGETED_RESULTS - targeted_count,
            )
        if query_limit <= 0:
            break

        query_total = None
        for offset in range(0, query_limit, WORKDAY_PAGE_SIZE):
            payload = fetch_json(endpoint, payload={
                "appliedFacets": {},
                "limit": WORKDAY_PAGE_SIZE,
                "offset": offset,
                "searchText": search_text,
            })
            if not isinstance(payload, dict):
                raise ValueError("Workday returned an invalid JSON object.")
            page = payload.get("jobPostings")
            if not isinstance(page, list):
                raise ValueError("Workday response did not contain jobPostings.")

            if query_total is None:
                try:
                    query_total = max(0, int(payload.get("total", len(page))))
                except (TypeError, ValueError, OverflowError):
                    query_total = len(page)
            if not page:
                break

            for item in page:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title") or "").strip()
                external_path = str(item.get("externalPath") or "").strip()
                parsed_path = urlparse(external_path)
                if (
                    not title
                    or not external_path.startswith("/")
                    or parsed_path.scheme
                    or parsed_path.netloc
                    or ".." in parsed_path.path.split("/")
                    or external_path in jobs_by_path
                ):
                    continue
                jobs_by_path[external_path] = {
                    "title": title,
                    "company": board["company"],
                    "location": (
                        str(item.get("locationsText") or "").strip()
                        or _workday_location_from_path(external_path)
                    ),
                    "salary": "",
                    "employment_type": "",
                    "source": "Workday: " + board["company"],
                    "source_type": "Direct employer API",
                    "url": "https://" + host + "/" + locale + "/" + site + external_path,
                    "description": "",
                    "posted_date": "",
                    "posted_label": str(item.get("postedOn") or ""),
                    "_workday_external_path": external_path,
                }
                if query_index > 0:
                    targeted_count += 1
                if query_index > 0 and targeted_count >= MAX_WORKDAY_TARGETED_RESULTS:
                    break
            if (
                len(page) < WORKDAY_PAGE_SIZE
                or (query_total is not None and offset + WORKDAY_PAGE_SIZE >= query_total)
            ):
                break

    jobs = list(jobs_by_path.values())
    detail_candidates = [
        job for job in jobs
        if job.get("_workday_external_path") and is_relevant_job(job)
    ]
    detail_candidates.sort(key=lambda job: _workday_detail_priority(
        job.get("title", ""), job.get("location", "")
    ))

    for job in jobs:
        job.pop("_workday_external_path", None)

    for job in detail_candidates[:MAX_WORKDAY_DETAIL_REQUESTS]:
        external_path = urlparse(job["url"]).path
        # URL path is locale/site/externalPath. Reconstruct only the validated
        # external path so the detail request remains on the verified CXS host.
        marker = "/" + locale + "/" + site
        marker_index = external_path.find(marker)
        if marker_index < 0:
            continue
        posting_path = external_path[marker_index + len(marker):]
        detail_url = (
            "https://" + host + "/wday/cxs/" + tenant + "/" + site + posting_path
        )
        try:
            detail = fetch_json(detail_url)
            info = detail.get("jobPostingInfo", {}) if isinstance(detail, dict) else {}
            if not isinstance(info, dict):
                continue
            job["description"] = clean_html(info.get("jobDescription", ""))
            job["posted_date"] = normalize_date(info.get("startDate"))
            job["employment_type"] = str(info.get("timeType") or "")
            if info.get("location"):
                job["location"] = str(info["location"])
        except Exception:
            # Keep the valid public listing when its optional detail endpoint fails.
            continue

    return jobs


def _workday_detail_priority(title, location=""):
    """Prioritize Michigan and US-remote HR listings before global results.

    Geography allocates the bounded detail-request budget only. It does not
    discard international listings or assert work authorization.
    """
    place = str(location or "").strip().lower()
    if re.search(r"\bmichigan\b|,\s*mi\b", place):
        geography = 0
    elif (
        "united states" in place
        or "u.s." in place
        or ("remote" in place and re.search(r"\busa\b|\bus remote\b|remote - any state", place))
    ):
        geography = 1
    elif re.search(r",\s*(?:al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|in|ia|ks|ky|la|me|md|ma|mn|ms|mo|mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy)\b", place):
        geography = 2
    elif "remote" in place:
        geography = 3
    elif place:
        geography = 5
    else:
        geography = 4

    value = str(title or "").lower()
    priorities = (
        (0, ("employee relations", "labor relations", "labour relations")),
        (1, ("human resources", " hr ", "hr generalist", "hr business partner")),
        (2, ("talent acquisition", "recruiter", "recruiting")),
        (3, ("payroll", "benefits", "compensation", "hris")),
    )
    padded = " " + value + " "
    role = next(
        (priority for priority, terms in priorities
         if any(term in padded for term in terms)),
        4,
    )
    return geography, role

def verify_board_feed(board):
    """
    Perform a lightweight public-feed verification without downloading
    individual job descriptions or changing the active board configuration.

    A valid feed with zero listings is still verified.
    """
    if not isinstance(board, dict):
        return {
            "verified": False,
            "message": "Invalid board record."
        }

    platform = str(board.get("platform", "")).strip().lower()
    token = str(board.get("token", "")).strip()

    if platform == "workday":
        try:
            endpoint = _workday_endpoint(board)
            payload = fetch_json(endpoint, payload={
                "appliedFacets": {},
                "limit": WORKDAY_PAGE_SIZE,
                "offset": 0,
                "searchText": "",
            })
            if not isinstance(payload, dict) or not isinstance(
                payload.get("jobPostings"), list
            ):
                raise ValueError("Workday response did not contain jobPostings.")
            listings = payload["jobPostings"]
            try:
                total_found = max(0, int(payload.get("total", len(listings))))
            except (TypeError, ValueError, OverflowError):
                total_found = len(listings)
            return {
                "verified": True,
                "platform": platform,
                "token": str(board.get("tenant") or board.get("token") or ""),
                "endpoint": endpoint,
                "listing_count": total_found,
                "sample_count": len(listings),
                "message": (
                    "Public Workday feed verified."
                    if total_found else
                    "Public Workday feed verified, but currently reports zero listings."
                )
            }
        except Exception as exc:
            return {
                "verified": False,
                "platform": platform,
                "token": str(board.get("tenant") or board.get("token") or ""),
                "message": str(exc)[:300]
            }

    supported = {
        "greenhouse": (
            "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=false",
            "jobs"
        ),
        "lever": (
            "https://api.lever.co/v0/postings/{token}?mode=json",
            "list"
        ),
        "ashby": (
            "https://api.ashbyhq.com/posting-api/job-board/{token}",
            "jobs"
        ),
        "smartrecruiters": (
            "https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=1&offset=0",
            "content"
        ),
        "workable": (
            "https://apply.workable.com/api/v1/widget/accounts/{token}?details=true",
            "jobs"
        )
    }

    if platform not in supported:
        return {
            "verified": False,
            "platform": platform,
            "token": token,
            "message": "Platform requires a separate verification method."
        }

    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        return {
            "verified": False,
            "platform": platform,
            "token": token,
            "message": "Invalid or missing ATS identifier."
        }

    endpoint_template, expected_key = supported[platform]
    endpoint = endpoint_template.format(token=token)

    try:
        payload = fetch_json(endpoint)

        if expected_key == "list":
            if not isinstance(payload, list):
                raise ValueError("Expected a JSON list of postings.")
            listings = payload
            total_found = len(listings)
        else:
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object response.")

            listings = payload.get(expected_key)
            if not isinstance(listings, list):
                raise ValueError(
                    "Response did not contain the expected '" +
                    expected_key + "' list."
                )

            total_found = len(listings)

            if platform == "smartrecruiters":
                reported_total = payload.get("totalFound")
                if reported_total is not None:
                    try:
                        total_found = int(reported_total)
                    except (TypeError, ValueError):
                        pass

        return {
            "verified": True,
            "platform": platform,
            "token": token,
            "endpoint": endpoint,
            "listing_count": total_found,
            "sample_count": len(listings),
            "message": (
                "Public feed verified."
                if total_found else
                "Public feed verified, but currently reports zero listings."
            )
        }

    except Exception as exc:
        return {
            "verified": False,
            "platform": platform,
            "token": token,
            "endpoint": endpoint,
            "message": str(exc)[:300]
        }


def fetch_board(board):
    platform = str(board.get("platform", "")).strip().lower()

    if not board.get("company"):
        raise ValueError("Employer name is required.")
    if platform == "workday":
        return fetch_workday(board)
    if not board.get("token"):
        raise ValueError("Employer board identifier is required.")

    if platform == "greenhouse":
        return fetch_greenhouse(board)

    if platform == "lever":
        return fetch_lever(board)

    if platform == "ashby":
        return fetch_ashby(board)

    if platform == "smartrecruiters":
        return fetch_smartrecruiters(board)

    if platform == "workable":
        return fetch_workable(board)

    if platform == "phenom":
        return fetch_phenom(board)

    raise ValueError(
        "Platform must be greenhouse, lever, ashby, smartrecruiters, "
        "workable, phenom, or workday."
    )


def _scan_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def scan_boards(boards=None):
    """Scan configured boards and return scan-level and per-board accounting."""
    if boards is None:
        boards = load_boards(include_inactive=True)
    else:
        boards = list(boards or [])

    scan_id = "scan-" + uuid.uuid4().hex
    started_at = _scan_now()
    scan_started_monotonic = time.monotonic()

    configured_boards = []
    board_index_by_key = {}
    for board in boards:
        if not isinstance(board, dict):
            continue
        key = (
            str(board.get("platform", "")).strip().lower(),
            str(board.get("token", "")).strip(),
        )
        if key in board_index_by_key:
            existing_index = board_index_by_key[key]
            existing = configured_boards[existing_index]
            if not existing.get("active", True) and board.get("active", True):
                configured_boards[existing_index] = board
            continue
        board_index_by_key[key] = len(configured_boards)
        configured_boards.append(board)

    skipped_boards = [
        b for b in configured_boards if not b.get("active", True)
    ]
    attempt_boards = [
        b for b in configured_boards if b.get("active", True)
    ]

    result = {
        "scan_id": scan_id,
        "started_at": started_at,
        "finished_at": None,
        "duration_ms": None,
        "state": None,
        "boards_configured": len(configured_boards),
        "boards_attempted": 0,
        "boards_succeeded": 0,
        "boards_empty": 0,
        "boards_failed": 0,
        "boards_skipped": len(skipped_boards),
        "listings_received": None,
        "boards_checked": 0,
        "listings_found": 0,
        "jobs": [],
        "errors": [],
        "board_results": []
    }

    for board in skipped_boards:
        result["board_results"].append({
            "company": str(board.get("company", "Unknown employer")),
            "platform": str(board.get("platform", "")).strip().lower(),
            "token": str(board.get("token", "")).strip(),
            "status": "skipped",
            "outcome": "skipped",
            "attempted": 0,
            "started_at": None,
            "finished_at": None,
            "duration_ms": None,
            "listings_found": 0,
            "listings_received": None,
            "error": "",
            "error_code": None,
            "error_detail": ""
        })

    for board in attempt_boards:
        discovered_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        board_started_at = _scan_now()
        board_started_monotonic = time.monotonic()
        name = str(board.get("company", "Unknown employer"))
        platform = str(board.get("platform", "")).strip().lower()
        token = str(board.get("token", "")).strip()

        result["boards_checked"] += 1
        result["boards_attempted"] += 1

        try:
            jobs = fetch_board(board)
            if not isinstance(jobs, list):
                raise ValueError("Board fetch did not return a listing list.")

            for listing in jobs:
                if isinstance(listing, dict):
                    listing["title"], listing["url"] = normalized_listing_fields(listing)
                listing["_discovered_at"] = discovered_at
                listing["_discovery_platform"] = platform
                listing["_discovery_token"] = token

            duration_ms = max(0, round(
                (time.monotonic() - board_started_monotonic) * 1000
            ))
            board_finished_at = _scan_now()
            outcome = "success" if jobs else "empty"

            result["listings_found"] += len(jobs)
            result["jobs"].extend(jobs)
            if outcome == "success":
                result["boards_succeeded"] += 1
            else:
                result["boards_empty"] += 1

            result["board_results"].append({
                "company": name,
                "platform": platform,
                "token": token,
                "status": "success",
                "outcome": outcome,
                "attempted": 1,
                "started_at": board_started_at,
                "finished_at": board_finished_at,
                "duration_ms": duration_ms,
                "listings_found": len(jobs),
                "listings_received": len(jobs),
                "error": "",
                "error_code": None,
                "error_detail": ""
            })

        except (HTTPError, IncompleteRead, URLError, TimeoutError, ValueError,
                KeyError, TypeError, OSError, json.JSONDecodeError) as exc:
            duration_ms = max(0, round(
                (time.monotonic() - board_started_monotonic) * 1000
            ))
            board_finished_at = _scan_now()
            error_code, error_detail = classify_error(exc)
            error = sanitize_error_detail(exc)
            result["errors"].append(name + ": " + error)
            result["boards_failed"] += 1

            result["board_results"].append({
                "company": name,
                "platform": platform,
                "token": token,
                "status": "error",
                "outcome": "failure",
                "attempted": 1,
                "started_at": board_started_at,
                "finished_at": board_finished_at,
                "duration_ms": duration_ms,
                "listings_found": 0,
                "listings_received": None,
                "error": error,
                "error_code": error_code,
                "error_detail": error_detail
            })

    completed = [
        item for item in result["board_results"]
        if item.get("outcome") in ("success", "empty")
    ]
    if completed:
        result["listings_received"] = sum(
            int(item.get("listings_received") or 0) for item in completed
        )

    result["finished_at"] = _scan_now()
    result["duration_ms"] = max(0, round(
        (time.monotonic() - scan_started_monotonic) * 1000
    ))
    result["state"] = determine_scan_state(
        result["boards_configured"],
        result["boards_attempted"],
        result["boards_failed"],
        result["boards_skipped"],
    )
    return result
