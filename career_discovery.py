from html.parser import HTMLParser
from urllib.parse import quote_plus, urlparse
from urllib.request import Request, urlopen
import re

TIMEOUT = 8
MAX_BYTES = 800_000

BLOCKED = (
    "linkedin.com", "indeed.com", "glassdoor.com",
    "ziprecruiter.com", "monster.com", "facebook.com",
    "instagram.com", "youtube.com", "wikipedia.org"
)

CAREER_WORDS = (
    "career", "careers", "jobs", "job-search",
    "employment", "work-with-us", "join-our-team"
)

class ResultsParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.current = None
        self.capture = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "result__a" in attrs.get("class", ""):
            self.current = {"url": attrs.get("href", ""), "title": ""}
            self.capture = True

    def handle_data(self, data):
        if self.capture and self.current is not None:
            self.current["title"] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.capture:
            if self.current:
                self.results.append(self.current)
            self.current = None
            self.capture = False

def normalize(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())

def discover_career_page(company):
    query = quote_plus(f'"{company}" official careers jobs')
    url = "https://html.duckduckgo.com/html/?q=" + query
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CareerResearch/1.0)"
    })

    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raw = raw[:MAX_BYTES]

        parser = ResultsParser()
        parser.feed(raw.decode("utf-8", errors="replace"))

        company_key = normalize(company)
        company_tokens = [
            normalize(word) for word in company.split()
            if len(normalize(word)) >= 4
        ]

        candidates = []
        for item in parser.results:
            candidate = item["url"].strip()
            title = item["title"].strip()
            parsed = urlparse(candidate)

            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                continue

            host = parsed.hostname.lower()
            if any(host == blocked or host.endswith("." + blocked)
                   for blocked in BLOCKED):
                continue

            searchable = normalize(host + " " + title)
            matches = (
                company_key in searchable
                or (
                    company_tokens
                    and sum(token in searchable for token in company_tokens)
                    >= max(1, (len(company_tokens) + 1) // 2)
                )
            )
            if not matches:
                continue

            career_score = sum(word in candidate.lower() + " " + title.lower()
                               for word in CAREER_WORDS)
            candidates.append((career_score, candidate, title))

        candidates.sort(key=lambda item: item[0], reverse=True)

        if not candidates:
            return {
                "success": True,
                "found": False,
                "message": "No sufficiently relevant career-page result found."
            }

        score, candidate, title = candidates[0]
        return {
            "success": True,
            "found": True,
            "url": candidate,
            "title": title[:200],
            "message": "Search candidate found. Official ownership still requires verification."
        }

    except Exception as exc:
        return {
            "success": False,
            "found": False,
            "message": str(exc)[:250]
        }



def career_discovery_due(checked_at, retry_days=7):
    """Return True when a missing career page should be searched again."""
    from datetime import datetime, timedelta

    if not checked_at:
        return True

    try:
        checked = datetime.fromisoformat(
            str(checked_at).strip().replace("Z", "+00:00")
        )
        now = datetime.now(checked.tzinfo) if checked.tzinfo else datetime.now()
        return now - checked >= timedelta(days=retry_days)
    except (TypeError, ValueError, OverflowError):
        return True
