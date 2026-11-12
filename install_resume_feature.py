from pathlib import Path
from datetime import datetime
import shutil
import sys

root = Path.cwd()
app_path = root / "app.py"
index_path = root / "templates" / "index.html"
template_path = root / "templates" / "resumes.html"
requirements_path = root / "requirements.txt"
test_path = root / "tools" / "test_resume_upload.py"

files = [app_path, index_path, requirements_path]
originals = {p: p.read_text() for p in files}
original_template = template_path.read_text() if template_path.exists() else None
original_test = test_path.read_text() if test_path.exists() else None

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backups = {}

for path in files:
    backup = path.with_name(path.name + ".before_resume_feature_" + stamp)
    shutil.copy2(path, backup)
    backups[path] = backup

try:
    source = originals[app_path]

    required = [
        "import io\n",
        "from discovery import load_boards, scan_boards, is_relevant_job\n",
        "app.secret_key = 'change-this-local-secret'",
        "# Initialize the database only when launching the application directly.",
    ]
    if not all(x in source for x in required):
        raise RuntimeError("app.py does not match the inspected version.")

    if 'def resume_manager():' in source:
        raise RuntimeError("Resume routes already exist. Stopping.")

    source = source.replace(
        "import io\n",
        "import io\nimport hashlib\nimport os\nimport uuid\nimport zipfile\n",
        1,
    )
    source = source.replace(
        "from discovery import load_boards, scan_boards, is_relevant_job\n",
        "from discovery import load_boards, scan_boards, is_relevant_job\n"
        "from pypdf import PdfReader\n"
        "from docx import Document\n",
        1,
    )
    source = source.replace(
        "app.secret_key = 'change-this-local-secret'",
        "app.secret_key = 'change-this-local-secret'\n"
        "MAX_RESUME_BYTES = 10 * 1024 * 1024\n"
        "app.config['MAX_CONTENT_LENGTH'] = MAX_RESUME_BYTES + 65536",
        1,
    )

    routes = r'''

# ---------------------------------------------------------------------------
# Private resume library
# ---------------------------------------------------------------------------

def extract_resume_text(data, extension):
    """Validate and extract text from PDF or DOCX."""
    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF header.")
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")
        if len(reader.pages) > 100:
            raise ValueError("PDF exceeds the 100-page limit.")
        return "\n\n".join(
            page.extract_text() or "" for page in reader.pages
        ).strip()

    if extension == ".docx":
        stream = io.BytesIO(data)
        if not zipfile.is_zipfile(stream):
            raise ValueError("Invalid DOCX archive.")

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            total_size = sum(item.file_size for item in archive.infolist())
            if (
                "[Content_Types].xml" not in names
                or "word/document.xml" not in names
                or len(names) > 2000
                or total_size > 30 * 1024 * 1024
            ):
                raise ValueError("Invalid or oversized DOCX.")

        document = Document(io.BytesIO(data))
        parts = [
            paragraph.text for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]
        for table in document.tables:
            for row in table.rows:
                parts.append(
                    " | ".join(cell.text.strip() for cell in row.cells)
                )
        return "\n".join(parts).strip()

    raise ValueError("Only PDF and DOCX are supported.")


@app.route("/resumes", methods=["GET", "POST"])
def resume_manager():
    if request.method == "POST":
        uploaded = request.files.get("resume")

        if uploaded is None or not uploaded.filename:
            flash("Choose a PDF or DOCX resume.", "error")
            return redirect(url_for("resume_manager"))

        original = uploaded.filename.replace("\\", "/").split("/")[-1].strip()
        extension = Path(original).suffix.lower()

        if extension not in {".pdf", ".docx"}:
            flash("Unsupported file type. Upload PDF or DOCX.", "error")
            return redirect(url_for("resume_manager"))

        data = uploaded.stream.read(MAX_RESUME_BYTES + 1)

        if not data:
            flash("The selected file is empty.", "error")
            return redirect(url_for("resume_manager"))

        if len(data) > MAX_RESUME_BYTES:
            flash("Resume files must be 10 MB or smaller.", "error")
            return redirect(url_for("resume_manager"))

        try:
            extracted = extract_resume_text(data, extension)
        except Exception:
            flash(
                "The document could not be read. Check that it is a valid, "
                "unprotected PDF or DOCX file.",
                "error",
            )
            return redirect(url_for("resume_manager"))

        storage = Path(RESUME_STORAGE)
        storage.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(storage, 0o700)
        except OSError:
            pass

        stored_name = uuid.uuid4().hex + extension
        destination = storage / stored_name

        try:
            with destination.open("xb") as output:
                output.write(data)
            try:
                os.chmod(destination, 0o600)
            except OSError:
                pass

            with db() as c:
                is_first = (
                    c.execute("SELECT COUNT(*) FROM resumes").fetchone()[0] == 0
                )
                c.execute("""
                    INSERT INTO resumes (
                        original_filename, stored_filename, display_name,
                        content_type, file_size_bytes, sha256,
                        extracted_text, parse_status, is_master
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    original,
                    stored_name,
                    request.form.get("display_name", "").strip()
                    or Path(original).stem,
                    "application/pdf" if extension == ".pdf"
                    else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    len(data),
                    hashlib.sha256(data).hexdigest(),
                    extracted,
                    "parsed" if extracted else "no_text",
                    1 if is_first else 0,
                ))
        except Exception:
            destination.unlink(missing_ok=True)
            raise

        if extracted:
            flash("Resume uploaded and text extracted.", "success")
        else:
            flash(
                "Resume uploaded, but no selectable text was found. "
                "Scanned PDFs may require OCR.",
                "warning",
            )
        return redirect(url_for("resume_manager"))

    with db() as c:
        resumes = c.execute("""
            SELECT id, original_filename, display_name, file_size_bytes,
                   parse_status, is_master, created_at
            FROM resumes
            ORDER BY is_master DESC, created_at DESC, id DESC
        """).fetchall()

        selected_id = request.args.get("id", type=int)
        selected = None

        if selected_id:
            selected = c.execute(
                "SELECT * FROM resumes WHERE id=?", (selected_id,)
            ).fetchone()

        if selected is None and resumes:
            selected = c.execute("""
                SELECT * FROM resumes
                ORDER BY is_master DESC, created_at DESC, id DESC
                LIMIT 1
            """).fetchone()

    return render_template(
        "resumes.html",
        resumes=resumes,
        selected=selected,
    )


@app.route("/resumes/<int:resume_id>/master", methods=["POST"])
def set_master_resume(resume_id):
    with db() as c:
        exists = c.execute(
            "SELECT id FROM resumes WHERE id=?", (resume_id,)
        ).fetchone()

        if not exists:
            return "Resume not found.", 404

        c.execute("UPDATE resumes SET is_master=0")
        c.execute("""
            UPDATE resumes
            SET is_master=1, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
        """, (resume_id,))

    flash("Master resume updated.", "success")
    return redirect(url_for("resume_manager", id=resume_id))


@app.route("/resumes/<int:resume_id>/delete", methods=["POST"])
def delete_resume(resume_id):
    with db() as c:
        record = c.execute(
            "SELECT stored_filename FROM resumes WHERE id=?", (resume_id,)
        ).fetchone()

        if not record:
            return "Resume not found.", 404

        stored_name = record["stored_filename"]
        if stored_name != Path(stored_name).name:
            return "Invalid stored filename.", 400

        target = Path(RESUME_STORAGE) / stored_name
        c.execute("DELETE FROM resumes WHERE id=?", (resume_id,))

    try:
        target.unlink(missing_ok=True)
    except OSError:
        flash(
            "Resume record deleted, but its private file could not be removed.",
            "warning",
        )
        return redirect(url_for("resume_manager"))

    flash("Resume deleted.", "success")
    return redirect(url_for("resume_manager"))


@app.errorhandler(413)
def resume_upload_too_large(error):
    flash("The upload is too large. Maximum size is 10 MB.", "error")
    return redirect(url_for("resume_manager")), 413

'''

    source = source.replace(
        "# Initialize the database only when launching the application directly.",
        routes + "\n# Initialize the database only when launching the application directly.",
        1,
    )

    index = originals[index_path]
    nav_anchor = (
        '      <a href="/regional-employers" '
        'class="{% if request.path.startswith(\'/regional-employers\') %}active{% endif %}">'
        'Employer research</a>'
    )
    if nav_anchor not in index:
        raise RuntimeError("Dashboard navigation link was not found.")

    index = index.replace(
        nav_anchor,
        nav_anchor + '\n      <a href="/resumes" '
        'class="{% if request.path.startswith(\'/resumes\') %}active{% endif %}">'
        'Resume library</a>',
        1,
    )

    template = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Resume Library | Midwest HR Job Hunter</title>
<link rel="stylesheet" href="{{ url_for('static', filename='css/app.css') }}">
<style>
body{font:16px Arial,sans-serif;max-width:1050px;margin:22px auto;padding:0 14px;color:#222}
.panel,.resume-card{border:1px solid #ddd;border-radius:10px;padding:16px;margin:14px 0;background:#fff}
.layout{display:grid;grid-template-columns:minmax(250px,.8fr) minmax(300px,1.2fr);gap:16px}
label{display:block;margin:10px 0 5px;font-weight:bold}
input,button{padding:10px;max-width:100%}
button{cursor:pointer}
a{color:#145da0}
.muted{color:#666;font-size:14px}
.flash{padding:10px;border-radius:7px;background:#f1f1f1;margin:10px 0}
.resume-text{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f7f8;padding:14px;border-radius:8px;max-height:65vh;overflow:auto;font:14px/1.5 monospace}
.master{font-weight:bold;color:#176b37}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
@media(max-width:700px){.layout{grid-template-columns:1fr}}
</style>
</head>
<body>
<nav class="app-nav" aria-label="Main navigation">
<div class="app-nav-inner">
<a class="app-brand" href="/">Midwest HR Job Hunter</a>
<div class="app-nav-links">
<a href="/">Dashboard</a>
<a href="/regional-employers">Employer research</a>
<a href="/resumes" class="active">Resume library</a>
</div>
</div>
</nav>

<h1>Resume Library</h1>
<p class="muted">Resumes are stored locally in a private folder. They are not sent to an external service.</p>

{% with messages = get_flashed_messages(with_categories=true) %}
{% for category, message in messages %}
<div class="flash" role="status">{{ message }}</div>
{% endfor %}
{% endwith %}

<section class="panel">
<h2>Upload a resume</h2>
<form method="post" enctype="multipart/form-data">
<label for="resume">PDF or Word document (.docx), maximum 10 MB</label>
<input id="resume" name="resume" type="file" accept=".pdf,.docx" required>
<label for="display_name">Version name (optional)</label>
<input id="display_name" name="display_name" type="text" placeholder="Master resume, HR Generalist">
<button type="submit">Upload resume</button>
</form>
</section>

<div class="layout">
<section>
<h2>Saved resumes ({{ resumes|length }})</h2>
{% for item in resumes %}
<article class="resume-card">
<a href="{{ url_for('resume_manager', id=item.id) }}"><strong>{{ item.display_name or item.original_filename }}</strong></a>
{% if item.is_master %}<p class="master">Master resume</p>{% endif %}
<p class="muted">{{ item.original_filename }}</p>
<p class="muted">{{ '%.1f'|format((item.file_size_bytes or 0) / 1024) }} KB · {{ item.parse_status }}</p>
<div class="actions">
{% if not item.is_master %}
<form method="post" action="{{ url_for('set_master_resume', resume_id=item.id) }}">
<button type="submit">Set as master</button>
</form>
{% endif %}
<form method="post" action="{{ url_for('delete_resume', resume_id=item.id) }}"
onsubmit="return confirm('Permanently delete this resume and its private file?');">
<button type="submit">Delete</button>
</form>
</div>
</article>
{% else %}
<p>No resumes uploaded yet.</p>
{% endfor %}
</section>

<section>
<h2>Extracted text</h2>
{% if selected %}
<div class="panel">
<strong>{{ selected.display_name or selected.original_filename }}</strong>
{% if selected.is_master %}<span class="master"> · Master</span>{% endif %}
{% if selected.extracted_text %}
<pre class="resume-text">{{ selected.extracted_text }}</pre>
{% else %}
<p>No selectable text was extracted from this document.</p>
{% endif %}
</div>
{% else %}
<p>Upload a resume to view its extracted text here.</p>
{% endif %}
</section>
</div>
<p><a href="/">Return to dashboard</a></p>
</body>
</html>
'''

    requirements = originals[requirements_path].splitlines()
    for package in ("pypdf>=7,<8", "python-docx>=1.2,<2"):
        name = package.split(">=")[0].lower()
        if not any(line.split(">=")[0].lower() == name for line in requirements):
            requirements.append(package)

    test = r'''import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
import app as app_module


class ResumeUploadBehaviorTests(unittest.TestCase):
    def test_upload_preview_master_delete_and_invalid_type(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "isolated.db"
            storage = root / "private_resumes"

            old_testing = app_module.app.config.get("TESTING")
            app_module.app.config["TESTING"] = True

            try:
                with patch.object(app_module, "DB", database), \
                     patch.object(app_module, "RESUME_STORAGE", storage):

                    app_module.init_db()
                    client = app_module.app.test_client()

                    document = Document()
                    document.add_heading("Human Resources", level=1)
                    document.add_paragraph(
                        "Employee relations, recruiting, benefits administration."
                    )
                    buffer = io.BytesIO()
                    document.save(buffer)
                    payload = buffer.getvalue()

                    response = client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(payload), "HR Resume.docx")},
                        content_type="multipart/form-data",
                        follow_redirects=True,
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(b"Employee relations", response.data)

                    with sqlite3.connect(database) as connection:
                        row = connection.execute("""
                            SELECT id, stored_filename, extracted_text,
                                   parse_status, is_master, sha256
                            FROM resumes
                        """).fetchone()

                    self.assertIsNotNone(row)
                    resume_id, stored, extracted, status, master, digest = row
                    self.assertIn("Employee relations", extracted)
                    self.assertEqual(status, "parsed")
                    self.assertEqual(master, 1)
                    self.assertEqual(len(digest), 64)

                    private_file = storage / stored
                    self.assertTrue(private_file.is_file())
                    self.assertEqual(private_file.read_bytes(), payload)

                    invalid = client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(b"not a document"), "bad.exe")},
                        content_type="multipart/form-data",
                        follow_redirects=True,
                    )
                    self.assertEqual(invalid.status_code, 200)
                    self.assertIn(b"Unsupported file type", invalid.data)

                    second = Document()
                    second.add_paragraph("Second resume")
                    second_buffer = io.BytesIO()
                    second.save(second_buffer)

                    client.post(
                        "/resumes",
                        data={"resume": (io.BytesIO(second_buffer.getvalue()), "Second.docx")},
                        content_type="multipart/form-data",
                    )

                    with sqlite3.connect(database) as connection:
                        masters = connection.execute(
                            "SELECT COUNT(*) FROM resumes WHERE is_master=1"
                        ).fetchone()[0]
                        second_id = connection.execute(
                            "SELECT id FROM resumes WHERE original_filename='Second.docx'"
                        ).fetchone()[0]

                    self.assertEqual(masters, 1)

                    changed = client.post(
                        f"/resumes/{second_id}/master",
                        follow_redirects=True,
                    )
                    self.assertEqual(changed.status_code, 200)

                    with sqlite3.connect(database) as connection:
                        master_id = connection.execute(
                            "SELECT id FROM resumes WHERE is_master=1"
                        ).fetchone()[0]

                    self.assertEqual(master_id, second_id)

                    deleted = client.post(
                        f"/resumes/{resume_id}/delete",
                        follow_redirects=True,
                    )
                    self.assertEqual(deleted.status_code, 200)
                    self.assertFalse(private_file.exists())

                    with sqlite3.connect(database) as connection:
                        remaining = connection.execute(
                            "SELECT COUNT(*) FROM resumes"
                        ).fetchone()[0]

                    self.assertEqual(remaining, 1)
                    self.assertFalse((root / "jobs.db").exists())
            finally:
                app_module.app.config["TESTING"] = old_testing


if __name__ == "__main__":
    unittest.main(verbosity=2)
'''

    # Write the completed files.
    app_path.write_text(source)
    index_path.write_text(index)
    template_path.write_text(template)
    requirements_path.write_text("\n".join(requirements).rstrip() + "\n")
    test_path.write_text(test)

    print("PATCH CREATED")
    for path, backup in backups.items():
        print(f"Backup: {backup.name}")
    print("Created:", template_path)
    print("Created:", test_path)

except Exception:
    for path, content in originals.items():
        path.write_text(content)
    if original_template is None:
        template_path.unlink(missing_ok=True)
    else:
        template_path.write_text(original_template)
    if original_test is None:
        test_path.unlink(missing_ok=True)
    else:
        test_path.write_text(original_test)
    print("PATCH FAILED. Original files restored.")
    raise
