# Midwest HR Job Hunter

A mobile-first Flask application for discovering, screening, saving, and tracking HR opportunities. It also keeps employer research, HR professional resources, and expansion intelligence in separate workflows. Job-board availability varies by source. Scanning is user-triggered; the application does not submit job applications automatically.

## Install on Android (Termux)

Install Git and Python, then clone the repository:

```bash
pkg update -y
pkg install git python -y
git clone https://github.com/jaykidd13/midwest-hr-job-hunter.git
cd midwest-hr-job-hunter
python -m pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5055** in the phone's browser. Keep the Termux session running while using the app.

## Update an existing installation safely

Stop the running app first. The default database is `jobs.db` in the repository directory; it contains saved jobs and application-tracking data. Back it up before updating:

```bash
cd ~/midwest-hr-job-hunter
cp jobs.db "$HOME/jobs.db.backup.$(date +%Y%m%d-%H%M%S)"
git pull --ff-only
python -m pip install -r requirements.txt
python app.py
```

If your database is stored elsewhere, back up that file instead. The application initializes and upgrades its SQLite schema at startup. Keep the backup until you have confirmed that saved jobs and tracking information are present after the update. Do not delete or replace `jobs.db` as part of an update.

To use a separate database intentionally, set `HR_JOB_HUNTER_DB_PATH` to its full path before starting the app.

## Job qualification

The qualification rules and geography are maintained in [PROJECT_OBJECTIVES.md](PROJECT_OBJECTIVES.md). The dashboard uses transparent screening heuristics; review the job description, compensation evidence, location, and requirements before deciding to apply. Missing information is not proof that a requirement is satisfied.

## CSV import

Required columns: `title,company,location,salary,description,url`

Optional columns: `employment_type,source`

## Separate research workflows

- **Employer research:** employer career pages and ATS discovery, separate from job listings.
- **HR resources:** associations, certifications, chapters, and professional development.
- **Expansion intelligence:** source-backed company growth and project signals. An expansion record is not a job listing and does not automatically create one.

Scans and candidate review are user-triggered. Verify source evidence before relying on it.

## Engineering and validation

- [Project objectives](PROJECT_OBJECTIVES.md) are the authoritative product requirements.
- [Engineering guidance](CLAUDE.md) defines safe implementation and review expectations.
- Automated tests use isolated temporary databases. Never point test runs at a personal `jobs.db`.


## Bounded live-source verification

The GitHub Actions workflow includes a deliberately bounded live-source smoke test for the Michigan quality feature branch. It requests one public Greenhouse board (HexArmor), exercises the Flask scan route, and verifies scan accounting in a temporary SQLite database. It does not read or write the local application database. The test is enabled for that feature PR so source transport and persistence are verified alongside the unit and browser suites.
