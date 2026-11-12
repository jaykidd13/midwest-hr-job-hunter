from pathlib import Path
from datetime import datetime
import re
import shutil
import subprocess
import sys

app = Path("app.py")
tpl = Path("templates/index.html")
js = Path("static/js/dashboard.js")
css = Path("static/css/dashboard.css")

a = app.read_text()
t = tpl.read_text()

saved_pattern = re.compile(
    r'<div class="filters">\s*<b>Saved jobs:</b>.*?</div>',
    re.S
)
saved_match = saved_pattern.search(t)

checks = {
    "saved-job route": "def toggle_saved_job(job_id):" in a,
    "saved-job redirect": "return redirect(url_for('index', saved='1'))" in a,
    "page-size setting": "page_size = 25" in a,
    "saved-jobs filter": saved_match is not None,
    "dashboard stats anchor": '<p class="muted">Qualification counts' in t,
    "search form": '<form class="search-form"' in t,
    "pagination": '<span>Page {{page}} of {{total_pages}}</span>' in t,
    "HTML head": "</head>" in t,
    "HTML body": "</body>" in t,
}
for name, ok in checks.items():
    print(("PASS: " if ok else "STOP: ") + name)
if not all(checks.values()):
    sys.exit("No application files changed. Installer preflight failed.")

route_old = """    if saved == '1':
        return redirect(url_for('index', saved='1'))

    return redirect(url_for('index'))"""

route_new = """    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return {'ok': True, 'saved': saved == '1', 'job_id': job_id}

    if saved == '1':
        return redirect(url_for('index', saved='1'))

    return redirect(url_for('index'))"""

if route_old not in a:
    sys.exit("STOP: Exact saved-job route return block not found. No files changed.")
a = a.replace(route_old, route_new, 1)

a = a.replace(
    "    page_size = 25",
    """    try:
        page_size = int(request.args.get('page_size', 20))
    except (TypeError, ValueError):
        page_size = 20
    if page_size not in {10, 20, 25, 50}:
        page_size = 20""",
    1
)

# Move the existing Saved Jobs controls below the dashboard statistics.
saved_block = saved_match.group(0)
t = t.replace(saved_block, "", 1)
anchor = '<p class="muted">Qualification counts'
t = t.replace(anchor, saved_block + "\n" + anchor, 1)

# Keep page size when searching.
search_start = t.index('<form class="search-form"')
search_end = t.index("</form>", search_start)
search_form = t[search_start:search_end]
if 'name="page_size"' not in search_form:
    search_form += """
  <label class="page-size-control">Jobs per page
    <select name="page_size" onchange="this.form.submit()">
      {% for n in [10, 20, 25, 50] %}
      <option value="{{n}}" {% if page_size == n %}selected{% endif %}>{{n}}</option>
      {% endfor %}
    </select>
  </label>
"""
    t = t[:search_start] + search_form + t[search_end:]

# Preserve page size through pagination and add nearby numbered page links.
t = t.replace("page=page - 1)", "page=page - 1, page_size=page_size)")
t = t.replace("page=page + 1)", "page=page + 1, page_size=page_size)")
t = t.replace(
    '<span>Page {{page}} of {{total_pages}}</span>',
    """<span class="page-indicator">Page {{page}} of {{total_pages}}</span>
 {% for p in range([1, page - 2]|max, [total_pages, page + 2]|min + 1) %}
   {% if p == page %}<span class="page-current">{{p}}</span>
   {% else %}<a href="{{url_for('index', decision=selected or None, application=selected_application or None, q=search_query or None, lifecycle=selected_lifecycle, saved=saved_filter or None, page=p, page_size=page_size)}}">{{p}}</a>{% endif %}
 {% endfor %}"""
)

# Add page size to the search form as a hidden value only if not already present.
# The visible selector above supplies the value when the form is submitted.

css_text = """
/* Dashboard usability improvements */
.page-size-control { display:inline-flex; align-items:center; gap:8px; margin:8px 10px; }
.page-size-control select { padding:9px; border:1px solid var(--border, #bbb); border-radius:8px; }
.pagination { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin:18px 0; }
.pagination a, .pagination .page-current { display:inline-block; padding:8px 12px; border:1px solid var(--border, #bbb); border-radius:8px; text-decoration:none; }
.pagination .page-current { font-weight:700; background:var(--surface-alt, #e9edf2); }
#saved-job-shortcut { scroll-margin-top:80px; }
.job form[action*="/save"] button { min-height:40px; }
@media(max-width:650px) {
  .stats { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .filters { display:flex; flex-wrap:wrap; gap:8px; }
  .search-form { display:flex; flex-wrap:wrap; gap:8px; }
  .search-form input[type="search"] { min-width:0; width:100%; }
  .pagination { gap:6px; }
  .pagination a, .pagination .page-current { padding:8px 10px; }
}
"""

js_text = r"""
document.addEventListener('submit', async function (event) {
  const form = event.target;
  if (!form.matches('form[action*="/save"]')) return;
  event.preventDefault();

  const button = form.querySelector('button[type="submit"], button:not([type])');
  const field = form.querySelector('input[name="saved"]');
  if (!button || !field) return;

  const oldText = button.textContent;
  button.disabled = true;
  button.textContent = 'Saving...';

  try {
    const response = await fetch(form.action, {
      method: 'POST',
      body: new FormData(form),
      headers: {'X-Requested-With': 'XMLHttpRequest'}
    });
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error('Save failed');

    field.value = result.saved ? '0' : '1';
    button.textContent = result.saved ? 'Remove from saved' : 'Save job';
    form.dataset.saved = result.saved ? '1' : '0';

    const shortcut = document.querySelector('#saved-job-shortcut');
    if (shortcut) {
      const count = shortcut.querySelector('[data-saved-count]');
      if (count) {
        const current = Number(count.textContent || 0);
        count.textContent = Math.max(0, current + (result.saved ? 1 : -1));
      }
    }
  } catch (error) {
    button.textContent = oldText;
    alert('The save action could not be completed. Please try again.');
  } finally {
    button.disabled = false;
  }
});
"""

# Add an ID and live count to the moved Saved Jobs shortcut.
t = t.replace('<b>Saved jobs:</b>', '<b>Saved jobs:</b>', 1)
t = re.sub(
    r'<div class="filters">\s*<b>Saved jobs:</b>',
    '<div class="filters" id="saved-job-shortcut"><b>Saved jobs:</b>',
    t,
    count=1
)
t = t.replace(
    'Saved ({{ saved_count }})',
    'Saved (<span data-saved-count>{{ saved_count }}</span>)',
    1
)

# Load the dashboard assets.
if "css/dashboard.css" not in t:
    t = t.replace(
        "</head>",
        '  <link rel="stylesheet" href="{{ url_for(\'static\', filename=\'css/dashboard.css\') }}">\n</head>',
        1
    )
if "js/dashboard.js" not in t:
    t = t.replace(
        "</body>",
        '  <script src="{{ url_for(\'static\', filename=\'js/dashboard.js\') }}" defer></script>\n</body>',
        1
    )

# Verify generated edits before creating backups or writing.
if "X-Requested-With" not in a or "page_size = int" not in a:
    sys.exit("STOP: app.py validation failed.")
if "saved-job-shortcut" not in t or "data-saved-count" not in t:
    sys.exit("STOP: Saved-jobs shortcut validation failed.")
if "page-current" not in t or "name=\"page_size\"" not in t:
    sys.exit("STOP: Pagination validation failed.")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = Path("backups") / ("dashboard_ux_" + stamp)
backup.mkdir(parents=True, exist_ok=True)
for path in (app, tpl):
    shutil.copy2(path, backup / path.name)

js.parent.mkdir(parents=True, exist_ok=True)
css.parent.mkdir(parents=True, exist_ok=True)
app.write_text(a)
tpl.write_text(t)
js.write_text(js_text.strip() + "\n")
css.write_text(css_text.strip() + "\n")

print("\nDashboard UX files installed.")
print("Backup:", backup)
