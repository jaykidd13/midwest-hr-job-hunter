from pathlib import Path
from datetime import datetime
import shutil
import subprocess
import sys

app = Path("app.py")
tpl = Path("templates/index.html")
js = Path("static/js/dashboard.js")
css = Path("static/css/dashboard.css")

a = app.read_text()
t = tpl.read_text()
j = js.read_text() if js.exists() else ""
c = css.read_text() if css.exists() else ""

route_anchor = """    return redirect(f"/job/{job_id}")"""
card_anchor = '<span class="tag">Application: {{j.application_status or \'Interested\'}}</span>'
details_start = " {% if j.discovery_platform %}"
details_end = " {% if j.url %}<a href=\"{{j.url}}\" target=\"_blank\" rel=\"noopener\">Original posting</a>{% endif %}"

checks = {
    "application route": "def update_application_tracking(job_id):" in a,
    "application route return": route_anchor in a,
    "job card application label": card_anchor in t,
    "job card details start": details_start in t,
    "job card details end": details_end in t,
    "existing save JavaScript": "X-Requested-With" in j,
}
for name, ok in checks.items():
    print(("PASS: " if ok else "STOP: ") + name)
if not all(checks.values()):
    sys.exit("Preflight failed. No application files changed.")

# Add an AJAX-only status update branch. The existing detail-page route remains intact.
ajax_branch = """    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        with db() as c:
            cursor = c.execute(
                'UPDATE jobs SET application_status=? WHERE id=?',
                (status, job_id)
            )
            if cursor.rowcount == 0:
                return {'ok': False, 'error': 'Job not found.'}, 404
        return {'ok': True, 'status': status}

"""
route_pos = a.index(route_anchor, a.index("def update_application_tracking(job_id):"))
a = a[:route_pos] + ajax_branch + a[route_pos:]

# Replace the static application label with a live status selector.
status_control = """<form class="inline-status-form" method="post" action="/job/{{j.id}}/application">
  <label class="sr-only" for="application-status-{{j.id}}">Application status</label>
  <select id="application-status-{{j.id}}" name="application_status" aria-label="Application status">
    {% for status in ['Interested', 'Preparing Application', 'Applied', 'Interviewing', 'Offer', 'Rejected', 'Withdrawn'] %}
    <option value="{{status}}" {% if (j.application_status or 'Interested') == status %}selected{% endif %}>{{status}}</option>
    {% endfor %}
  </select>
  <span class="status-save-indicator" aria-live="polite"></span>
</form>"""
t = t.replace(card_anchor, status_control, 1)

# Collapse secondary listing metadata, keeping core job-fit information visible.
start = t.index(details_start, t.index('{% for j in jobs %}'))
end = t.index(details_end, start) + len(details_end)
block = t[start:end]
wrapped = """ <details class="job-more">
   <summary>More job details</summary>
""" + block + """
 </details>"""
t = t[:start] + wrapped + t[end:]

status_js = r"""
document.addEventListener('change', async function (event) {
  const select = event.target;
  if (!select.matches('.inline-status-form select[name="application_status"]')) return;

  const form = select.closest('form');
  const indicator = form.querySelector('.status-save-indicator');
  const previous = select.dataset.previous || select.value;
  select.disabled = true;
  indicator.textContent = 'Saving...';
  indicator.className = 'status-save-indicator saving';

  try {
    const response = await fetch(form.action, {
      method: 'POST',
      body: new FormData(form),
      headers: {'X-Requested-With': 'XMLHttpRequest'}
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || 'Save failed');

    select.dataset.previous = select.value;
    indicator.textContent = 'Saved';
    indicator.className = 'status-save-indicator saved';
    const tag = form.closest('.job')?.querySelector('.application-status-tag');
    if (tag) tag.textContent = 'Application: ' + result.status;
  } catch (error) {
    select.value = previous;
    indicator.textContent = 'Not saved';
    indicator.className = 'status-save-indicator error';
  } finally {
    select.disabled = false;
    window.setTimeout(() => { indicator.textContent = ''; }, 2500);
  }
});

document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('.inline-status-form select').forEach(select => {
    select.dataset.previous = select.value;
  });
});
"""

if "inline-status-form select[name=" not in j:
    j += "\n" + status_js

css_add = """
/* Inline application tracking and compact job cards */
.inline-status-form { display:inline-flex; align-items:center; gap:7px; margin:6px 0; }
.inline-status-form select { max-width:210px; padding:8px 10px; border:1px solid var(--border, #bbb); border-radius:8px; background:var(--surface, #fff); color:inherit; }
.status-save-indicator { font-size:.82rem; }
.status-save-indicator.saved { color:#16834a; }
.status-save-indicator.error { color:#b42318; }
.status-save-indicator.saving { opacity:.7; }
.job-more { margin:10px 0 4px; }
.job-more summary { cursor:pointer; font-weight:600; padding:7px 0; }
.job-more[open] { padding-bottom:5px; }
.sr-only { position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; border:0; }
@media(max-width:650px) {
  .inline-status-form { width:100%; }
  .inline-status-form select { width:100%; max-width:none; min-height:42px; }
}
"""
if "Inline application tracking and compact job cards" not in c:
    c += "\n" + css_add

# Validate the edited source before writing.
if "UPDATE jobs SET application_status=? WHERE id=?" not in a:
    sys.exit("AJAX route validation failed.")
if "inline-status-form" not in t or "<details class=\"job-more\">" not in t:
    sys.exit("Template validation failed.")
if "inline-status-form select[name=" not in j:
    sys.exit("JavaScript validation failed.")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = Path("backups") / ("inline_tracking_" + stamp)
backup.mkdir(parents=True, exist_ok=True)
for path in (app, tpl, js, css):
    if path.exists():
        shutil.copy2(path, backup / path.name)

app.write_text(a)
tpl.write_text(t)
js.parent.mkdir(parents=True, exist_ok=True)
css.parent.mkdir(parents=True, exist_ok=True)
js.write_text(j)
css.write_text(c)

print("Inline application tracking installed.")
print("Compact job details installed.")
print("Existing save-job behavior preserved.")
print("Backup:", backup)
