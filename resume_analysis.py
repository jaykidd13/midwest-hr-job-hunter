"""Deterministic, job-agnostic resume checks. No external services or LLM calls."""
import re

SECTION_ALIASES = {
    "summary": {"PROFESSIONAL SUMMARY", "SUMMARY", "PROFILE"},
    "experience": {"PROFESSIONAL EXPERIENCE", "WORK EXPERIENCE", "EXPERIENCE"},
    "education": {"EDUCATION", "EDUCATION & CERTIFICATION", "EDUCATION AND CERTIFICATION"},
    "skills": {"TECHNICAL SKILLS", "SKILLS", "CORE COMPETENCIES"},
    "certifications": {"CERTIFICATIONS", "CERTIFICATION"},
}

KEYWORD_GROUPS = {
    "Employee relations": ("employee relations", "workplace investigations", "investigations"),
    "Recruiting": ("recruiting", "full-cycle recruiting", "talent acquisition"),
    "HR operations": ("hr operations", "hr administration", "onboarding"),
    "HR systems": ("hris", "ats", "applicant tracking"),
    "Employment compliance": ("compliance", "employment law", "e-verify", "i-9"),
    "Leave and accommodations": ("fmla", "ada", "accommodation", "leave management"),
    "Compensation": ("compensation", "merit", "wage", "payroll"),
    "Benefits": ("benefits", "benefit administration"),
    "Performance management": ("performance improvement", "progressive discipline"),
    "Workforce analysis": ("workforce planning", "turnover", "headcount", "workforce metrics"),
    "Employee development": ("training", "development", "coaching"),
    "Labor relations": ("labor relations", "collective bargaining", "grievance"),
}

WEAK_PHRASES = (
    "responsible for",
    "assisted with",
    "helped with",
    "duties included",
    "worked on",
)


def analyze_resume_text(text):
    """Return evidence-based checks without predicting ATS scores or job fit."""
    if not isinstance(text, str) or not text.strip():
        return {
            "status": "needs_attention",
            "sections": {},
            "metrics": {"word_count": 0, "bullet_count": 0, "quantified_bullets": 0},
            "keyword_coverage": {},
            "findings": [{
                "severity": "error",
                "title": "No resume text available",
                "detail": "Upload a readable PDF or DOCX before running the audit.",
            }],
            "limitations": ["No document text was available to analyze."],
        }

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    upper_lines = {re.sub(r"\s+", " ", line.upper()).strip() for line in lines}
    sections = {
        key: any(alias in upper_lines for alias in aliases)
        for key, aliases in SECTION_ALIASES.items()
    }

    findings = []
    missing = [name for name, present in sections.items() if not present]
    if missing:
        findings.append({
            "severity": "review",
            "title": "Check section headings",
            "detail": "These common sections were not detected: " + ", ".join(missing) + ".",
        })

    # Detect repeated identity text in the opening lines without assuming a name format.
    opening = lines[:5]
    repeated_header = False
    for i, first in enumerate(opening):
        first_tokens = set(re.findall(r"[A-Z0-9]+", first.upper()))
        for second in opening[i + 1:]:
            second_tokens = set(re.findall(r"[A-Z0-9]+", second.upper()))
            shared = first_tokens & second_tokens
            if len(shared) >= 2 and len(shared) / max(1, min(len(first_tokens), len(second_tokens))) >= 0.6:
                repeated_header = True
                break
        if repeated_header:
            break
    if repeated_header:
        findings.append({
            "severity": "review",
            "title": "Possible repeated name or header",
            "detail": "The opening lines share substantial text. Check whether the name or headline is duplicated.",
        })

    # Flag volume claims for human verification, not automatic deletion.
    if re.search(
        r"\b\d[\d,]*\s+(?:employee|personnel)\s+"
        r"(?:record|records)\s+(?:changes|updates)\b",
        text,
        re.IGNORECASE,
    ):
        findings.append({
            "severity": "review",
            "title": "Verify employee-record volume metric",
            "detail": "A numerical employee-record changes/updates claim was detected. Confirm it is accurate and belongs in the resume.",
        })

    bullets = [
        line for line in lines
        if re.match(r"^(?:[•●▪◦*-]|\d+[.)])\s*", line)
    ]
    quantified = [
        line for line in bullets
        if re.search(r"(?:\d|%|\$)", line)
    ]
    weak_matches = [
        phrase for phrase in WEAK_PHRASES
        if phrase in text.lower()
    ]
    if weak_matches:
        findings.append({
            "severity": "review",
            "title": "Potentially weak phrasing",
            "detail": "Review these phrases where they appear: " + ", ".join(weak_matches) + ".",
        })

    keyword_coverage = {}
    lower_text = text.lower()
    for group, terms in KEYWORD_GROUPS.items():
        matched = [term for term in terms if term in lower_text]
        keyword_coverage[group] = {
            "present": bool(matched),
            "matched_terms": matched,
        }

    present_groups = sum(item["present"] for item in keyword_coverage.values())
    findings.append({
        "severity": "info",
        "title": "Quantified accomplishment check",
        "detail": f"{len(quantified)} of {len(bullets)} detected bullets contain a number, percentage, or dollar figure. This is an editing signal, not a target quota.",
    })

    return {
        "status": "review" if any(f["severity"] in {"error", "review"} for f in findings) else "ok",
        "sections": sections,
        "metrics": {
            "word_count": len(re.findall(r"\b[\w'-]+\b", text)),
            "bullet_count": len(bullets),
            "quantified_bullets": len(quantified),
            "keyword_groups_present": present_groups,
            "keyword_groups_total": len(keyword_coverage),
        },
        "keyword_coverage": keyword_coverage,
        "findings": findings,
        "limitations": [
            "Keyword presence does not prove experience or qualification.",
            "This audit does not predict ATS rankings or proprietary screening outcomes.",
            "Text extraction cannot reliably assess visual layout, columns, fonts, or page design.",
            "Job-specific keyword relevance requires comparison with an actual job description.",
        ],
    }
