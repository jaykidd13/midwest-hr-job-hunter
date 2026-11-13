from pathlib import Path
from datetime import datetime
import ast
import shutil
import subprocess
import sys

APP = Path("app.py")
TEMPLATE = Path("templates/index.html")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = Path("backups") / f"saved_jobs_{stamp}"
backup.mkdir(parents=True, exist_ok=True)

# Back up source files before changing anything.
shutil.copy2(APP, backup / "app.py")
shutil.copy2(TEMPLATE, backup / "index.html")

# Back up common database locations if present.
for folder in (Path("."), Path("instance")):
    if folder.exists():
        for path in folder.iterdir():
            if path.is_file() and path.suffix in (
                ".db", ".sqlite", ".sqlite3"
            ):
                shutil.copy2(path, backup / path.name)

app = APP.read_text()
template = TEMPLATE.read_text()


def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected one anchor, found {count}"
        )
    return source.replace(old, new, 1)


try:
    # 1. Add persistent saved-job database field.
    app = replace_once(
        app,
        "        for name, definition in [\n"
        "            ('posted_date', 'TEXT'),",
        "        for name, definition in [\n"
        "            ('is_saved', 'INTEGER NOT NULL DEFAULT 0'),\n"
        "            ('posted_date', 'TEXT'),",
        "Database migration"
    )

    # 2. Read and validate the saved filter.
    app = replace_once(
        app,
        "    search_query = request.args.get('q', '').strip()\n",
        "    saved_filter = request.args.get('saved', '')\n"
        "    if saved_filter not in {'', '1', '0'}:\n"
        "        saved_filter = ''\n\n"
        "    search_query = request.args.get('q', '').strip()\n",
        "Saved filter input"
    )

    # 3. Apply saved filter to dashboard results.
    app = replace_once(
        app,
        "        if application_filter:\n"
        "            rows = [\n",
        "        if saved_filter:\n"
        "            saved_value = int(saved_filter)\n"
        "            rows = [\n"
        "                row for row in rows\n"
        "                if row['is_saved'] == saved_value\n"
        "            ]\n\n"
        "        if application_filter:\n"
        "            rows = [\n",
        "Saved filter query"
    )

    # 4. Count all saved jobs, regardless of active filters.
    app = replace_once(
        app,
        "        application_counts = {\n",
        "        saved_count = c.execute(\n"
        "            'SELECT COUNT(*) FROM jobs WHERE is_saved=1'\n"
        "        ).fetchone()[0]\n\n"
        "        application_counts = {\n",
        "Saved job count"
    )

    # 5. Pass saved filter information to the template.
    app = replace_once(
        app,
        "        selected_lifecycle=lifecycle_filter,\n",
        "        selected_lifecycle=lifecycle_filter,\n"
        "        saved_filter=saved_filter,\n"
        "        saved_count=saved_count,\n",
        "Template variables"
    )

    # 6. Add save/remove endpoint.
    route_anchor = (
        "\n@app.route('/job/<int:job_id>')\n"
        "def detail(job_id):"
    )

    save_route = """
@app.route('/job/<int:job_id>/save', methods=['POST'])
def toggle_saved_job(job_id):
    saved = request.form.get('saved', '1').strip()

    if saved not in {'0', '1'}:
        return 'Invalid saved-job value.', 400

    with db() as c:
        c.execute(
            'UPDATE jobs SET is_saved=? WHERE id=?',
            (int(saved), job_id)
        )

        if c.rowcount == 0:
            return 'Job not found.', 404

    if saved == '1':
        return redirect(url_for('index', saved='1'))

    return redirect(url_for('index'))


@app.route('/job/<int:job_id>')
def detail(job_id):"""

    app = replace_once(
        app,
        route_anchor,
        "\n" + save_route,
        "Saved-job route"
    )

    # 7. Add saved-job filter to dashboard.
    template = replace_once(
        template,
        "</div>\n\n<h2>Job shortlist</h2>",
        "</div>\n\n"
        "<div class=\"filters\">\n"
        "<b>Saved jobs:</b>\n"
        "<a href=\"{{ url_for('index', decision=selected or None, "
        "application=selected_application or None, "
        "q=search_query or None, lifecycle=selected_lifecycle) }}\">"
        "All jobs</a>\n"
        "<a href=\"{{ url_for('index', decision=selected or None, "
        "application=selected_application or None, "
        "q=search_query or None, lifecycle=selected_lifecycle, "
        "saved='1') }}\">Saved ({{ saved_count }})</a>\n"
        "</div>\n\n"
        "<h2>Job shortlist</h2>",
        "Saved filter controls"
    )

    # 8. Preserve saved filter when searching.
    template = replace_once(
        template,
        '  <input type="hidden" name="lifecycle" '
        'value="{{selected_lifecycle}}">',
        '  <input type="hidden" name="lifecycle" '
        'value="{{selected_lifecycle}}">\n'
        '  {% if saved_filter %}'
        '<input type="hidden" name="saved" '
        'value="{{saved_filter}}">{% endif %}',
        "Search filter persistence"
    )

    # 9. Preserve saved filter across both pagination controls.
    previous = "lifecycle=selected_lifecycle, page=page - 1"
    following = "lifecycle=selected_lifecycle, page=page + 1"

    if template.count(previous) != 2:
        raise RuntimeError("Expected two previous-page links")

    if template.count(following) != 2:
        raise RuntimeError("Expected two next-page links")

    template = template.replace(
        previous,
        "lifecycle=selected_lifecycle, "
        "saved=saved_filter or None, page=page - 1"
    )

    template = template.replace(
        following,
        "lifecycle=selected_lifecycle, "
        "saved=saved_filter or None, page=page + 1"
    )

    # 10. Add save/remove button to each job card.
    template = replace_once(
        template,
        '{% if j.url %}<a href="{{j.url}}" target="_blank" '
        'rel="noopener">Original posting</a>{% endif %}',
        '{% if j.url %}<a href="{{j.url}}" target="_blank" '
        'rel="noopener">Original posting</a>{% endif %}\n'
        ' <form method="post" action="/job/{{j.id}}/save" '
        'style="display:inline-block;margin:10px 8px 0 0">\n'
        '   <input type="hidden" name="saved" '
        'value="{{ 0 if j.is_saved else 1 }}">\n'
        '   <button type="submit">'
        "{{ 'Remove from saved' if j.is_saved else 'Save job' }}"
        '</button>\n'
        ' </form>',
        "Job-card save button"
    )

    # Write only after every patch has passed its anchor check.
    APP.write_text(app)
    TEMPLATE.write_text(template)

    # Syntax validation.
    ast.parse(app)

    from jinja2 import Environment
    Environment(autoescape=True).from_string(template)

    print("PASS: Database migration added")
    print("PASS: Saved-job filter installed")
    print("PASS: Saved-job count installed")
    print("PASS: Save/remove route installed")
    print("PASS: Job-card controls installed")
    print("PASS: Search preserves saved filter")
    print("PASS: Pagination preserves saved filter")
    print("PASS: Python and Jinja syntax")

except Exception as exc:
    shutil.copy2(backup / "app.py", APP)
    shutil.copy2(backup / "index.html", TEMPLATE)

    print(f"\nINSTALLATION ABORTED: {exc}")
    print("Original source files restored.")
    print(f"Backup location: {backup}")
    sys.exit(1)


# Run the existing automated project audit.
print("\n=== KAIZEN PROJECT AUDIT ===")

result = subprocess.run(
    [sys.executable, "tools/kaizen_check.py"]
)

if result.returncode != 0:
    print("\nAUDIT FAILED.")
    print("Source backups are available at:", backup)
    print("Review the audit output before restarting Flask.")
    sys.exit(result.returncode)


print("\n=== SAVED-JOB FEATURE VALIDATION ===")

checks = {
    "Database migration": (
        "('is_saved', 'INTEGER NOT NULL DEFAULT 0')" in app
    ),
    "Saved filter": "saved_filter=saved_filter" in app,
    "Saved count": "saved_count=saved_count" in app,
    "Save route": "def toggle_saved_job(job_id):" in app,
    "Saved filter link": "Saved ({{ saved_count }})" in template,
    "Save button": "Save job" in template,
    "Remove button": "Remove from saved" in template,
    "Pagination persistence": (
        "saved=saved_filter or None" in template
    ),
}

for name, passed in checks.items():
    print(f"{'PASS' if passed else 'FAIL'}: {name}")

if not all(checks.values()):
    print("\nFeature validation failed.")
    sys.exit(1)

print("\nSAVED-JOB INSTALLATION PASSED.")
print("Backup:", backup)
print("Restart Flask to activate the database migration.")
