from pathlib import Path
from datetime import datetime
import shutil, sys

tpl = Path("templates/index.html")
js = Path("static/js/dashboard.js")
t, j = tpl.read_text(), js.read_text()

anchor = "{% for j in jobs %}"
if t.count(anchor) != 1:
    sys.exit("STOP: Job loop anchor missing or duplicated.")
if "application-status-filter" in t or "applicationStatusFilter" in j:
    sys.exit("STOP: Status filter already installed.")

control = """
<div class="status-filter-control">
  <label for="application-status-filter">Application status</label>
  <select id="application-status-filter">
    <option value="all">All statuses</option>
    <option value="Interested">Interested</option>
    <option value="Preparing Application">Preparing Application</option>
    <option value="Applied">Applied</option>
    <option value="Interviewing">Interviewing</option>
    <option value="Offer">Offer</option>
    <option value="Rejected">Rejected</option>
    <option value="Withdrawn">Withdrawn</option>
  </select>
  <span id="status-filter-count" aria-live="polite"></span>
</div>
"""
t = t.replace(anchor, control + anchor, 1)

handler = r"""

/* Client-side application status filter */
(function () {
  function initApplicationStatusFilter() {
    const filter = document.getElementById("application-status-filter");
    const count = document.getElementById("status-filter-count");
    if (!filter || !count) return;

    try {
      filter.value = localStorage.getItem("applicationStatusFilter") || "all";
    } catch (_) {}

    function apply() {
      const selected = filter.value;
      let shown = 0;
      let total = 0;

      document.querySelectorAll(".job").forEach(function (card) {
        total++;
        const selector = card.querySelector(".inline-status-form select");
        const status = selector ? selector.value : "Interested";
        const match = selected === "all" || status === selected;
        card.dataset.statusFilterHidden = match ? "0" : "1";
        card.hidden = !match;
        if (match) shown++;
      });

      count.textContent = shown + " of " + total + " shown";
      try {
        localStorage.setItem("applicationStatusFilter", selected);
      } catch (_) {}
    }

    filter.addEventListener("change", apply);
    document.querySelectorAll(".inline-status-form select").forEach(function (select) {
      select.addEventListener("change", apply);
    });
    apply();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initApplicationStatusFilter);
  } else {
    initApplicationStatusFilter();
  }
})();
"""
j += handler

css = Path("static/css/dashboard.css")
c = css.read_text()
style = """
/* Application status filter */
.status-filter-control {
  display:flex;
  align-items:center;
  flex-wrap:wrap;
  gap:8px;
  margin:10px 0 14px;
}
.status-filter-control select {
  max-width:100%;
  padding:7px 10px;
  border:1px solid var(--border, #ccc);
  border-radius:8px;
}
#status-filter-count {
  font-size:.82rem;
  opacity:.75;
}
"""

backup = Path("backups") / ("status_filter_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
for src, name in ((tpl, "index.html"), (js, "dashboard.js"), (css, "dashboard.css")):
    shutil.copy2(src, backup / name)

tpl.write_text(t)
js.write_text(j)
if "Application status filter" not in c:
    css.write_text(c + "\n" + style)

print("PASS: Application status filter installed.")
print("PASS: Existing job cards and records preserved.")
print("Backup:", backup)
