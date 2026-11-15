import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORTER = ROOT / "tools" / "import_private_data.py"
EXPORTER = ROOT / "tools" / "export_private_data.py"
STARTER = ROOT / "tools" / "codespaces_start.py"


class CodespacesPrivateDataTests(unittest.TestCase):
    def make_archive(self, root: Path, include_resume=True, unsafe=False):
        source = root / "source"
        (source / "private_resumes").mkdir(parents=True)
        database = source / "jobs.db"
        connection = sqlite3.connect(database)
        connection.executescript(
            """
            CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT);
            CREATE TABLE resumes (
                id INTEGER PRIMARY KEY,
                stored_filename TEXT NOT NULL
            );
            INSERT INTO jobs(title) VALUES ('private test record');
            """
        )
        connection.execute(
            "INSERT INTO resumes(stored_filename) VALUES (?)",
            ("resume-test.pdf",),
        )
        if include_resume:
            (source / "private_resumes" / "resume-test.pdf").write_bytes(b"test resume")
        connection.commit()
        connection.close()
        archive = root / "private-data.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(database, arcname="jobs.db")
            tar.add(source / "private_resumes", arcname="private_resumes")
            if unsafe:
                bad = root / "outside.txt"
                bad.write_text("not allowed", encoding="utf-8")
                tar.add(bad, arcname="../outside.txt")
        return archive

    def run_importer(self, archive, data_dir, *extra):
        env = os.environ.copy()
        env["APP_DATA_DIR"] = str(data_dir)
        return subprocess.run(
            [sys.executable, str(IMPORTER), str(archive), *extra],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=20,
        )

    def test_exporter_creates_consistent_private_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            resumes = project / "private_resumes"
            resumes.mkdir(parents=True)
            connection = sqlite3.connect(project / "jobs.db")
            connection.executescript(
                """
                CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT);
                CREATE TABLE resumes (
                    id INTEGER PRIMARY KEY,
                    stored_filename TEXT NOT NULL
                );
                INSERT INTO jobs(title) VALUES ('private test record');
                INSERT INTO resumes(stored_filename) VALUES ('resume-test.pdf');
                """
            )
            connection.commit()
            connection.close()
            (resumes / "resume-test.pdf").write_bytes(b"test resume")
            archive = root / "export.tar.gz"
            result = subprocess.run(
                [sys.executable, str(EXPORTER), "--project", str(project),
                 "--output", str(archive)],
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(archive.is_file())
            imported = self.run_importer(archive, root / "destination", "--dry-run")
            self.assertEqual(imported.returncode, 0, imported.stderr)

    def test_dry_run_validates_without_importing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = self.make_archive(root)
            destination = root / "data"
            result = self.run_importer(archive, destination, "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("integrity OK", result.stdout)
            self.assertFalse((destination / "jobs.db").exists())

    def test_imports_database_and_resume_then_removes_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = self.make_archive(root)
            destination = root / "data"
            result = self.run_importer(archive, destination, "--remove-source")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((destination / "jobs.db").is_file())
            self.assertEqual(
                (destination / "private_resumes" / "resume-test.pdf").read_bytes(),
                b"test resume",
            )
            self.assertFalse(archive.exists())
            connection = sqlite3.connect(destination / "jobs.db")
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            connection.close()

    def test_rejects_unsafe_archive_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = self.make_archive(root, unsafe=True)
            result = self.run_importer(archive, root / "data", "--dry-run")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unsafe path", result.stderr.lower())

    def test_rejects_resume_reference_without_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = self.make_archive(root, include_resume=False)
            result = self.run_importer(archive, root / "data", "--dry-run")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("resume referenced", result.stderr.lower())

    def test_startup_refuses_to_create_an_empty_database(self):
        with tempfile.TemporaryDirectory() as temp:
            env = os.environ.copy()
            env["APP_DATA_DIR"] = str(Path(temp) / "missing-data")
            result = subprocess.run(
                [sys.executable, str(STARTER)],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 2)
            self.assertFalse((Path(env["APP_DATA_DIR"]) / "jobs.db").exists())


if __name__ == "__main__":
    unittest.main()
