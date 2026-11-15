import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOAD_APP = (
    "import importlib.util; "
    "spec=importlib.util.spec_from_file_location('hrjh_app_under_test', "
    "r'" + str(ROOT / "app.py") + "'); "
    "module=importlib.util.module_from_spec(spec); "
    "spec.loader.exec_module(module); "
    "print(module.app.secret_key)"
)


def read_app_secret(environment_value=None, use_environment=False):
    env = os.environ.copy()
    if use_environment:
        env["FLASK_SECRET_KEY"] = environment_value
    else:
        env.pop("FLASK_SECRET_KEY", None)
    result = subprocess.run(
        [sys.executable, "-c", LOAD_APP],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError("App import failed: " + result.stderr)
    return result.stdout.strip()


class FlaskSecretKeyConfigTests(unittest.TestCase):
    def test_environment_secret_key_is_used(self):
        expected = "test-configured-flask-secret"
        actual = read_app_secret(expected, use_environment=True)
        self.assertEqual(
            actual, expected,
            "FLASK_SECRET_KEY override was ignored",
        )

    def test_default_secret_is_not_the_placeholder(self):
        actual = read_app_secret()
        self.assertNotEqual(
            actual, "change-this-local-secret",
            "placeholder secret key is still configured",
        )

    def test_default_secret_is_random_between_processes(self):
        first = read_app_secret()
        second = read_app_secret()
        self.assertNotEqual(
            first, second,
            "default secret key is static across processes",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
