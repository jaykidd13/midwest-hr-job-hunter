"""Bounded, read-only adapters for public Pinpoint and iCIMS employer boards."""
import html
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from urllib.error import HTTPError, URLError

MAX_ICIMS_PAGES = 20
MAX_ICIMS_RESPONSE_BYTES = 5 * 1024 * 1024
ICIMS_TIMEOUT_SECONDS = 15


def _text(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _is_expected_https_url(url, expected_host):
    """Accept only the expected HTTPS origin without userinfo or nonstandard ports."""
    try:
        parsed = urlparse(str(url or ""))
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and parsed.hostname == expected_host
        and parsed.username is None
        and parsed.password is None
        and port in (None, 443)
    )


class _SameOriginHTTPSRedirectHandler(HTTPRedirectHandler):
    """Allow redirects only within one validated HTTPS origin."""

    def __init__(self, expected_host):
        super().__init__()
        self.expected_host = str(expected_host or "").lower()

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urljoin(req.full_url, newurl)
        if not _is_expected_https_url(target, self.expected_host):
            raise HTTPError(
                target, code,
                "Blocked redirect outside the expected HTTPS origin.",
                headers, fp
            )
        return super().redirect_request(req, fp, code, msg, headers, target)


# Preserve the established import name used by existing tests and callers.
_ICIMSRedirectHandler = _SameOriginHTTPSRedirectHandler


def _salary_text(item):
    if item.get("compensation_visible") is not True:
        return ""
    low = item.get("compensation_minimum")
    high = item.get("compensation_maximum")
    currency = str(item.get("compensation_currency") or "").strip()
    frequency = str(item.get("compensation_frequency") or "").strip()
    if low is None and high is None:
        return ""
    values = []
    for value in (low, high):
        if value is None:
            values.append("")
        else:
            try:
                values.append(f"{float(value):,.0f}")
            except (TypeError, ValueError, OverflowError):
                return ""
    if low is not None and high is not None:
        amount = values[0] if low == high else values[0] + "-" + values[1]
    else:
        amount = values[0] or values[1]
    suffix = " ".join(x for x in (currency, frequency) if x)
    return (amount + " " + suffix).strip()


def fetch_pinpoint(board, fetch_json, clean_html, normalize_date):
    """Read the tenant's public postings.json feed; hidden pay stays hidden."""
    tenant = str(board.get("token") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9-]+", tenant):
        raise ValueError("Invalid Pinpoint tenant identifier.")
    tenant = tenant.lower()
    expected_host = tenant + ".pinpointhq.com"
    endpoint = "https://" + expected_host + "/postings.json"
    opener = build_opener(_SameOriginHTTPSRedirectHandler(expected_host))
    payload = fetch_json(endpoint, opener=opener)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Pinpoint response did not contain a data list.")

    jobs = []
    seen = set()
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        posting_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        if not posting_id or not title or not url:
            continue
        if not _is_expected_https_url(url, expected_host):
            continue
        if posting_id in seen:
            continue
        seen.add(posting_id)

        location_data = item.get("location") or {}
        if isinstance(location_data, dict):
            location = str(location_data.get("name") or "").strip()
            if not location:
                location = ", ".join(
                    str(location_data.get(key) or "").strip()
                    for key in ("city", "province", "country")
                    if location_data.get(key)
                )
        else:
            location = str(location_data or "").strip()

        description_parts = []
        for key, header_key in (
            ("description", None),
            ("key_responsibilities", "key_responsibilities_header"),
            ("skills_knowledge_expertise", "skills_knowledge_expertise_header"),
            ("benefits", "benefits_header"),
        ):
            body = str(item.get(key) or "").strip()
            heading = str(item.get(header_key) or "").strip() if header_key else ""
            if heading:
                description_parts.append(heading)
            if body:
                description_parts.append(body)

        jobs.append({
            "title": title,
            "company": board["company"],
            "location": location,
            "salary": _salary_text(item),
            "employment_type": str(item.get("employment_type_text") or item.get("employment_type") or ""),
            "source": "Pinpoint: " + board["company"],
            "source_type": "Direct employer API",
            "url": url,
            "description": clean_html("\n\n".join(description_parts)),
            "posted_date": normalize_date(item.get("first_published_at") or item.get("published_at")),
        })
    return jobs


def _fetch_icims_page(url):
    expected_host = urlparse(url).hostname
    if not expected_host or not _is_expected_https_url(url, expected_host):
        raise ValueError("iCIMS page URL must use its expected HTTPS origin.")
    request = Request(url, headers={
        "User-Agent": "Midwest-HR-Job-Hunter/1.0",
        "Accept": "text/html",
    })
    opener = build_opener(_ICIMSRedirectHandler(expected_host))
    retryable = {408, 425, 429, 500, 502, 503, 504}
    for attempt in range(3):
        try:
            with opener.open(request, timeout=ICIMS_TIMEOUT_SECONDS) as response:
                if not _is_expected_https_url(response.geturl(), expected_host):
                    raise ValueError("iCIMS response redirected outside the expected HTTPS origin.")
                content_type = str(response.headers.get("Content-Type") or "").lower()
                raw = response.read(MAX_ICIMS_RESPONSE_BYTES + 1)
            if len(raw) > MAX_ICIMS_RESPONSE_BYTES:
                raise ValueError("iCIMS response exceeded the 5 MB safety limit.")
            if "html" not in content_type:
                raise ValueError("iCIMS listing response was not HTML.")
            return raw.decode("utf-8", errors="replace")
        except HTTPError as exc:
            if exc.code not in retryable or attempt == 2:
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
                        delay = max(0.0, (retry_date - datetime.now(timezone.utc)).total_seconds())
                    except (TypeError, ValueError, OverflowError):
                        pass
            exc.close()
            time.sleep(min(delay, 15.0))
        except (URLError, TimeoutError, ConnectionError, OSError):
            if attempt == 2:
                raise
            time.sleep(min(0.75 * (2 ** attempt), 8.0))
    raise RuntimeError("iCIMS request exhausted its retry attempts.")

def _icims_date(value, normalize_date):
    value = str(value or "").strip()
    if not value:
        return ""
    for fmt in ("%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return normalize_date(value)


def fetch_icims(board, clean_html, normalize_date, first_page_only=False):
    """Read public iCIMS listing pages only; optionally verify page zero only."""
    base = str(board.get("base_url") or board.get("token") or "").strip().rstrip("/")
    if not base.startswith("https://"):
        base = "https://" + base
    parsed = urlparse(base)
    try:
        base_port = parsed.port
    except ValueError:
        base_port = -1
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(".icims.com")
        or parsed.username is not None
        or parsed.password is not None
        or base_port not in (None, 443)
    ):
        raise ValueError("iCIMS base_url must be a credential-free HTTPS *.icims.com origin.")
    base = "https://" + parsed.hostname

    company_filter = str(board.get("company_filter") or "").strip()
    if company_filter and not re.fullmatch(r"[-A-Za-z0-9_]+", company_filter):
        raise ValueError("iCIMS company_filter contains unsupported characters.")

    jobs = []
    seen = set()
    for page in range(MAX_ICIMS_PAGES):
        params = {"ss": "1", "pr": page, "in_iframe": "1"}
        if company_filter:
            params["hashed"] = company_filter
        page_url = base + "/jobs/search?" + urlencode(params)
        document = _fetch_icims_page(page_url)
        cards = re.findall(
            r'<li\b[^>]*class=["\'][^"\']*iCIMS_JobCardItem[^"\']*["\'][^>]*>(.*?)</li>',
            document, flags=re.I | re.S
        )
        page_new = 0
        for card in cards:
            anchor = re.search(
                r'<a\b[^>]*href=["\']([^"\']*/jobs/(\d+)/[^"\']*/job[^"\']*)["\'][^>]*>(.*?)</a>',
                card, flags=re.I | re.S
            )
            if not anchor:
                continue
            posting_id = anchor.group(2).strip()
            # Use rendered anchor text; the heading may wrap the anchor or sit inside it.
            title = _text(anchor.group(3))
            if not posting_id or not title or posting_id in seen:
                continue
            posting_url = urljoin(base, html.unescape(anchor.group(1)))
            if not _is_expected_https_url(posting_url, parsed.hostname):
                continue
            seen.add(posting_id)
            page_new += 1

            location_match = re.search(
                r'<span[^>]*class=["\'][^"\']*sr-only[^"\']*field-label[^"\']*["\'][^>]*>\s*Job Locations\s*</span>\s*<span[^>]*>(.*?)</span>',
                card, flags=re.I | re.S
            )
            location = _text(location_match.group(1)) if location_match else ""
            date_match = re.search(r'<span[^>]+title=["\'](\d{1,2}/\d{1,2}/\d{4}[^"\']*)["\']', card, flags=re.I)
            posted = _icims_date(date_match.group(1), normalize_date) if date_match else ""

            desc_match = re.search(
                r'<div[^>]*class=["\'][^"\']*description[^"\']*["\'][^>]*>(.*?)</div>',
                card, flags=re.I | re.S
            )
            description = clean_html(desc_match.group(1)) if desc_match else ""
            jobs.append({
                "title": title,
                "company": board["company"],
                "location": location,
                "salary": "",
                "employment_type": "",
                "source": "iCIMS: " + board["company"],
                "source_type": "Direct employer careers page",
                "url": posting_url,
                "description": description,
                "posted_date": posted,
            })

        if first_page_only or not cards or page_new == 0:
            return jobs

    raise ValueError(
        "iCIMS pagination reached the 20-page safety limit; refusing partial results."
    )
