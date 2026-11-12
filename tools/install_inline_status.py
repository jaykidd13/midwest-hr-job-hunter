from pathlib import Path
from datetime import datetime
import shutil, sys

app, tpl = Path("app.py"), Path("templates/index.html")
js, css = Path("static/js/dashboard.js"), Path("static/css/dashboard.css")
a, t = app.read_text(), tpl.read_text()
j, c = js.read_text(), css.read_text()

old = """    return redirect(f"/job/{job_id}")"""
anchor = """<span class="tag">Application: {{j.application_status or 'Interested'}}</span>"""

if "def update_application_tracking(job_id):" not in a or old not in a:
    sys.exit("STOP: Application route anchor mismatch. Nothing changed.")
if anchor not in t:
    sys.exit("STOP: Job-card status anchor mismatch. Nothing changed.")
if "X-Requested-With" in a[a.index("def update_application_tracking(job_id):"):]:
    sys.exit("STOP: AJAX status route already exists. Nothing changed.")

branch = """    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        with db() as c:
            cursor = c.execute(
                'UPDATE jobs SET application_status=? WHERE id=?',
                (status, job_id)
            )
            if cursor.rowcount == 0:
                return {'ok': False, 'error': 'Job not found.'}, 404
        return {'ok': True, 'status': status}

"""
pos = a.index(old, a.index("def update_application_tracking(job_id):"))
a = a[:pos] + branch + a[pos:]

control = """<form class="inline-status-form" method="post" action="/job/{{j.id}}/application">
<select name="application_status" aria-label="Application status">
{% for status in ['Interested', 'Preparing Application', 'Applied', 'Interviewing', 'Offer', 'Rejected', 'Withdrawn'] %}
<option value="{{status}}" {% if (j.application_status or 'Interested') == status %}selected{% endif %}>{{status}}</option>
{% endfor %}
</select><span class="status-save-indicator" aria-live="polite"></span></form>"""
t = t.replace(anchor, control, 1)

j += """
document.addEventListener('change', async function(e) {
  const s = e.target;
  if (!s.matches('.inline-status-form select')) return;
  const f = s.closest('form'), msg = f.querySelector('.status-save-indicator');
  const old = s.dataset.previous || s.value;
  s.disabled = true; msg.textContent = 'Saving...';
  try {
    const r = await fetch(f.action, {
      method: 'POST', body: new FormData(f),
      headers: {'X-Requested-With': 'XMLHttpRequest'}
    });
    const d = await r.json();
    if (!r.ok || !d.ok) throw Error();
    s.dataset.previous = s.value;
    msg.textContent = 'Saved';
    msg.className = 'status-save-indicator saved';
  } catch (_) {
    s.value = old; msg.textContent = 'Not saved';
    msg.className = 'status-save-indicator error';
  } finally {
    s.disabled = false;
    setTimeout(() => { msg.textContent = ''; }, 2500);
  }
});
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.inline-status-form select').forEach(s => s.dataset.previous = s.value);
});
"""

c += """
.inline-status-form { display:inline-flex; align-items:center; gap:8px; margin:6px 0; }
.inline-status-form select { max-width:220px; min-height:40px; padding:8px; border-radius:8px; }
.status-save-indicator { font-size:.85rem; }
.status-save-indicator.saved { color:#16834a; }
.status-save-indicator.error { color:#b42318; }
@media(max-width:650px) {
 .inline-status-form, .inline-status-form select { width:100%; max-width:none; }
 .inline-status-form select { min-height:44px; }
}
"""

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = Path("backups") / ("inline_status_" + stamp)
backup.mkdir(parents=True, exist_ok=True)
for p in (app, tpl, js, css):
    shutil.copy2(p, backup / p.name)

app.write_text(a)
tpl.write_text(t)
js.write_text(j)
css.write_text(c)
print("Inline status control installed.")
print("Backup:", backup)
