#!/usr/bin/env python3
"""One-time TASK 01 patch applier (disposable; lives on a scratch branch).

Run from the repository root. Fail-closed: every anchor must match exactly
once in its file, or nothing is written.
"""
import sys
from pathlib import Path

ROOT = Path.cwd()

APP = [
('flask import', '''from flask import Flask, render_template, request, redirect, url_for, flash
''', '''from flask import Flask, render_template, request, redirect, url_for, flash, g
'''),
('discovery import', '''from discovery import load_boards, scan_boards, is_relevant_job
''', '''from discovery import load_boards, scan_boards, is_relevant_job
from dashboard_queues import (
    ALL_QUEUE_KEYS, board_presence_label, calendar_age_days, classify_job,
    queue_definitions, queue_labels, reconcile_queue_with_stage,
)
'''),
('helpers before contract_estimates', '''def contract_estimates(job):
''', '''def _dashboard_now():
    # Single clock for dashboard classification; tests replace this hook.
    return _posting_now()


def dashboard_age_days(value, now):
    # Whole calendar days since the posting date, or None when unverifiable.
    posted = _parse_posting_datetime(value, now)
    if posted is None:
        return None
    return calendar_age_days(posted, now)


@app.url_defaults
def preserve_dashboard_queue(endpoint, values):
    # Carry the selected dashboard queue through existing dashboard links.
    if endpoint == 'index' and 'queue' not in values:
        queue = getattr(g, 'dashboard_queue', '')
        if queue:
            values['queue'] = queue


def contract_estimates(job):
'''),
('queue selection', '''    lifecycle_filter = request.args.get('lifecycle', 'active')
    if lifecycle_filter not in {'active', 'missing', 'inactive', 'stale', 'all'}:
        lifecycle_filter = 'active'
''', '''    lifecycle_filter = request.args.get('lifecycle', 'active')
    if lifecycle_filter not in {'active', 'missing', 'inactive', 'stale', 'all'}:
        lifecycle_filter = 'active'

    # No explicit queue and no classic filter: show the actionable shortlist.
    # Any classic filter keeps the previous listing behavior unchanged.
    requested_queue = request.args.get('queue', '')
    if requested_queue not in ALL_QUEUE_KEYS:
        requested_queue = ''
    classic_filters_requested = any(
        request.args.get(name)
        for name in ('lifecycle', 'decision', 'application', 'saved', 'q')
    )
    if requested_queue:
        selected_queue = requested_queue
    elif classic_filters_requested:
        selected_queue = ''
    else:
        selected_queue = 'actionable'
    selected_queue = reconcile_queue_with_stage(
        selected_queue, application_filter
    )
    g.dashboard_queue = selected_queue
    dashboard_now = _dashboard_now()
'''),
('classic lifecycle branch', '''        if lifecycle_filter == 'active':
            rows = [r for r in rows if r['is_active'] == 1]
        elif lifecycle_filter == 'missing':
''', '''        if selected_queue:
            # Queue views classify every record, listing state included.
            pass
        elif lifecycle_filter == 'active':
            rows = [r for r in rows if r['is_active'] == 1]
        elif lifecycle_filter == 'missing':
'''),
('all rows for counts', '''        saved_count = c.execute(
            'SELECT COUNT(*) FROM jobs WHERE is_saved=1'
        ).fetchone()[0]
''', '''        saved_count = c.execute(
            'SELECT COUNT(*) FROM jobs WHERE is_saved=1'
        ).fetchone()[0]
        classified_rows = c.execute('SELECT * FROM jobs').fetchall()
'''),
('queue counts', '''    # Eligibility first, then exact posting age, qualification, and location.
    jobs = []
''', '''    queue_counts = {key: 0 for key in ALL_QUEUE_KEYS}
    for record in classified_rows:
        record_fields = dict(record)
        record_placement = classify_job(
            record_fields, dashboard_now, dashboard_age_days,
            lambda item: location_priority(item)[1]
        )
        queue_counts[record_placement['queue']] += 1
        queue_counts['all'] += 1
        if record_fields.get('is_saved') == 1:
            queue_counts['saved'] += 1

    # Eligibility first, then exact posting age, qualification, and location.
    jobs = []
'''),
('per-job classification', '''        job['location_rank'], job['location_label'] = location_priority(job)
        job['posting_age_minutes'] = posting_age_minutes(
            job.get('posted_date')
        )
''', '''        job['location_rank'], job['location_label'] = location_priority(job)
        job['posting_age_minutes'] = posting_age_minutes(
            job.get('posted_date')
        )
        placement = classify_job(
            job, dashboard_now, dashboard_age_days,
            lambda item: item['location_label']
        )
        job['queue'] = placement['queue']
        job['queue_reason'] = placement['reason']
        job['board_presence'] = board_presence_label(job)
'''),
('queue filter', '''    if lifecycle_filter == 'stale':
        jobs = [
            job for job in jobs
''', '''    if selected_queue == 'saved':
        jobs = [job for job in jobs if job.get('is_saved') == 1]
    elif selected_queue and selected_queue != 'all':
        jobs = [job for job in jobs if job['queue'] == selected_queue]

    if not selected_queue and lifecycle_filter == 'stale':
        jobs = [
            job for job in jobs
'''),
('template context', '''        lifecycle_counts=lifecycle_counts,
        selected_lifecycle=lifecycle_filter,
''', '''        lifecycle_counts=lifecycle_counts,
        selected_lifecycle=None if selected_queue else lifecycle_filter,
        selected_queue=selected_queue,
        queue_counts=queue_counts,
        queue_definitions=queue_definitions(),
        queue_labels=queue_labels(),
'''),
]

STYLE = '''<style>
.shortlist-queues{display:flex;flex-wrap:wrap;gap:.5rem;margin:1rem 0 .5rem}
.queue-chip{display:inline-flex;align-items:center;gap:.4rem;padding:.4rem .75rem;border:1px solid #c9d1d9;border-radius:999px;text-decoration:none;color:inherit;font-size:.9rem}
.queue-chip strong{font-variant-numeric:tabular-nums}
.queue-chip.is-active{background:#1f4e79;border-color:#1f4e79;color:#fff}
.queue-description{margin:.25rem 0 1rem;color:#4a5568;font-size:.9rem}
.job-card-queue{display:flex;flex-wrap:wrap;gap:.35rem .75rem;align-items:center;margin:.5rem 0;font-size:.85rem}
.job-queue-badge{padding:.1rem .55rem;border-radius:999px;background:#e8eef5;font-weight:600}
.job-queue-badge.queue-actionable{background:#dff3e4;color:#1b5e20}
.job-queue-badge.queue-salary,.job-queue-badge.queue-review,.job-queue-badge.queue-unverified{background:#fff3cd;color:#7a5b00}
.job-queue-badge.queue-stale,.job-queue-badge.queue-inactive{background:#eceff1;color:#455a64}
.job-queue-badge.queue-rejected{background:#fde2e1;color:#8a1c14}
.job-board-presence{color:#5f6b7a;flex-basis:100%}
</style>
'''

TEMPLATE = [
('style block', '''</head>
<body id="top">''', STYLE + '''</head>
<body id="top">'''),
('queue nav and search form', '''<div class="dashboard-search-area"><form class="search-form" method="get" action="/">
  {% if selected %}<input type="hidden" name="decision" value="{{selected}}">{% endif %}
  <input type="hidden" name="lifecycle" value="{{selected_lifecycle}}">
''', '''<nav class="shortlist-queues" aria-label="Job queues">
  {% for q in queue_definitions %}
  <a class="queue-chip{% if selected_queue == q.key %} is-active{% endif %}" href="{{ url_for('index', queue=q.key, sort=sort_order, page_size=page_size) }}" data-queue="{{ q.key }}" data-count="{{ queue_counts[q.key] }}"{% if selected_queue == q.key %} aria-current="true"{% endif %}><span>{{ q.label }}</span><strong>{{ queue_counts[q.key] }}</strong></a>
  {% endfor %}
</nav>
{% if selected_queue %}
<p class="queue-description">{% for q in queue_definitions %}{% if q.key == selected_queue %}<b>{{ q.label }}:</b> {{ q.description }}{% endif %}{% endfor %}</p>
{% else %}
<p class="queue-description">Classic view of every active listing. Choose a queue above for the actionable shortlist.</p>
{% endif %}
<div class="dashboard-search-area"><form class="search-form" method="get" action="/">
  {% if selected %}<input type="hidden" name="decision" value="{{selected}}">{% endif %}
  {% if selected_lifecycle %}<input type="hidden" name="lifecycle" value="{{selected_lifecycle}}">{% endif %}
  {% if selected_queue %}<input type="hidden" name="queue" value="{{selected_queue}}">{% endif %}
'''),
('pipeline stage links', '''application=stage, q=search_query or None,''',
 '''application=stage, queue=(('tracked' if stage in ['Applied', 'Interviewing', 'Offer', 'Rejected', 'Withdrawn'] else 'all') if selected_queue else None), q=search_query or None,'''),
('all jobs link', '''lifecycle=selected_lifecycle, page_size=page_size) }}">All jobs</a>''',
 '''lifecycle=selected_lifecycle, queue=((selected_queue if selected_queue != 'saved' else 'all') or None), page_size=page_size) }}">All jobs</a>'''),
('saved link', '''lifecycle=selected_lifecycle, saved='1', page_size=page_size) }}">Saved (''',
 '''lifecycle=selected_lifecycle, queue=('saved' if selected_queue else None), saved='1', page_size=page_size) }}">Saved ('''),
('queue record count', '''<p class="muted">Ranked by eligibility, location preference, posting recency, then qualification score. Unverified information is flagged for review.</p>''',
 '''<p class="muted">Ranked by eligibility, location preference, posting recency, then qualification score. Unverified information is flagged for review.</p>
{% if selected_queue %}<p class="muted queue-record-count">{{ queue_labels[selected_queue] }}: {{ queue_counts[selected_queue] }} records{% if total_jobs != queue_counts[selected_queue] %}; {{ total_jobs }} match the current filters{% endif %}.</p>{% endif %}'''),
('card queue block', '''  <div class="job-card-main">
    <div class="job-card-compensation">''', '''  <div class="job-card-queue">
    <span class="job-queue-badge queue-{{ j.queue }}">{{ queue_labels[j.queue] }}</span>
    <span class="job-queue-reason">{{ j.queue_reason }}</span>
    <span class="job-board-presence">{{ j.board_presence }}</span>
  </div>

  <div class="job-card-main">
    <div class="job-card-compensation">'''),
('empty state', '''<p class="empty-job-state">No jobs match this filter. Import a CSV to build your shortlist.</p>''',
 '''{% if selected_queue == 'actionable' %}<p class="empty-job-state">No jobs currently meet every actionable check. Review the verification queues above, or open All records for history.</p>{% else %}<p class="empty-job-state">No jobs match this filter. Import a CSV to build your shortlist.</p>{% endif %}'''),
]

TEST_EDIT = [
('classic dashboard markup test uses all records', '''        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('<details class="dashboard-filter-panel">', page)''',
 '''        response = self.client.get("/?queue=all")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('<details class="dashboard-filter-panel">', page)'''),
]

PLAN = {
    "app.py": APP,
    "templates/index.html": TEMPLATE,
    "tools/test_dashboard_workflow_filters.py": TEST_EDIT,
}


def main():
    updated = {}
    for name, edits in PLAN.items():
        path = ROOT / name
        if not path.is_file():
            sys.exit(f"ABORT: {name} not found; run from the repository root. Nothing written.")
        text = path.read_text(encoding="utf-8")
        for label, old, new in edits:
            count = text.count(old)
            if count != 1:
                sys.exit(f"ABORT: anchor '{label}' in {name} matched {count} times (expected 1). Nothing written.")
            text = text.replace(old, new, 1)
        updated[name] = text
    for name, text in updated.items():
        (ROOT / name).write_text(text, encoding="utf-8")
        print(f"patched {name}")


if __name__ == "__main__":
    main()
