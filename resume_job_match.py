"""Evidence-based comparison of an HR job description with resume text.

No external services, LLM calls, ATS scores, or document modifications.
"""
import re


REQUIREMENTS = {
    "Employee relations": {
        "job": ("employee relations", "employee concerns", "employee complaints",
                "workplace investigations", "employee issues", "conflict resolution"),
        "strong": ("employee relations", "workplace investigations",
                   "investigations", "harassment", "misconduct",
                   "progressive discipline"),
        "related": ("manager coaching", "employee support", "grievance",
                    "workplace concerns"),
    },
    "Recruiting": {
        "job": (
            "recruiting", "recruitment", "talent acquisition",
            "candidate sourcing", "full-cycle recruiting",
            "source candidates", "screen candidates",
            "interview candidates", "candidate outreach",
            "candidate pipeline", "manage hiring requisitions",
        ),
        "strong": (
            "full-cycle recruiting", "75+ hires",
            "staffing-agency", "staffing agency",
        ),
        "related": (
            "candidate workflows", "candidate sourcing",
            "candidate screening", "candidate interviews",
            "recruiting coordination", "requisition management",
        ),
    },
    "Onboarding and offboarding": {
        "job": ("onboarding", "preboarding", "orientation",
                "offboarding", "new hire processing"),
        "strong": ("onboarding", "orientation", "pre-employment checks",
                   "offboarding", "hires and rehires"),
        "related": ("new hires", "employment status changes",
                    "personnel documentation"),
    },
    "Payroll administration": {
        "job": ("payroll processing", "process payroll", "payroll inputs",
                "payroll corrections", "payroll administration",
                "payroll processing experience", "timekeeping and payroll"),
        "strong": ("processed payroll", "processing payroll",
                   "payroll processing", "payroll administration"),
        "related": ("payroll continuity", "timecard audits", "wage updates",
                    "direct-deposit", "payroll", "benefit deductions"),
    },
    "HRIS and HR technology": {
        "job": ("hris", "human resources information system", "adp",
                "hr software", "applicant tracking system", "ats"),
        "strong": ("adp workforce now", "adp select", "paycor",
                   "applicantpro", "lever ats", "hris migration"),
        "related": ("hris", "applicant tracking", "personnel records"),
    },
    "Employee records and HR administration": {
        "job": (
            "employee records", "personnel records",
            "personnel documentation", "employment documents",
            "employee data",
        ),
        "strong": (
            "employee records", "personnel records",
            "personnel changes", "personnel documentation",
            "i-9", "e-verify",
        ),
        "related": (
            "documentation", "data integrity", "records",
            "employment status changes",
        ),
    },
    "Benefits administration": {
        "job": (
            "benefits administration", "benefits enrollment",
            "benefit changes", "employee benefits",
            "benefits support",
        ),
        "strong": (
            "benefits administration", "benefits enrollment",
            "benefit plan administration", "benefits eligibility",
            "employee benefits administration",
        ),
        "related": (
            "benefit deductions", "cobra notifications",
            "benefits communications", "benefits questions",
        ),
    },
    "Leave and accommodations": {
        "job": ("fmla", "ada", "leave management", "leave administration",
                "accommodation", "return-to-work"),
        "strong": ("fmla", "ada interactive process", "accommodation",
                   "return-to-work", "leave requests"),
        "related": ("leave", "certification follow-up"),
    },
    "Employment compliance": {
        "job": ("employment compliance", "employment law", "regulatory compliance",
                "i-9", "e-verify", "employment regulations"),
        "strong": ("employment compliance", "i-9", "e-verify",
                   "michigan employment compliance"),
        "related": ("audit-ready", "regulatory", "employment documentation"),
    },
    "Compensation": {
        "job": ("compensation analysis", "merit increases", "wage recommendations",
                "salary administration", "pay decisions"),
        "strong": ("compensation analysis", "merit", "wage recommendations",
                   "promotion decisions", "bill rates"),
        "related": ("wage updates", "pay", "compensation"),
    },
    "HR reporting and workforce analysis": {
        "job": ("hr reporting", "people reports", "workforce analytics",
                "headcount reporting", "turnover reporting", "hr metrics"),
        "strong": ("headcount", "turnover", "workforce findings",
                   "excel dashboards", "overtime reports", "requisition-aging"),
        "related": ("reports", "metrics", "data discrepancies"),
    },
    "Policies and process improvement": {
        "job": ("policy development", "policy administration",
                "standard operating procedures", "process improvement",
                "sop", "work instructions"),
        "strong": ("handbook policies", "policy development",
                   "established core hr processes"),
        "related": ("processes", "checklists", "documentation"),
    },
    "Workforce safety and OSHA": {
        "job": (
            "osha", "safety training", "safety compliance",
            "incident reporting", "safety recordkeeping",
            "workplace safety", "safety inspections",
        ),
        "strong": (
            "osha", "osha recordkeeping", "safety training",
            "incident reporting", "safety compliance",
            "workplace safety", "safety inspections",
        ),
        "related": (
            "incident documentation", "safety coordination",
            "workplace safety support", "safety procedures",
        ),
    },
    "Manufacturing and hourly workforce": {
        "job": ("manufacturing", "hourly employees", "hourly workforce",
                "factory", "production environment", "warehouse"),
        "strong": ("manufacturing", "hourly", "tier 1 automotive",
                   "800 associates", "automotive facility"),
        "related": ("staffing", "production", "shift"),
    },
    "Training and employee development": {
        "job": ("employee training", "training coordination",
                "employee development", "coaching", "training programs"),
        "strong": ("coached managers", "coaching",
                   "orientation"),
        "related": ("development", "employee support"),
    },
}


def _matches(text, terms):
    text = text.lower()
    return [
        term for term in terms
        if re.search(r"(?<!\w)" + re.escape(term.lower()) + r"(?!\w)", text)
    ]


def _sentences(text):
    return [
        part.strip(" \t•●▪◦-*")
        for part in re.split(r"(?<=[.!?])\s+|\n+", text)
        if part.strip(" \t•●▪◦-*")
    ]


def _evidence(text, terms, limit=4):
    found = []
    for sentence in _sentences(text):
        if _matches(sentence, terms) and sentence not in found:
            found.append(sentence)
        if len(found) >= limit:
            break
    return found



def _is_hr_role(job_title, job_description):
    """Identify genuine HR/recruiting roles without treating 'hr' as hours."""
    title = job_title if isinstance(job_title, str) else ""

    title_patterns = (
        r"\bhr\s+(?:generalist|specialist|coordinator|administrator|"
        r"assistant|manager|director|business partner|service delivery|"
        r"analyst|consultant|advisor|representative|operations)\b",
        r"\bhuman resources?\s+(?:generalist|specialist|coordinator|"
        r"administrator|assistant|manager|director|business partner|"
        r"analyst|consultant|advisor|representative|operations)\b",
        r"\bpeople operations?\s+(?:generalist|specialist|coordinator|"
        r"administrator|manager|director|partner|analyst)\b",
        r"\bpeople ops\s+(?:generalist|specialist|coordinator|"
        r"administrator|manager|director|partner|analyst)\b",
        r"\brecruiter\b",
        r"\brecruiting\s+(?:coordinator|specialist|manager|director|partner)\b",
        r"\btalent acquisition\s+(?:specialist|partner|manager|director|"
        r"coordinator|recruiter|lead)\b",
        r"\bemployee relations\s+(?:specialist|manager|director|partner|"
        r"representative)\b",
        r"\bhrbp\b",
        r"\bpeople\s+(?:and|&)\s+culture\s+(?:manager|specialist|partner|"
        r"director|coordinator)\b",
        r"\b(?:benefits|compensation|total rewards)\s+(?:specialist|analyst|"
        r"manager|administrator|coordinator|director)\b",
        r"\bhr ?is\s+(?:specialist|analyst|manager|administrator|"
        r"coordinator|director)\b",
    )

    if any(re.search(pattern, title, re.I) for pattern in title_patterns):
        return True

    boilerplate = re.compile(
        r"equal opportunity employer|"
        r"do not discriminate|"
        r"reasonable accommodations may be made|"
        r"qualified applicants with arrest|"
        r"fair chance initiative|"
        r"all qualified applicants will receive",
        re.I,
    )

    signals = (
        r"\bemployee relations\b|\bemployee complaints?\b|"
        r"\bworkplace investigations\b|\bgrievance handling\b|"
        r"\bprogressive discipline\b",

        r"\brecruiting\b|\brecruitment\b|\bcandidate sourcing\b|"
        r"\btalent acquisition\b|\brequisition management\b|"
        r"\bscreening candidates\b",

        r"\bonboarding\b|\boffboarding\b|\bnew hire orientation\b|"
        r"\bpre-employment checks\b|\bnew hire processing\b",

        r"\bemployee records\b|\bpersonnel records\b|"
        r"\bpersonnel administration\b|\bemployee lifecycle\b|"
        r"\bposition changes\b|\bemployment status changes\b|"
        r"\bhr administration\b|\bhuman resources administration\b",

        r"\bpayroll processing\b|\bpayroll administration\b|"
        r"\bpayroll inputs\b|\bpayroll corrections\b",

        r"\bbenefits administration\b|\bbenefits enrollment\b|"
        r"\bbenefit plan administration\b",

        r"\bfmla\b|\bada interactive process\b|"
        r"\bleave administration\b|\bleave management\b",

        r"\bhris\b|\bhuman resources information system\b",

        r"\bcompensation administration\b|\bsalary administration\b|"
        r"\bwage administration\b|\bjob evaluation\b",

        r"\bhr policies\b|\bemployee handbook\b|"
        r"\bhandbook policies\b|\bpolicy development\b",
    )

    description_sentences = [
        sentence for sentence in _sentences(job_description)
        if not boilerplate.search(sentence)
    ]
    substantive_text = "\n".join(description_sentences)

    distinct_categories = sum(
        bool(re.search(pattern, substantive_text, re.I))
        for pattern in signals
    )

    return distinct_categories >= 2



def _requirement_job_text(text, requirement):
    """Exclude collaboration-only recruiting references from Recruiting."""
    if requirement != "Recruiting":
        return text

    kept = []
    collaboration = re.compile(
        r"\b(?:work closely with|collaborate with|partner with|"
        r"coordinate with|liaise with)\s+(?:the\s+)?"
        r"(?:talent acquisition|recruiting team|recruitment team|recruitment)\b",
        re.I,
    )
    recruiting_duties = re.compile(
        r"\b(?:source(?:\s+and\s+screen)?\s+candidates|"
        r"screen candidates|conduct interviews|interview candidates|"
        r"manage (?:hiring )?requisitions|fill (?:positions|vacancies)|"
        r"candidate (?:outreach|pipeline)|full[- ]cycle recruiting|"
        r"hire candidates|hiring decisions)\b",
        re.I,
    )

    for sentence in _sentences(text):
        if collaboration.search(sentence) and not recruiting_duties.search(sentence):
            continue
        kept.append(sentence)

    return "\n".join(kept)



def _looks_truncated(text):
    """Detect clear abrupt endings without rejecting ordinary short descriptions."""
    text = text.strip()
    if len(text) < 200:
        return False

    if re.search(r"\b[A-Za-z]$", text):
        return True

    return bool(re.search(
        r"\b(?:at|in|of|for|with|and|or|to|the|a|an|by|from|on|as|"
        r"including|such)\s*[.!?]*$",
        text,
        re.I,
    ))


def compare_resume_to_job(resume_text, job_description, job_title=""):
    """Compare a resume to a job description and return traceable findings."""
    if not isinstance(resume_text, str) or not resume_text.strip():
        return {
            "status": "needs_attention",
            "reason": "No readable resume text is available.",
            "requirements": [],
            "limitations": ["No resume evidence was available."],
        }

    if not isinstance(job_description, str) or not job_description.strip():
        return {
            "status": "needs_attention",
            "reason": "No job description is available.",
            "requirements": [],
            "limitations": ["A complete job description is needed for comparison."],
        }

    combined_job = (job_title or "") + "\n" + job_description
    if not _is_hr_role(job_title, job_description):
        return {
            "status": "not_hr_role",
            "reason": "This posting does not appear to be an HR or recruiting role.",
            "requirements": [],
            "limitations": ["No HR application comparison was performed."],
        }

    if _looks_truncated(job_description):
        return {
            "status": "needs_attention",
            "job_title": job_title,
            "reason": (
                "The saved job description appears to be truncated. "
                "Retrieve the complete posting before relying on this comparison."
            ),
            "requirements": [],
            "limitations": [
                "The available job description appears incomplete.",
                "A complete posting is required for a reliable requirement comparison.",
            ],
        }

    results = []
    for name, rules in REQUIREMENTS.items():
        requirement_text = _requirement_job_text(combined_job, name)
        job_terms = _matches(requirement_text, rules["job"])
        if not job_terms:
            continue

        strong_terms = _matches(resume_text, rules["strong"])
        related_terms = _matches(resume_text, rules["related"])

        if strong_terms:
            status = "supported"
        elif related_terms:
            status = "partially_supported"
        else:
            status = "not_evidenced"

        results.append({
            "requirement": name,
            "status": status,
            "job_evidence": _evidence(requirement_text, job_terms),
            "resume_evidence": _evidence(
                resume_text, rules["strong"] + rules["related"]
            ),
            "matched_terms": strong_terms + related_terms,
        })

    counts = {
        status: sum(item["status"] == status for item in results)
        for status in ("supported", "partially_supported", "not_evidenced")
    }

    return {
        "status": "review" if results else "no_recognized_requirements",
        "job_title": job_title,
        "counts": counts,
        "requirements": results,
        "limitations": [
            "A phrase match does not independently verify the scope or quality of experience.",
            "Partially supported means related resume evidence exists, not that the full requirement is met.",
            "Not evidenced means the supplied resume does not establish the requirement. It does not prove the applicant lacks the experience.",
            "This is not an ATS score, hiring prediction, or substitute for reviewing the original posting.",
            "The comparison does not authorize adding unsupported claims to application documents.",
        ],
    }
