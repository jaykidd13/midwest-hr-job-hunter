from pathlib import Path
from datetime import datetime
import shutil, sys

tpl = Path("templates/index.html")
js = Path("static/js/dashboard.js")
t, j = tpl.read_text(), js.read_text()

anchor = "{% for j in jobs %}"
if t.count(anchor) != 1:
    sys.exit("STOP: Job loop anchor is missing or duplicated.")
if "hide-ineligible-control" in t or "hideIneligibleJobs" in j:
    sys.exit("STOP: Hide-ineligible control already installed.")

control = """
<div class="shortlist-visibility-control">
  <label>
    <input type="checkbox" id="hide-ineligible-control">
    Hide ineligible jobs on this page
  </label>
</div>
"""
t = t.replace(anchor, control + anchor, 1)

handler = r"""

/* Optional ineligible-job visibility filter */
(function () {
  function initIneligibleFilter() {
    const toggle = document.getElementById("hide-ineligible-control");
    if (!toggle) return;

    const key = "hideIneligibleJobs";
    try {
      toggle.checked = localStorage.getItem(key) === "1";
    } catch (_) {}

    function applyFilter() {
      const hide = toggle.checked;
      document.querySelectorAll(".job").forEach(function (card) {
        const ineligible = !!card.querySelector(".tag.bad");
        card.hidden = hide && ineligible;
      });
      try {
        localStorage.setItem(key, hide ? "1" : "0");
      } catch (_) {}
    }

    toggle.addEventListener("change", applyFilter);
    applyFilter();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initIneligibleFilter);
  } else {
    initIneligibleFilter();
  }
})();
"""
if "hideIneligibleJobs" not in j:
    j += handler

css = Path("static/css/dashboard.css")
c = css.read_text()
style = """
/* Shortlist visibility control */
.shortlist-visibility-control {
  display:flex;
  align-items:center;
  justify-content:flex-end;
  margin:8px 0 12px;
  font-size:.9rem;
}
.shortlist-visibility-control label {
  display:flex;
  align-items:center;
  gap:8px;
  cursor:pointer;
}
.job[hidden] { display:none !important; }
"""

backup = Path("backups") / ("hide_ineligible_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
for src, name in ((tpl, "index.html"), (js, "dashboard.js"), (css, "dashboard.css")):
    shutil.copy2(src, backup / name)

tpl.write_text(t)
js.write_text(j)
if "Shortlist visibility control" not in c:
    css.write_text(c + "\n" + style)

print("PASS: Ineligible-job toggle installed.")
print("PASS: Existing job records and saved states are untouched.")
print("PASS: Visibility preference persists in this browser.")
print("Backup:", backup)
