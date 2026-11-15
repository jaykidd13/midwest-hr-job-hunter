# Midwest HR Job Hunter (foundation build)

This is the first working foundation: a local Flask dashboard, CSV ingestion, duplicate prevention, compensation screening, and an initial HR qualification score. It does not scrape job boards or submit applications. Those require separate, permitted source integrations and an application workflow with safeguards.

## Run in Termux

```bash
pkg update -y
pkg install python -y
mkdir -p ~/Midwest-HR-Job-Hunter
# Copy the project files into that folder, then:
cd ~/Midwest-HR-Job-Hunter
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5055 on the phone.

## CSV columns
Required: `title,company,location,salary,description,url`
Optional: `employment_type,source`

A range overlapping $70,000 is flagged for review. An undisclosed salary is held for verification. A maximum below $70,000 is rejected. Hourly pay is compared with $33.65/hour (approximately $70,000 annually at 2,080 hours).

## Important
The initial scoring rules are transparent heuristics, not a validated hiring prediction model. Review the score and job description before applying. Never let the system invent answers about work authorization, credentials, dates, or experience.

## Expansion Intelligence

Open `/expansion-intelligence` from the application navigation to track company expansions, new facilities, acquisitions, production changes, project stages, and source-backed evidence. This is a separate discovery channel and does not create job listings. Its transparent priority score is a research heuristic, not a prediction that an HR vacancy exists.

The expansion dashboard includes a curated regional source directory, manual evidence capture, a bounded HTTPS source scanner, duplicate-aware candidate extraction, and a human review queue. A reviewed candidate can be prepared as a project record, with its original source link and extracted summary carried into the evidence record; the user must confirm the company and project details before saving. Scanning is user-triggered and candidate extraction never creates a job or expansion project automatically. A saved project can be explicitly handed to the regional employer research queue, where career-page and ATS discovery remain separate from job creation. See [regional source research](docs/EXPANSION_INTELLIGENCE_SOURCE_RESEARCH.md).

## Current project specification

- Read [PROJECT_OBJECTIVES.md](PROJECT_OBJECTIVES.md) for authoritative product goals, qualification rules, geography, discovery strategy, and roadmap.
- Read [CLAUDE.md](CLAUDE.md) for engineering and independent-audit instructions.
- `LLM_HANDOFF_2026-11-08.txt` is historical context, not the current source of truth. Its outdated requirements must not override the two documents above.
