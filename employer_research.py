import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, parse_qs
from urllib.request import Request, urlopen

MAX_PAGE_BYTES = 1_500_000
TIMEOUT = 12

ATS_HOSTS = {
    "boards.greenhouse.io": "Greenhouse",
    "job-boards.greenhouse.io": "Greenhouse",
    "jobs.lever.co": "Lever",
    "jobs.eu.lever.co": "Lever",
    "jobs.ashbyhq.com": "Ashby",
    "careers.smartrecruiters.com": "SmartRecruiters",
    "careers-emcorgroup.icims.com": "iCIMS",
    "franklin-electric.pinpointhq.com": "Pinpoint",
    "do-it-best-careers.careerplug.com": "CareerPlug",
    "trelleborg-intranet.onecruiter.com": "OneRecruiter",
    "trelleborg.onecruiter.com": "OneRecruiter",
}

TOKENLESS_ATS = {"iCIMS", "Pinpoint", "CareerPlug", "OneRecruiter"}

class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        values = dict(attrs)
        href = values.get("href", "").strip()
        if href:
            self.links.append(href)

def _valid_https_url(url):
    parsed = urlparse(str(url or "").strip())
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        return False
    try:
        if parsed.port not in (None, 443):
            return False
    except ValueError:
        return False
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return False
    try:
        import ipaddress
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return True


def identify_ats(url):
    if not _valid_https_url(url):
        return None
    parsed = urlparse(str(url).strip())
    host = (parsed.hostname or "").rstrip(".").lower()

    query = parse_qs(parsed.query)
    path = parsed.path.lower()

    if host == "recruitingbypaycor.com" and path == "/career/careerhome.action":
        token = (query.get("clientId") or [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]+", token):
            return {"platform": "Paycor", "token": token, "url": url}

    if host == "workforcenow.adp.com" and path.endswith("/recruitment/recruitment.html"):
        token = (query.get("cid") or [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]+", token):
            return {"platform": "ADP Workforce Now", "token": token, "url": url}

    if host.endswith((".myworkdayjobs.com", ".myworkdaysite.com")):
        labels = host.split(".")
        prefix = labels[:-2]
        parts = [x for x in parsed.path.split("/") if x]
        tenant = data_center = site = locale = ""

        if len(prefix) >= 2 and re.fullmatch(r"wd\d+", prefix[-1], re.I):
            tenant = ".".join(prefix[:-1])
            data_center = prefix[-1].lower()
            if parts and re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", parts[0]):
                locale = parts.pop(0)
            if parts:
                site = parts[0]

        elif (
            host.endswith(".myworkdaysite.com")
            and len(prefix) == 1
            and re.fullmatch(r"wd\d+", prefix[0], re.I)
            and len(parts) >= 3
            and parts[0].lower() == "recruiting"
        ):
            data_center = prefix[0].lower()
            tenant, site = parts[1], parts[2]

        if (
            tenant and site
            and re.fullmatch(r"[A-Za-z0-9_-]+", tenant)
            and re.fullmatch(r"[A-Za-z0-9_-]+", site)
        ):
            return {
                "platform": "Workday",
                "token": tenant,
                "tenant": tenant,
                "data_center": data_center,
                "site": site,
                "locale": locale,
                "url": url,
            }

    platform = ATS_HOSTS.get(host)
    if not platform:
        return None

    # These portals identify the ATS, but their host/path does not expose a
    # stable employer board token. Keep token blank rather than inventing one.
    if platform in TOKENLESS_ATS:
        return {"platform": platform, "token": "", "url": url}

    parts = [p for p in parsed.path.split("/") if p]
    query = parse_qs(parsed.query)

    token = ""
    if platform == "Greenhouse":
        token = (query.get("for") or [""])[0] or (parts[0] if parts else "")
    elif platform == "SmartRecruiters":
        token = parts[0] if parts else ""
    else:
        token = parts[0] if parts else ""

    if not token or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        return None

    return {
        "platform": platform,
        "token": token,
        "url": url
    }

def research_career_page(career_url):
    result = {
        "success": False,
        "ats_found": False,
        "platform": "",
        "token": "",
        "tenant": "",
        "data_center": "",
        "site": "",
        "locale": "",
        "ats_url": "",
        "final_url": "",
        "message": ""
    }

    career_url = str(career_url or "").strip()
    parsed = urlparse(career_url)
    if not _valid_https_url(career_url):
        result["message"] = "Missing or unsafe HTTPS career-page URL."
        return result

    try:
        request = Request(
            career_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; EmployerResearch/1.0)"}
        )
        with urlopen(request, timeout=TIMEOUT) as response:
            final_url = response.geturl()
            if not _valid_https_url(final_url):
                result["message"] = "Career page redirected to an unsafe or non-HTTPS URL."
                return result
            content_type = response.headers.get("Content-Type", "").lower()
            if "html" not in content_type and content_type:
                result["message"] = "Career page did not return HTML."
                return result
            raw = response.read(MAX_PAGE_BYTES + 1)

        if len(raw) > MAX_PAGE_BYTES:
            raw = raw[:MAX_PAGE_BYTES]

        html = raw.decode("utf-8", errors="replace")
        result["success"] = True
        result["final_url"] = final_url

        candidates = []
        direct = identify_ats(final_url)
        if direct:
            candidates.append(direct)

        parser = LinkParser()
        parser.feed(html)

        for href in parser.links:
            absolute = urljoin(final_url, href)
            found = identify_ats(absolute)
            if found:
                candidates.append(found)

        # Also catch ATS URLs embedded in page scripts and structured data.
        for match in re.findall(
            r'https?://(?:boards\.greenhouse\.io|job-boards\.greenhouse\.io|'
            r'jobs(?:\.eu)?\.lever\.co|jobs\.ashbyhq\.com|'
            r'careers\.smartrecruiters\.com|'
            r'careers-emcorgroup\.icims\.com|'
            r'franklin-electric\.pinpointhq\.com|'
            r'do-it-best-careers\.careerplug\.com|'
            r'trelleborg-intranet\.onecruiter\.com|'
            r'trelleborg\.onecruiter\.com|'
            r'[A-Za-z0-9_-]+\.wd\d+\.myworkdayjobs\.com|'
            r'wd\d+\.myworkdaysite\.com)/[A-Za-z0-9_/?=&.%+-]+',
            html,
            flags=re.I
        ):
            found = identify_ats(match.rstrip(".,);'\""))
            if found:
                candidates.append(found)

        if candidates:
            # Prefer a real board URL with a valid token.
            chosen = candidates[0]
            result.update({
                "ats_found": True,
                "platform": chosen["platform"],
                "token": chosen["token"],
                "tenant": chosen.get("tenant", ""),
                "data_center": chosen.get("data_center", ""),
                "site": chosen.get("site", ""),
                "locale": chosen.get("locale", ""),
                "ats_url": chosen["url"],
                "message": "ATS board identified."
            })
        else:
            result["message"] = "Page inspected, but no supported ATS board link was found."

    except Exception as exc:
        result["message"] = f"{type(exc).__name__}: {str(exc)[:180]}"

    return result
