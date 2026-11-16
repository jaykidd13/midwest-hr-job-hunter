from html.parser import HTMLParser
from urllib.parse import parse_qsl, quote_plus, urlencode, urlparse, urlunparse
from urllib.request import Request, urlopen
from datetime import datetime, timedelta
import re

TIMEOUT = 8
MAX_BYTES = 800_000
DISCOVERY_ENGINE_VERSION = "CAREER_DISCOVERY_MULTI_QUERY_V3"
BLOCKED = (
    "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com",
    "monster.com", "facebook.com", "instagram.com", "youtube.com", "wikipedia.org"
)
CAREER_WORDS = (
    "career", "careers", "jobs", "job-search", "employment",
    "work-with-us", "join-our-team", "opportunities", "vacancies",
    "talent-acquisition"
)
COMPANY_STOP_WORDS = {
    "the", "and", "for", "inc", "llc", "ltd", "limited", "corporation",
    "corp", "company", "co", "group", "holdings", "holding", "international",
    "services"
}
TRACKING_PARAMETERS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source"}


class ResultsParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.current = None
        self.capture = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "result__a" in attrs.get("class", "").split():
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
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _blocked_host(host):
    host = (host or "").lower().rstrip(".")
    return any(host == blocked or host.endswith("." + blocked) for blocked in BLOCKED)


def _canonical_candidate_url(candidate):
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower().rstrip(".")
    port = parsed.port
    netloc = host if port in (None, 80, 443) else host + ":" + str(port)
    query = urlencode([
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMETERS and not key.lower().startswith("utm_")
    ])
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), netloc, path, "", query, ""))


def _candidate_score(company_key, company_tokens, candidate, title):
    parsed = urlparse(candidate)
    host_key = normalize(parsed.hostname or "")
    title_key = normalize(title)
    searchable = host_key + title_key
    matched = [token for token in company_tokens if token in searchable]
    identity_key = "".join(company_tokens) or company_key
    exact_identity = bool(identity_key and identity_key in searchable)
    required_matches = max(2, (len(company_tokens) * 2 + 2) // 3)
    enough_identity = exact_identity or (
        len(company_tokens) >= 2 and len(matched) >= required_matches
    )
    if not enough_identity:
        return None
    path_key = parsed.path.lower()
    path_hits = sum(1 for word in CAREER_WORDS if word in path_key)
    title_hits = sum(1 for word in CAREER_WORDS if word in title.lower())
    if path_hits + title_hits == 0:
        return None
    host_hits = sum(1 for token in matched if token in host_key)
    identity_title_hits = sum(1 for token in matched if token in title_key)
    score = path_hits * 6 + title_hits * 2 + host_hits * 3 + identity_title_hits * 2
    if exact_identity:
        score += 8
    return score


def discover_career_page(company):
    """Find and rank likely employer career pages without asserting ownership."""
    company = str(company or "").strip()
    if not company:
        return {"success": False, "found": False, "message": "Employer name is missing."}

    queries = (
        f'"{company}" official careers jobs',
        f'"{company}" careers employment jobs',
        f'"{company}" "join our team" careers',
    )
    company_key = normalize(company)
    company_tokens = [
        normalize(word) for word in re.findall(r"[A-Za-z0-9]+", company)
        if len(normalize(word)) >= 3 and normalize(word) not in COMPANY_STOP_WORDS
    ]
    candidates = {}
    errors = []
    results_seen = 0
    queries_attempted = 0

    for query_text in queries:
        query_url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query_text)
        request = Request(query_url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; CareerResearch/3.0)"
        })
        queries_attempted += 1
        try:
            with urlopen(request, timeout=TIMEOUT) as response:
                raw = response.read(MAX_BYTES + 1)
            raw = raw[:MAX_BYTES]
            parser = ResultsParser()
            parser.feed(raw.decode("utf-8", errors="replace"))

            for item in parser.results:
                results_seen += 1
                candidate = str(item.get("url", "")).strip()
                title = str(item.get("title", "")).strip()
                parsed = urlparse(candidate)
                if parsed.scheme.lower() != "https" or not parsed.hostname:
                    continue
                if parsed.username or parsed.password or _blocked_host(parsed.hostname):
                    continue
                score = _candidate_score(company_key, company_tokens, candidate, title)
                if score is None:
                    continue
                canonical = _canonical_candidate_url(candidate)
                previous = candidates.get(canonical)
                record = {
                    "score": score, "url": candidate, "title": title[:200],
                    "host": parsed.hostname.lower()
                }
                if previous is None or (score, len(title)) > (
                    previous["score"], len(previous["title"])
                ):
                    candidates[canonical] = record
        except Exception as exc:
            errors.append(type(exc).__name__ + ": " + str(exc)[:100])

    ranked = sorted(
        candidates.values(),
        key=lambda item: (item["score"], -len(item["url"]), item["host"], item["url"].lower()),
        reverse=True
    )
    if not ranked:
        if errors and len(errors) == len(queries):
            return {
                "success": False, "found": False,
                "search_variations": queries_attempted,
                "message": "Career search failed across all query variations: "
                           + " | ".join(errors[:3])[:250]
            }
        message = "No sufficiently relevant career-page result found after " + str(
            queries_attempted
        ) + " search variations."
        if errors:
            message += " Some searches failed; remaining searches completed."
        return {
            "success": True, "found": False,
            "search_variations": queries_attempted,
            "results_considered": results_seen, "message": message[:300]
        }

    best = ranked[0]
    message = (
        "Search candidate found and ranked by employer identity and career-page "
        "signals. Official ownership still requires verification."
    )
    if errors:
        message += " One or more search variations failed."
    return {
        "success": True, "found": True, "url": best["url"], "title": best["title"],
        "match_score": best["score"], "search_variations": queries_attempted,
        "candidate_count": len(ranked), "results_considered": results_seen,
        "message": message[:300]
    }


def career_discovery_due(checked_at, retry_days=7):
    """Return True when a missing career page should be searched again."""
    if not checked_at:
        return True
    try:
        checked = datetime.fromisoformat(str(checked_at).strip().replace("Z", "+00:00"))
        now = datetime.now(checked.tzinfo) if checked.tzinfo else datetime.now()
        return now - checked >= timedelta(days=retry_days)
    except (TypeError, ValueError, OverflowError):
        return True
