"""Conservative duplicate detection for reposted job listings.

This module deliberately favors false negatives over false positives. It only
matches a repost when employer, normalized title, location, and substantive
description all agree. It never mutates stored application records.
"""
import re
from difflib import SequenceMatcher


_LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "plc", "llp", "lp"
}
_TITLE_ALIASES = {
    "human resources": "hr",
    "sr": "senior",
    "mgr": "manager",
    "spec": "specialist",
    "coord": "coordinator",
    "assoc": "associate",
}
_STATE_ALIASES = {
    "mi": "michigan",
    "oh": "ohio",
    "in": "indiana",
    "il": "illinois",
    "wi": "wisconsin",
    "pa": "pennsylvania",
    "ny": "new york",
    "ky": "kentucky",
}


def _words(value):
    return re.findall(r"[a-z0-9]+", str(value or "").casefold())


def normalize_company_name(value):
    words = _words(str(value or "").replace("&", " and "))
    while words and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def normalize_job_title(value):
    words = _words(value)
    text = " ".join(words)
    for alias, replacement in _TITLE_ALIASES.items():
        text = re.sub(r"\\b" + re.escape(alias) + r"\\b", replacement, text)
    return " ".join(text.split())


def normalize_job_location(value):
    words = _words(value)
    if len(words) >= 2 and words[-1] in _STATE_ALIASES:
        words[-1] = _STATE_ALIASES[words[-1]]
    return " ".join(words)


_DESCRIPTION_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "is", "it", "of", "on", "or", "our", "the", "to", "we",
    "will", "with", "you", "your"
}


def _description_tokens(value):
    return {
        word for word in _words(value)
        if len(word) > 2 and word not in _DESCRIPTION_STOP_WORDS
    }


def descriptions_match(left, right):
    left_text = " ".join(_words(left))
    right_text = " ".join(_words(right))
    left_tokens = _description_tokens(left)
    right_tokens = _description_tokens(right)

    # Short or generic descriptions are not reliable enough to merge.
    if len(left_tokens) < 15 or len(right_tokens) < 15:
        return False

    union = left_tokens | right_tokens
    overlap = len(left_tokens & right_tokens) / len(union) if union else 0.0
    sequence_ratio = SequenceMatcher(
        None, left_text, right_text, autojunk=False
    ).ratio()
    return overlap >= 0.88 or sequence_ratio >= 0.92


def is_reposted_job(incoming, existing_jobs):
    """Return True only for a high-confidence repost of an existing listing."""
    company = normalize_company_name(incoming.get("company"))
    title = normalize_job_title(incoming.get("title"))
    location = normalize_job_location(incoming.get("location"))
    description = incoming.get("description")

    if not all((company, title, location)) or not description:
        return False

    for existing in existing_jobs:
        if normalize_company_name(existing.get("company")) != company:
            continue
        if normalize_job_title(existing.get("title")) != title:
            continue
        if normalize_job_location(existing.get("location")) != location:
            continue
        if descriptions_match(description, existing.get("description")):
            return True
    return False
