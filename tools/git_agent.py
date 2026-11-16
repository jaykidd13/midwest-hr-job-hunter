#!/usr/bin/env python3
"""Restricted Git operations relay for the Midwest HR Job Hunter Termux checkout.

This is intentionally separate from termux_bridge.py and uses dedicated issue #52.
It is not a shell. Every Git invocation is an argument array with a fixed
working directory, and each operation has a strict schema and ref allowlist.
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
ISSUE_NUMBER = 52
OWNER_LOGIN = "jaykidd13"
REQUEST_MARKER = "<!-- termux-git-request -->"
RESULT_MARKER = "<!-- termux-git-result -->"
MAX_OUTPUT = 12000
STATE_DIR = Path.home() / ".cache" / "midwest_hr_job_hunter_git_agent"
STATE_FILE = STATE_DIR / "processed.json"
AUDIT_FILE = STATE_DIR / "audit.jsonl"
ALLOWED_REFS = {"HEAD", "main", "origin/main",
                "migration/termux-preserved-20261115",
                "origin/migration/termux-preserved-20261115"}


class RequestError(ValueError):
    pass


def run(argv: list[str], timeout: int = 120) -> tuple[int, str]:
    if not argv or argv[0] != "git":
        raise RequestError("Internal command must be Git")
    result = subprocess.run(
        argv, cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout, check=False,
    )
    return result.returncode, result.stdout


def validate_request(request: dict) -> tuple[str, dict]:
    if not isinstance(request, dict):
        raise RequestError("Request must be an object")
    request_id = request.get("id")
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request_id):
        raise RequestError("Invalid request id")
    action = request.get("action")
    args = request.get("args", {})
    if not isinstance(args, dict):
        raise RequestError("args must be an object")
    if action in {"status", "fetch_main"}:
        if args:
            raise RequestError(f"{action} accepts no arguments")
        return action, {}
    if action == "compare":
        if set(args) != {"base", "head"}:
            raise RequestError("compare requires exactly base and head")
        if args["base"] not in ALLOWED_REFS or args["head"] not in ALLOWED_REFS:
            raise RequestError("compare ref is not allowlisted")
        return action, args
    if action == "log":
        if set(args) - {"limit"}:
            raise RequestError("log accepts only limit")
        limit = args.get("limit", 12)
        if type(limit) is not int or not 1 <= limit <= 30:
            raise RequestError("log limit must be an integer from 1 to 30")
        return action, {"limit": limit}
    if action == "create_recovery_branch":
        if set(args) != {"name", "expected_branch", "expected_head"}:
            raise RequestError("create_recovery_branch requires name, expected_branch, expected_head")
        name = args["name"]
        if not isinstance(name, str) or not re.fullmatch(r"recovery/[a-z0-9][a-z0-9._-]{2,50}", name):
            raise RequestError("Branch name must use recovery/<lowercase-name>")
        if args["expected_branch"] != "migration/termux-preserved-20261115":
            raise RequestError("Unexpected source branch")
        if not isinstance(args["expected_head"], str) or not re.fullmatch(r"[0-9a-f]{40}", args["expected_head"]):
            raise RequestError("expected_head must be a full commit SHA")
        return action, args
    raise RequestError("Action is not allowlisted")


def execute(request: dict) -> dict:
    action, args = validate_request(request)
    if action == "status":
        code, out = run(["git", "status", "--short", "--branch"])
        c2, out2 = run(["git", "log", "-1", "--format=%H%n%cs%n%s"])
        return {"exit_code": max(code, c2), "output": out + "\nHEAD COMMIT\n" + out2}
    if action == "fetch_main":
        code, out = run(["git", "fetch", "origin", "refs/heads/main:refs/remotes/origin/main"], timeout=240)
        if code == 0:
            c2, out2 = run(["git", "rev-parse", "origin/main"])
            return {"exit_code": c2, "output": out + "\norigin/main: " + out2}
        return {"exit_code": code, "output": out}
    if action == "compare":
        code, out = run(["git", "rev-list", "--left-right", "--count",
                         args["base"] + "..." + args["head"]])
        if code:
            return {"exit_code": code, "output": out}
        c2, details = run(["git", "log", "--oneline", "--decorate",
                           "--left-right", args["base"] + "..." + args["head"]])
        return {"exit_code": c2, "output": "LEFT_RIGHT_COUNTS (base-only, head-only)\n" + out
                + "\nCOMMITS\n" + details}
    if action == "log":
        code, out = run(["git", "log", f"-{args['limit']}",
                         "--date=short", "--format=%h %cs %d %s"])
        return {"exit_code": code, "output": out}
    if action == "create_recovery_branch":
        code, branch = run(["git", "branch", "--show-current"])
        current = branch.strip()
        if code or current != args["expected_branch"]:
            return {"exit_code": 2, "output": f"Branch guard failed: current={current!r}"}
        code, head = run(["git", "rev-parse", "HEAD"])
        if code or head.strip() != args["expected_head"]:
            return {"exit_code": 2, "output": "HEAD guard failed; no branch created"}
        code, dirty = run(["git", "diff", "--quiet"])
        if code != 0:
            return {"exit_code": 2, "output": "Tracked working-tree changes detected; no branch created"}
        code, staged = run(["git", "diff", "--cached", "--quiet"])
        if code != 0:
            return {"exit_code": 2, "output": "Staged changes detected; no branch created"}
        code, exists = run(["git", "show-ref", "--verify", "--quiet",
                            "refs/heads/" + args["name"]])
        if code == 0:
            return {"exit_code": 2, "output": "Recovery branch already exists; refusing to overwrite"}
        code, out = run(["git", "branch", args["name"], args["expected_head"]])
        if code == 0:
            return {"exit_code": 0, "output": out + f"Created {args['name']} at {args['expected_head']}"}
        return {"exit_code": code, "output": out}
    raise AssertionError("Validated action was not implemented")


def gh_api(*argv: str, timeout: int = 60) -> str:
    result = subprocess.run(["gh", "api", *argv], cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(result.stdout[-2000:])
    return result.stdout


def verify_identity() -> None:
    identity = json.loads(gh_api("user")).get("login")
    if identity != OWNER_LOGIN:
        raise RuntimeError(f"Authenticated GitHub account mismatch: {identity!r}")


def fetch_comments() -> list[dict]:
    raw = gh_api("--paginate", "--slurp",
                 f"repos/{REPOSITORY}/issues/{ISSUE_NUMBER}/comments?per_page=100")
    pages = json.loads(raw)
    return [item for page in pages for item in page] if pages and isinstance(pages[0], list) else pages


def extract_request(body: str) -> dict | None:
    if REQUEST_MARKER not in body:
        return None
    tail = body.split(REQUEST_MARKER, 1)[1].strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", tail, re.S)
    if not match:
        raise RequestError("Request must be a fenced JSON object")
    request = json.loads(match.group(1))
    if not isinstance(request, dict):
        raise RequestError("Request must be a JSON object")
    return request


def load_processed() -> set[int]:
    if not STATE_FILE.exists():
        return set()
    values = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    if not isinstance(values, list) or any(type(x) is not int for x in values):
        raise RuntimeError("Processed-request state is corrupt; refusing to continue")
    return set(values)


def save_processed(processed: set[int]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(sorted(processed)[-5000:]), encoding="utf-8")
    temp.replace(STATE_FILE)


def audit(comment_id: int, request_id: str, action: str, result: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    record = {"time": int(time.time()), "comment_id": comment_id,
              "request_id": request_id, "action": action,
              "exit_code": result.get("exit_code", 1)}
    with AUDIT_FILE.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")


def post_result(request_id: str, action: str, result: dict) -> None:
    payload = {"id": request_id, "action": action,
               "exit_code": result.get("exit_code", 1),
               "output": str(result.get("output", ""))[:MAX_OUTPUT]}
    body = RESULT_MARKER + "\n```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    gh_api(f"repos/{REPOSITORY}/issues/{ISSUE_NUMBER}/comments",
           "-X", "POST", "-f", "body=" + body)


def poll_once(processed: set[int]) -> int:
    handled = 0
    for comment in fetch_comments():
        cid = comment.get("id")
        if type(cid) is not int or cid in processed:
            continue
        if (comment.get("user") or {}).get("login") != OWNER_LOGIN:
            continue
        request = {}
        try:
            request = extract_request(comment.get("body") or "")
            if request is None:
                continue
            request_id = str(request.get("id", "invalid"))
            action = str(request.get("action", "invalid"))
            result = execute(request)
        except Exception as exc:
            request_id = str(request.get("id", "invalid")) if isinstance(request, dict) else "invalid"
            action = str(request.get("action", "invalid")) if isinstance(request, dict) else "invalid"
            result = {"exit_code": 1,
                      "output": f"Request rejected/failed: {type(exc).__name__}: {exc}"}
        post_result(request_id, action, result)
        audit(cid, request_id, action, result)
        processed.add(cid)
        save_processed(processed)
        print(f"Processed Git request {cid}: {action}, exit={result['exit_code']}", flush=True)
        handled += 1
    return handled


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--poll-seconds", type=int, default=20)
    options = parser.parse_args()
    if not 10 <= options.poll_seconds <= 300:
        parser.error("--poll-seconds must be between 10 and 300")
    try:
        verify_identity()
        processed = load_processed()
    except Exception as exc:
        print(f"Git agent startup blocked: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(f"Git agent connected to {REPOSITORY} issue #{ISSUE_NUMBER}; restricted Git actions only.", flush=True)
    while True:
        try:
            poll_once(processed)
        except Exception as exc:
            print(f"Git agent poll error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        if options.once:
            return 0
        time.sleep(options.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
