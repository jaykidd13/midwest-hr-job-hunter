import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AppImportSafetyTests(unittest.TestCase):
    def test_importing_app_does_not_open_database(self):
        code = """
import sqlite3
def forbidden_connect(*args, **kwargs):
    raise AssertionError("Database connection attempted during import")
sqlite3.connect = forbidden_connect
import app
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            result.returncode, 0,
            "App import unexpectedly accessed SQLite: " + result.stderr
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
