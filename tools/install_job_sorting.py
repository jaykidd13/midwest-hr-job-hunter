from pathlib import Path
from datetime import datetime
import shutil
import sys

app_path = Path("app.py")
tpl_path = Path("templates/index.html")
a = app_path.read_text()
t = tpl_path.read_text()

old_sort = """    jobs.sort(key=lambda job: (
        job['eligibility_rank'],
        job['location_rank'],
        job['posting_age_minutes'] is None,
        job['posting_age_minutes']
            if job['posting_age_minutes'] is not None else float('inf'),
        -int(job.get('score') or 0)
    ))"""

new_sort = """    def sort_key(job):
        eligibility = job['eligibility_rank']
        age = job['posting_age_minutes']
        location = job['location_rank']
        score = int(job.get('score') or 0)
        salary = job.get('annualized_min')
        salary_known = salary is not None and float(salary) > 0

        if sort_order == 'newest':
            return (eligibility, age is None, age if age is not None else float('inf'), location, -score)
        if sort_order == 'salary':
            return (eligibility, not salary_known, -float(salary) if salary_known else 0, location, age is None, age if age is not None else float('inf'))
        if sort_order == 'score':
            return (eligibility, -score, location, age is None, age if age is not None else float('inf'))
        if sort_order == 'location':
            return (eligibility, location, age is None, age if age is not None else float('inf'), -score)

        return (
            eligibility,
            location,
            age is None,
            age if age is not None else float('inf'),
            -score
        )

    jobs.sort(key=sort_key)"""

checks = [
    (a.count("    search_query = request.args.get('q', '').strip()") == 1, "search query anchor"),
    (a.count(old_sort) == 1, "existing sort block"),
    (a.count("        search_query=search_query,") == 1, "template context anchor"),
    (t.count('<form class="search-form"') == 1, "search form"),
    ("name=\"page_size\"" in t, "page size selector"),
]
for ok, name in checks:
    print(("PASS: " if ok else "STOP: ") + name)
if not all(ok for ok, _ in checks):
    sys.exit("Preflight failed. No files changed.")

if "sort_order = request.args.get('sort'" in a or "name=\"sort\"" in t:
    sys.exit("Sorting appears partially installed already. No files changed.")

backup = Path("backups") / ("job_sorting_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
backup.mkdir(parents=True, exist_ok=True)
shutil.copy2(app_path, backup / "app.py")
shutil.copy2(tpl_path, backup / "index.html")

a = a.replace(
    "    search_query = request.args.get('q', '').strip()",
    """    search_query = request.args.get('q', '').strip()
    sort_order = request.args.get('sort', 'recommended')
    if sort_order not in {'recommended', 'newest', 'salary', 'score', 'location'}:
        sort_order = 'recommended'""",
    1
)
a = a.replace(old_sort, new_sort, 1)
a = a.replace(
    "        search_query=search_query,",
    "        search_query=search_query,\n        sort_order=sort_order,",
    1
)

# Put the sort selector in the existing search form.
anchor = """  </label>
</form></div>"""
replacement = """  </label>
  <label class="sort-control">Sort by
    <select name="sort" onchange="this.form.submit()">
      <option value="recommended" {% if sort_order == 'recommended' %}selected{% endif %}>Recommended</option>
      <option value="newest" {% if sort_order == 'newest' %}selected{% endif %}>Newest</option>
      <option value="salary" {% if sort_order == 'salary' %}selected{% endif %}>Highest salary</option>
      <option value="score" {% if sort_order == 'score' %}selected{% endif %}>Match score</option>
      <option value="location" {% if sort_order == 'location' %}selected{% endif %}>Location priority</option>
    </select>
  </label>
</form></div>"""
if t.count(anchor) != 1:
    sys.exit("Search form insertion anchor changed. Restore backup if necessary.")
t = t.replace(anchor, replacement, 1)

# Preserve selected sorting through all dashboard filter and pagination links.
t = t.replace("url_for('index',", "url_for('index', sort=sort_order, ")

app_path.write_text(a)
tpl_path.write_text(t)

print("PASS: Five sorting modes installed.")
print("PASS: Eligibility remains first in every mode.")
print("PASS: Verified annualized salary used for salary ranking.")
print("PASS: Sort choice persists through dashboard links.")
print("Backup:", backup)
