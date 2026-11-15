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

DISCOVERY_ENGINE_VERSION = "CAREER_DISCOVERY_MULTI_QUERY_V2"


def discover_career_page(company):
    """Search several query formulations and rank likely employer career pages.

    Results remain unverified candidates. A search result is never promoted to
    an official employer page or active job feed without separate verification.
    """
    company = str(company or "").strip()
    if not company:
        return {
            "success": False,
            "found": False,
            "message": "Employer name is missing."
        }

    queries = (
        f'"{company}" official careers jobs',
        f'"{company}" careers employment jobs',
        f'"{company}" "join our team" careers',
    )
    company_key = normalize(company)
    company_tokens = [
        normalize(word) for word in company.split()
        if len(normalize(word)) >= 4
    ]
    candidates = {}
    errors = []

    for query_text in queries:
        url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query_text)
        request = Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; CareerResearch/2.0)"
        })

        try:
            with urlopen(request, timeout=TIMEOUT) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raw = raw[:MAX_BYTES]

            parser = ResultsParser()
            parser.feed(raw.decode("utf-8", errors="replace"))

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

                host_key = normalize(host)
                title_key = normalize(title)
                searchable = host_key + title_key
                matched_tokens = [
                    token for token in company_tokens if token in searchable
                ]
                enough_identity = (
                    company_key in searchable
                    or (
                        company_tokens
                        and len(matched_tokens)
                        >= max(1, (len(company_tokens) + 1) // 2)
                    )
                )
                if not enough_identity:
                    continue

                path_and_title = (parsed.path + " " + title).lower()
                career_hits = sum(
                    1 for word in CAREER_WORDS if word in path_and_title
                )
                host_hits = sum(1 for token in matched_tokens if token in host_key)
                title_hits = sum(1 for token in matched_tokens if token in title_key)
                score = career_hits * 2 + host_hits * 5 + title_hits * 2
                if company_key and company_key in host_key:
                    score += 8

                key = (host, parsed.path.rstrip("/").lower())
                previous = candidates.get(key)
                if previous is None or score > previous[0]:
                    candidates[key] = (score, candidate, title)

        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {str(exc)[:100]}")

        if candidates:
            best_score = max(item[0] for item in candidates.values())
            if best_score >= 8:
                break

    if not candidates:
        if errors and len(errors) == len(queries):
            return {
                "success": False,
                "found": False,
                "message": "Career search failed across all query variations: "
                           + " | ".join(errors[:3])[:250]
            }
        return {
            "success": True,
            "found": False,
            "message": "No sufficiently relevant career-page result found after "
                       + str(len(queries)) + " search variations."
        }

    score, candidate, title = max(
        candidates.values(), key=lambda item: (item[0], item[2].lower())
    )
    return {
        "success": True,
        "found": True,
        "url": candidate,
        "title": title[:200],
        "match_score": score,
        "search_variations": len(queries) if score < 8 else None,
        "message": (
            "Search candidate found and ranked by employer identity and career-page signals. "
            "Official ownership still requires verification."
        )
    }



def career_discovery_due(checked_at, retry_days=3):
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
