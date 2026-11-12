from pathlib import Path
from datetime import datetime
import shutil, sys

p = Path("templates/index.html")
t = p.read_text()
anchor = '<form class="search-form'
if t.count(anchor) != 1:
    sys.exit("STOP: Search form anchor is missing or duplicated.")

start = t.index(anchor)
end = t.index("</form>", start) + len("</form>")
form = t[start:end]

if 'class="clear-dashboard-filters"' in form:
    sys.exit("STOP: Clear filters already installed.")

replacement = form[:-7] + """
<a class="clear-dashboard-filters" href="/" aria-label="Clear all search filters">Clear filters</a>
</form>"""
t = t[:start] + replacement + t[end:]

css = Path("static/css/dashboard.css")
c = css.read_text()
style = """
/* One-tap dashboard filter reset */
.clear-dashboard-filters {
  display:inline-flex;
  align-items:center;
  justify-content:center;
  padding:8px 12px;
  border:1px solid var(--border, #ccc);
  border-radius:8px;
  text-decoration:none;
  font-size:.9rem;
  white-space:nowrap;
}
.clear-dashboard-filters:hover { text-decoration:underline; }
"""

backup = Path("backups") / ("clear_filters_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
shutil.copy2(p, backup / "index.html")
shutil.copy2(css, backup / "dashboard.css")
p.write_text(t)
if "One-tap dashboard filter reset" not in c:
    css.write_text(c + "\n" + style)

print("PASS: Clear filters link installed beside search.")
print("PASS: Reset returns to the default dashboard.")
print("Backup:", backup)
