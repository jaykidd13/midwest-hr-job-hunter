from pathlib import Path
from datetime import datetime
import shutil
import sys

tpl = Path("templates/index.html")
css = Path("static/css/dashboard.css")
t, c = tpl.read_text(), css.read_text()

status_start = "{% if j.discovery_platform %}"
status_end = "{% endif %}\n{% if j.decision == 'reject' or j.eligibility_rank == 2 %}"
date_start = "<p><b>Date posted:</b>"
date_end = '{% if j.url %}<a href="{{j.url}}" target="_blank" rel="noopener">Original posting</a>{% endif %}'

checks = [
    (t.count(status_start) == 1, "listing status block"),
    (t.count(status_end) == 1, "eligibility boundary"),
    (t.count(date_start) == 1, "posting metadata block"),
    (t.count(date_end) == 1, "original posting link"),
    ("class=\"job-secondary-details\"" not in t, "not already installed"),
]
for ok, label in checks:
    print(("PASS: " if ok else "STOP: ") + label)

if not all(ok for ok, _ in checks):
    sys.exit("Preflight failed. No files changed.")

s1 = t.index(status_start)
e1 = t.index(status_end, s1)
status_block = t[s1:e1]
wrapped_status = (
    '<details class="job-secondary-details">'
    '<summary>Listing activity</summary>\n'
    + status_block +
    '</details>\n'
)
t = t[:s1] + wrapped_status + t[e1:]

s2 = t.index(date_start)
e2 = t.index(date_end, s2) + len(date_end)
posting_block = t[s2:e2]
wrapped_posting = (
    '<details class="job-secondary-details">'
    '<summary>Posting details</summary>\n'
    + posting_block +
    '</details>'
)
t = t[:s2] + wrapped_posting + t[e2:]

css_add = """
/* Compact job-card secondary information */
.job-secondary-details {
  margin:7px 0 2px;
  font-size:.88rem;
}
.job-secondary-details summary {
  display:inline-block;
  cursor:pointer;
  color:var(--muted, #667085);
  padding:4px 0;
  font-weight:600;
}
.job-secondary-details[open] {
  padding:7px 10px;
  border-radius:8px;
  background:var(--surface, #f5f6f8);
}
.job-secondary-details p,
.job-secondary-details .muted {
  margin:5px 0;
}
.job-secondary-details a {
  display:inline-block;
  margin:4px 0;
}
"""

backup = Path("backups") / ("compact_cards_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
shutil.copy2(tpl, backup / "index.html")
shutil.copy2(css, backup / "dashboard.css")

tpl.write_text(t)
if "Compact job-card secondary information" not in c:
    css.write_text(c + "\n" + css_add)

print("PASS: Listing activity is expandable.")
print("PASS: Posting details are expandable.")
print("PASS: Eligibility and application status remain visible.")
print("Backup:", backup)
