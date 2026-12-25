"""Shared validation for externally sourced and imported job listings."""

import ipaddress
import re
from urllib.parse import urlparse


def normalized_listing_fields(job):
    """Return trimmed title and URL strings without mutating the input."""
    if not isinstance(job, dict):
        return "", ""
    return (
        str(job.get("title") or "").strip(),
        str(job.get("url") or "").strip(),
    )


def is_valid_http_url(value):
    """Accept only absolute HTTP(S) URLs with a usable hostname and port."""
    url = str(value or "").strip()
    if not url or "\\" in url:
        return False
    if any(ord(character) <= 32 or ord(character) == 127 for character in url):
        return False

    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        port = parsed.port
    except (TypeError, ValueError):
        return False

    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    if not parsed.netloc or not hostname:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if any(character.isspace() for character in hostname):
        return False
    if port is not None and not 1 <= port <= 65535:
        return False

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        try:
            ascii_hostname = hostname.encode("idna").decode("ascii")
        except UnicodeError:
            return False
        if len(ascii_hostname) > 253:
            return False
        labels = ascii_hostname.rstrip(".").split(".")
        if any(
            not label
            or len(label) > 63
            or not re.fullmatch(
                r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?",
                label,
            )
            for label in labels
        ):
            return False
    return True
