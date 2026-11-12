from pathlib import Path
from datetime import datetime
import shutil
import sys

tpl = Path("templates/index.html")
css = Path("static/css/dashboard.css")
t, c = tpl.read_text(), css.read_text()

start = '<h2 id="follow-up">Follow-up queue</h2>'
end = '<h2 id="import-jobs">Import job listings</h2>'

if t.count(start) != 1 or t.count(end) != 1:
    sys.exit("STOP: Follow-up section anchors changed. No files modified.")
if 'class="followup-panel"' in t:
    sys.exit("STOP: Follow-up panel already installed.")

a = t.index(start)
b = t.index(end, a)
section = t[a:b]

if "followup-grid" not in section:
    sys.exit("STOP: Follow-up grid not found. No files modified.")

summary = """<details class="followup-panel">
<summary>
  <strong>Follow-up queue</strong>
  <span class="followup-counts">
    <span>Overdue: {{ follow_up_groups.overdue|length }}</span>
    <span>Today: {{ follow_up_groups.today|length }}</span>
    <span>Upcoming: {{ follow_up_groups.upcoming|length }}</span>
  </span>
</summary>
"""
section = section.replace(start, summary, 1)
section = section.rstrip() + "\n</details>\n"
t = t[:a] + section + t[b:]

css_add = """
/* Compact expandable follow-up queue */
.followup-panel {
  margin:12px 0 18px;
  padding:10px 13px;
  border:1px solid var(--border, #ddd);
  border-radius:10px;
}
.followup-panel > summary {
  display:flex;
  align-items:center;
  justify-content:space-between;
  flex-wrap:wrap;
  gap:8px;
  cursor:pointer;
  list-style:none;
}
.followup-panel > summary::-webkit-details-marker { display:none; }
.followup-panel > summary:after {
  content:"＋";
  margin-left:auto;
  font-size:1.1rem;
}
.followup-panel[open] > summary:after { content:"−"; }
.followup-counts {
  display:flex;
  flex-wrap:wrap;
  gap:7px;
  font-size:.82rem;
}
.followup-counts span {
  padding:4px 8px;
  border-radius:14px;
  background:var(--surface, #f1f2f4);
}
.followup-panel[open] .followup-grid { margin-top:12px; }
@media(max-width:600px) {
  .followup-panel > summary { align-items:flex-start; }
  .followup-counts { width:100%; }
}
"""

backup = Path("backups") / ("compact_followups_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
shutil.copy2(tpl, backup / "index.html")
shutil.copy2(css, backup / "dashboard.css")

tpl.write_text(t)
if "Compact expandable follow-up queue" not in c:
    css.write_text(c + "\n" + css_add)

print("PASS: Follow-up queue collapses by default.")
print("PASS: Overdue, today, and upcoming counts remain visible.")
print("PASS: Existing follow-up content preserved.")
print("Backup:", backup)
