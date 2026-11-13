"""Real-browser smoke and responsive-layout checks for the Flask application."""

import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:5055"
PAGES = (
    "/",
    "/regional-employers",
    "/hr-resources",
    "/resumes",
)


def wait_for_server(process, timeout=30):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "Flask server exited before becoming ready. "
                f"Exit code: {process.returncode}"
            )
        try:
            with urllib.request.urlopen(BASE_URL, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError) as error:
            last_error = error
        time.sleep(0.25)
    raise RuntimeError(f"Flask server did not become ready: {last_error}")


def main():
    environment = os.environ.copy()
    environment["FLASK_SECRET_KEY"] = "browser-test-only-secret-key"
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "app.py")],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )

    failures = []
    try:
        wait_for_server(server)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                for viewport in (
                    {"name": "desktop", "width": 1365, "height": 900},
                    {"name": "mobile", "width": 390, "height": 844},
                ):
                    page = browser.new_page(
                        viewport={
                            "width": viewport["width"],
                            "height": viewport["height"],
                        }
                    )
                    page_errors = []
                    page.on("pageerror", lambda error: page_errors.append(str(error)))

                    for path in PAGES:
                        response = page.goto(
                            BASE_URL + path,
                            wait_until="networkidle",
                            timeout=30000,
                        )
                        if response is None or response.status != 200:
                            status = response.status if response else "no response"
                            failures.append(
                                f"{viewport['name']} {path}: HTTP {status}"
                            )
                            continue

                        if not page.locator("body").inner_text().strip():
                            failures.append(
                                f"{viewport['name']} {path}: empty page body"
                            )

                        overflow = page.evaluate(
                            "document.documentElement.scrollWidth > "
                            "document.documentElement.clientWidth + 1"
                        )
                        if overflow:
                            widths = page.evaluate(
                                "({viewport: document.documentElement.clientWidth, "
                                "document: document.documentElement.scrollWidth})"
                            )
                            failures.append(
                                f"{viewport['name']} {path}: horizontal overflow "
                                f"{widths}"
                            )

                    for error in page_errors:
                        failures.append(
                            f"{viewport['name']} JavaScript page error: {error}"
                        )
                    page.close()
                    print(
                        f"Checked {len(PAGES)} routes at "
                        f"{viewport['name']} ({viewport['width']}px)"
                    )
            finally:
                browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)

    if failures:
        print("Browser smoke checks failed:")
        for failure in failures:
            print(f" - {failure}")
        return 1

    print("Browser smoke checks passed: 4 routes, desktop and mobile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
