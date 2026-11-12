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

## Current project specification

- Read [PROJECT_OBJECTIVES.md](PROJECT_OBJECTIVES.md) for authoritative product goals, qualification rules, geography, discovery strategy, and roadmap.
- Read [CLAUDE.md](CLAUDE.md) for engineering and independent-audit instructions.
- `LLM_HANDOFF_2026-11-08.txt` is historical context, not the current source of truth. Its outdated requirements must not override the two documents above.
