import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class ResumeDeleteSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.database = root / "isolated.db"
        self.storage = root / "private_resumes"
        self.storage.mkdir()

        old_testing = app_module.app.config.get("TESTING")
        old_propagate = app_module.app.config.get("PROPAGATE_EXCEPTIONS")
        self.addCleanup(
            app_module.app.config.update,
            TESTING=old_testing,
            PROPAGATE_EXCEPTIONS=old_propagate,
        )
        app_module.app.config.update(
            TESTING=True,
            PROPAGATE_EXCEPTIONS=False,
        )

        database_patch = patch.object(app_module, "DB", self.database)
        storage_patch = patch.object(app_module, "RESUME_STORAGE", self.storage)
        database_patch.start()
        storage_patch.start()
        self.addCleanup(database_patch.stop)
        self.addCleanup(storage_patch.stop)

        app_module.init_db()
        self.client = app_module.app.test_client()
        self.stored_name = "resume-test.docx"
        self.target = self.storage / self.stored_name
        self.target.write_bytes(b"private resume test payload")

        with app_module.db() as connection:
            cursor = connection.execute(
                """
                INSERT INTO resumes (
                    original_filename, stored_filename, display_name,
                    content_type, file_size_bytes, sha256, extracted_text,
                    parse_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "Resume Test.docx",
                    self.stored_name,
                    "Resume Test",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    self.target.stat().st_size,
                    "test-hash",
                    "Test resume text",
                    "parsed",
                ),
            )
            self.resume_id = cursor.lastrowid

    def record_exists(self):
        with app_module.db() as connection:
            return connection.execute(
                "SELECT 1 FROM resumes WHERE id=?",
                (self.resume_id,),
            ).fetchone() is not None

    def test_database_delete_failure_restores_staged_file(self):
        with app_module.db() as connection:
            connection.execute(
                """
                CREATE TRIGGER block_resume_delete
                BEFORE DELETE ON resumes
                BEGIN
                    SELECT RAISE(ABORT, 'forced delete failure');
                END
                """
            )

        response = self.client.post(
            f"/resumes/{self.resume_id}/delete",
            follow_redirects=False,
        )

        self.assertEqual(
            response.status_code,
            302,
            "DB_DELETE_FAILURE_MUST_RETURN_CONTROLLED_REDIRECT",
        )
        self.assertTrue(self.record_exists())
        self.assertTrue(self.target.is_file())
        self.assertEqual(list(self.storage.glob("*.deleting")), [])

    def test_staging_failure_preserves_database_record_and_file(self):
        original_rename = Path.rename

        def fail_staging(source, destination):
            if source == self.target and Path(destination).name.endswith(
                ".deleting"
            ):
                raise OSError("forced staging failure")
            return original_rename(source, destination)

        with patch.object(Path, "rename", new=fail_staging):
            response = self.client.post(
                f"/resumes/{self.resume_id}/delete",
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            self.record_exists(),
            "RENAME_FAILURE_MUST_PRESERVE_DB_RECORD",
        )
        self.assertTrue(self.target.is_file())

    def test_post_commit_unlink_failure_leaves_only_staged_private_file(self):
        original_unlink = Path.unlink

        def fail_staged_unlink(path, *args, **kwargs):
            if path.parent == self.storage and path.name.endswith(".deleting"):
                raise OSError("forced staged cleanup failure")
            return original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", new=fail_staged_unlink):
            response = self.client.post(
                f"/resumes/{self.resume_id}/delete",
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.record_exists())
        self.assertFalse(
            self.target.exists(),
            "ORIGINAL_RESUME_PATH_MUST_NOT_REMAIN_AFTER_COMMIT",
        )
        staged = list(self.storage.glob("*.deleting"))
        self.assertEqual(
            len(staged),
            1,
            "STAGED_FILE_RETAINED_FOR_CLEANUP",
        )
        self.assertTrue(staged[0].is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
