#!/usr/bin/env python3
"""Narrow GitHub-issue relay for approved, read-only Termux project tasks.

This is deliberately not a remote shell. It accepts only structured requests
from the repository owner and executes a small fixed allowlist.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "jaykidd13/midwest-hr-job-hunter"
ISSUE_NUMBER = 2
REQUEST_MARKER = "<!-- termux-bridge-request -->"
RESULT_MARKER = "<!-- termux-bridge-result -->"
MAX_OUTPUT = 14_000
STATE_FILE = Path.home() / ".cache" / "midwest_hr_job_hunter_bridge" / "processed.json"
OWNER_LOGIN = "jaykidd13"

SAFE_INSPECT_ROOTS = {
    "app.py", "PROJECT_OBJECTIVES.md", "CLAUDE.md", "README.md",
    "requirements.txt", "templates", "tools",
}
FORBIDDEN_PARTS = {
    ".git", ".github", "__pycache__", "jobs.db", "resumes", "resume",
    "credentials", "secrets", "tokens", "backups", "backup", "patches",
    "reports", "audit", "private",
}


def run_process(argv: list[str], timeout: int = 180) -> tuple[int, str]:
    completed = subprocess.run(
        argv, cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout, check=False,
    )
    return completed.returncode, completed.stdout


def summarize_test_output(exit_code: int, output: str) -> str:
    """Return a compact pass summary or useful failure diagnostics."""
    count = re.search(r"^Ran (\d+) tests? in ([^\n]+)$", output, re.M)
    lines = [f"Full suite: {'PASS' if exit_code == 0 else 'FAIL'}"]
    if count:
        lines.append(f"Tests run: {count.group(1)}")
        lines.append(f"Duration: {count.group(2)}")
    warnings = output.count("ResourceWarning:")
    if warnings:
        lines.append(f"Resource warnings: {warnings}")
    if exit_code == 0:
        return "\n".join(lines) + "\n"
    lines.append("Failure output follows:")
    return "\n".join(lines) + "\n" + output


def extract_request(body: str) -> dict | None:
    if REQUEST_MARKER not in body:
        return None
    tail = body.split(REQUEST_MARKER, 1)[1].strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", tail, re.S)
    raw = match.group(1) if match else tail
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Request must be a JSON object")
    return value


def validate_request(request: dict) -> tuple[str, dict]:
    request_id = request.get("id")
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request_id):
        raise ValueError("Invalid request id")
    action = request.get("action")
    args = request.get("args", {})
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    if action in {"status", "tests"}:
        if args:
            raise ValueError(f"{action} does not accept arguments")
        return action, args
    if action == "inspect":
        path = args.get("path")
        if not isinstance(path, str) or not path or path.startswith(("/", "\\")):
            raise ValueError("inspect requires a relative project file path")
        candidate = Path(path)
        if any(part == ".." or part.lower() in FORBIDDEN_PARTS or part.startswith(".") for part in candidate.parts):
            raise ValueError("Path is outside the inspection allowlist")
        if not candidate.parts or candidate.parts[0] not in SAFE_INSPECT_ROOTS:
            raise ValueError("Path is outside the inspection allowlist")
        resolved = (ROOT / candidate).resolve()
        if ROOT not in resolved.parents or not resolved.is_file():
            raise ValueError("Requested file does not exist inside the project")
        return action, {"path": candidate.as_posix()}
    raise ValueError("Action is not allowlisted")


def execute_request(request: dict) -> dict:
    action, args = validate_request(request)
    if action == "status":
        code, output = run_process(["git", "status", "--short", "--branch"])
        code2, output2 = run_process(["git", "log", "-1", "--format=%h %cs %s"])
        return {"exit_code": max(code, code2), "output": output + "\n" + output2}
    if action == "tests":
        code, output = run_process(
            [sys.executable, "-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py"],
            timeout=600,
        )
        return {"exit_code": code, "output": summarize_test_output(code, output)}
    if action == "inspect":
        target = ROOT / args["path"]
        try:
            content = target.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return {"exit_code": 1, "output": f"Inspection failed: {type(exc).__name__}: {exc}"}
        return {"exit_code": 0, "output": content[:MAX_OUTPUT] + (
            "\n[TRUNCATED]" if len(content) > MAX_OUTPUT else ""
        )}
    raise AssertionError("Validated action was not implemented")


def load_processed() -> set[int]:
    if not STATE_FILE.exists():
        return set()
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, list) or any(not isinstance(item, int) for item in data):
        raise ValueError("Bridge state is invalid; refusing to process requests")
    return set(data)


def save_processed(processed: set[int]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(sorted(processed)[-5000:]), encoding="utf-8")
    temp.replace(STATE_FILE)


def gh_api(*argv: str, timeout: int = 60) -> str:
    code, output = run_process(["gh", "api", *argv], timeout=timeout)
    if code:
        raise RuntimeError(output[-2000:])
    return output


def fetch_comments() -> list[dict]:
    raw = gh_api(
        "--paginate", "--slurp",
        f"repos/{REPOSITORY}/issues/{ISSUE_NUMBER}/comments?per_page=100",
    )
    parsed = json.loads(raw)
    if parsed and isinstance(parsed[0], list):
        return [item for page in parsed for item in page]
    return parsed


def post_result(request_id: str, action: str, result: dict) -> None:
    output = str(result.get("output", ""))
    if len(output) > MAX_OUTPUT:
        head_size = 3_000
        tail_size = MAX_OUTPUT - head_size - 40
        output = (
            output[:head_size]
            + "\n[...middle output truncated...]\n"
            + output[-tail_size:]
        )
    payload = {
        "id": request_id,
        "action": action,
        "exit_code": result.get("exit_code", 1),
        "output": output,
    }
    body = RESULT_MARKER + "\n```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    gh_api(
        f"repos/{REPOSITORY}/issues/{ISSUE_NUMBER}/comments",
        "-X", "POST", "-f", "body=" + body,
    )


def verify_identity() -> None:
    login = gh_api("user").strip()
    identity = json.loads(login).get("login")
    if identity != OWNER_LOGIN:
        raise RuntimeError(f"Authenticated GitHub account mismatch: {identity!r}")


def poll_once(processed: set[int]) -> int:
    comments = fetch_comments()
    handled = 0
    for comment in comments:
        comment_id = comment.get("id")
        if not isinstance(comment_id, int) or comment_id in processed:
            continue
        if (comment.get("user") or {}).get("login") != OWNER_LOGIN:
            continue
        body = comment.get("body") or ""
        if REQUEST_MARKER not in body:
            continue
        request_id = "invalid"
        action = "invalid"
        try:
            request = extract_request(body)
            if request is None:
                continue
            request_id = request.get("id", "invalid")
            action = request.get("action", "invalid")
            result = execute_request(request)
        except Exception as exc:
            result = {"exit_code": 1, "output": f"Request rejected/failed: {type(exc).__name__}: {exc}"}
        post_result(str(request_id), str(action), result)
        processed.add(comment_id)
        save_processed(processed)
        handled += 1
        print(f"Processed request comment {comment_id}: {action}, exit={result.get('exit_code')}", flush=True)
    return handled


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Check the inbox once and exit")
    parser.add_argument("--poll-seconds", type=int, default=20)
    options = parser.parse_args()
    if not 10 <= options.poll_seconds <= 300:
        parser.error("--poll-seconds must be between 10 and 300")
    try:
        verify_identity()
        processed = load_processed()
    except Exception as exc:
        print(f"Bridge startup blocked: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(f"Bridge connected to {REPOSITORY} issue #{ISSUE_NUMBER}; allowlisted actions only.", flush=True)
    while True:
        try:
            poll_once(processed)
        except Exception as exc:
            print(f"Bridge poll error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        if options.once:
            return 0
        time.sleep(options.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
