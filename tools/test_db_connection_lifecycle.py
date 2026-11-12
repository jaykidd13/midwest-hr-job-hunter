import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class DatabaseConnectionLifecycleTests(unittest.TestCase):

    def test_db_helper_commits_and_closes_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lifecycle.db"
            with patch.object(app_module, "DB", path):
                with app_module.db() as conn:
                    conn.execute("CREATE TABLE sample (value TEXT)")
                    conn.execute("INSERT INTO sample VALUES ('committed')")
                with self.assertRaises(sqlite3.ProgrammingError):
                    conn.execute("SELECT 1")

            verify = sqlite3.connect(path)
            try:
                result = verify.execute(
                    "SELECT value FROM sample"
                ).fetchone()
                self.assertEqual(result[0], "committed")
            finally:
                verify.close()

    def test_db_helper_rolls_back_and_closes_after_exception(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollback.db"
            setup = sqlite3.connect(path)
            try:
                setup.execute("CREATE TABLE sample (value TEXT)")
                setup.commit()
            finally:
                setup.close()

            with patch.object(app_module, "DB", path):
                with self.assertRaisesRegex(RuntimeError, "forced failure"):
                    with app_module.db() as conn:
                        conn.execute(
                            "INSERT INTO sample VALUES ('uncommitted')"
                        )
                        raise RuntimeError("forced failure")

                with self.assertRaises(sqlite3.ProgrammingError):
                    conn.execute("SELECT 1")

            verify = sqlite3.connect(path)
            try:
                count = verify.execute(
                    "SELECT COUNT(*) FROM sample"
                ).fetchone()[0]
                self.assertEqual(count, 0)
            finally:
                verify.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
