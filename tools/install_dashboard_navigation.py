from pathlib import Path
from datetime import datetime
import shutil, sys

tpl = Path("templates/index.html")
js = Path("static/js/dashboard.js")
css = Path("static/css/dashboard.css")

t, j, c = tpl.read_text(), js.read_text(), css.read_text()

required = [
    'id="saved-job-shortcut"',
    '<form class="search-form"',
    '<h2>Follow-up queue</h2>',
    '<h2>Import job listings</h2>',
    '<h2>Live employer discovery</h2>',
    '<h2>Job shortlist</h2>',
]
for anchor in required:
    ok = anchor in t
    print(("PASS: " if ok else "STOP: ") + anchor)
if not all(x in t for x in required):
    sys.exit("Preflight failed. No application files changed.")

# Extract the existing search form without changing its fields or behavior.
form_start = t.index('<form class="search-form"')
form_end = t.index("</form>", form_start) + len("</form>")
form = t[form_start:form_end]
t = t[:form_start] + t[form_end:]

# Place search directly after the Saved Jobs shortcut.
saved_start = t.index('<div class="filters" id="saved-job-shortcut">')
saved_end = t.index("</div>", saved_start) + len("</div>")
t = t[:saved_end] + '\n<div class="dashboard-search-area">' + form + '</div>\n' + t[saved_end:]

# Give the main areas stable navigation targets.
replacements = {
    "<body>": '<body id="top">',
    "<h2>Follow-up queue</h2>": '<h2 id="follow-up">Follow-up queue</h2>',
    "<h2>Import job listings</h2>": '<h2 id="import-jobs">Import job listings</h2>',
    "<h2>Live employer discovery</h2>": '<h2 id="employer-discovery">Live employer discovery</h2>',
    "<h2>Job shortlist</h2>": '<h2 id="job-shortlist">Job shortlist</h2>',
}
for old, new in replacements.items():
    t = t.replace(old, new, 1)

# Add compact dashboard navigation beneath Saved Jobs and search.
nav = """
<nav class="dashboard-quick-nav" aria-label="Dashboard sections">
  <a href="#job-shortlist">Job shortlist</a>
  <a href="#follow-up">Follow-ups</a>
  <a href="#employer-discovery">Employer discovery</a>
  <a href="#import-jobs">Import jobs</a>
</nav>
"""
search_close = '</div>\n'
search_area = t.index('<div class="dashboard-search-area">')
search_area_end = t.index('</div>', search_area) + len('</div>')
t = t[:search_area_end] + '\n' + nav + t[search_area_end:]

# Add a floating return-to-top link.
if 'class="back-to-top"' not in t:
    t = t.replace(
        "</body>",
        '<a class="back-to-top" href="#top" aria-label="Back to top">↑ Top</a>\n</body>',
        1
    )

css_add = """
/* Focused dashboard navigation */
html { scroll-behavior:smooth; scroll-padding-top:90px; }
.dashboard-search-area {
  position:sticky; top:0; z-index:20;
  padding:10px 0; margin:8px 0;
  background:var(--background, #fff);
  border-bottom:1px solid var(--border, #ddd);
}
.dashboard-search-area .search-form { margin:0; }
.dashboard-quick-nav {
  display:flex; flex-wrap:wrap; gap:8px;
  margin:10px 0 18px;
}
.dashboard-quick-nav a {
  display:inline-block; padding:8px 11px;
  border:1px solid var(--border, #bbb);
  border-radius:20px; text-decoration:none;
  font-size:.9rem;
}
.dashboard-quick-nav a:hover { text-decoration:underline; }
.back-to-top {
  position:fixed; right:16px; bottom:18px; z-index:50;
  padding:11px 15px; border-radius:24px;
  background:var(--surface, #26364a); color:white;
  text-decoration:none; box-shadow:0 3px 12px #0003;
}
@media(max-width:650px) {
  .dashboard-search-area { padding:8px 0; }
  .dashboard-quick-nav { gap:6px; }
  .dashboard-quick-nav a { padding:8px 10px; }
  .back-to-top { right:12px; bottom:14px; }
}
"""
if "Focused dashboard navigation" not in c:
    c += "\n" + css_add

# Verify that the search form exists exactly once and all navigation targets exist.
for target in ("job-shortlist", "follow-up", "employer-discovery", "import-jobs"):
    if f'id="{target}"' not in t:
        sys.exit(f"STOP: Missing navigation target {target}. No files changed.")
if t.count('<form class="search-form"') != 1:
    sys.exit("STOP: Search form count changed. No files changed.")
if 'class="back-to-top"' not in t:
    sys.exit("STOP: Back-to-top control missing.")

backup = Path("backups") / ("dashboard_navigation_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
for p in (tpl, js, css):
    shutil.copy2(p, backup / p.name)

tpl.write_text(t)
css.write_text(c)
print("PASS: Search moved below Saved Jobs.")
print("PASS: Search form preserved.")
print("PASS: Section navigation installed.")
print("PASS: Floating Back to Top installed.")
print("Backup:", backup)
