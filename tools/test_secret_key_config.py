import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FlaskSecretKeyTests(unittest.TestCase):
    def run_app_import(self, environment):
        result = subprocess.run(
            [sys.executable, "-c", "import app; print(app.app.secret_key)"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    def test_environment_secret_key_is_used(self):
        environment = os.environ.copy()
        environment["FLASK_SECRET_KEY"] = "test-secret-from-environment"
        self.assertEqual(
            self.run_app_import(environment),
            "test-secret-from-environment",
        )

    def test_missing_secret_key_uses_random_ephemeral_value(self):
        environment = os.environ.copy()
        environment.pop("FLASK_SECRET_KEY", None)
        first = self.run_app_import(environment)
        second = self.run_app_import(environment)
        self.assertEqual(len(first), 64)
        self.assertNotEqual(first, second)
        self.assertNotIn("change-this-local-secret", first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
