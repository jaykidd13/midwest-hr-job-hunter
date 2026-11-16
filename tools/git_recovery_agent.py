#!/usr/bin/env python3
"""Restricted, read-only recovery worktree agent for Midwest HR Job Hunter."""
from __future__ import annotations
import argparse, json, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "jaykidd13/midwest-hr-job-hunter"
ISSUE = 55
OWNER = "jaykidd13"
REQ = "<!-- hrjh-recovery-request -->"
RES = "<!-- hrjh-recovery-result -->"
STATE = Path.home() / ".cache" / "hrjh_recovery_agent" / "processed.json"
WORKTREE = ROOT.parent / (ROOT.name + "-recovery")
LEGACY = "migration/termux-preserved-20261115"
FUNCTIONS = {
    "posting_age_days", "freshness_assessment", "merge_posting_dates",
    "score_resume_match", "employer_response_history",
    "calculate_opportunity_score", "request_gemini_job_evidence",
    "analyze_job_with_gemini", "run_adzuna_discovery",
    "local_ui_diagnostics",
}

def call(argv, cwd=ROOT, timeout=240, max_output=10000):
    p = subprocess.run(argv, cwd=cwd, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=timeout, check=False)
    return p.returncode, p.stdout[-max_output:] if max_output else p.stdout

def gh(*args):
    # API payloads can exceed the bounded log output used by ordinary commands.
    code, out = call(["gh", "api", *args], timeout=60, max_output=2_000_000)
    if code:
        raise RuntimeError(out[-2000:])
    return out

def validate(req):
    if not isinstance(req, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(req.get("id", ""))):
        raise ValueError("Invalid request id")
    action, args = req.get("action"), req.get("args", {})
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    if action in {"status", "create_worktree", "worktree_status", "run_tests"} and not args:
        return action, {}
    if action == "legacy_function" and set(args) == {"name"} and args["name"] in FUNCTIONS:
        return action, args
    raise ValueError("Action or arguments are not allowlisted")

def execute(action, args):
    if action == "status":
        c1, a = call(["git", "status", "--short", "--branch"])
        c2, b = call(["git", "rev-parse", "HEAD"])
        return max(c1, c2), a + "\nHEAD " + b
    if action == "create_worktree":
        if WORKTREE.exists():
            return 2, f"Refusing to overwrite existing path: {WORKTREE}"
        c, out = call(["git", "worktree", "add", "--detach", str(WORKTREE), "origin/main"])
        return c, out + (f"\nWORKTREE {WORKTREE}" if c == 0 else "")
    if action == "worktree_status":
        if not WORKTREE.is_dir():
            return 2, f"Worktree does not exist: {WORKTREE}"
        c1, a = call(["git", "status", "--short", "--branch"], cwd=WORKTREE)
        c2, b = call(["git", "rev-parse", "HEAD"], cwd=WORKTREE)
        return max(c1, c2), a + "\nHEAD " + b
    if action == "run_tests":
        if not WORKTREE.is_dir():
            return 2, "Recovery worktree does not exist"
        return call([sys.executable, "-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py"], cwd=WORKTREE, timeout=300)
    if action == "legacy_function":
        name = args["name"]
        c, source = call(["git", "show", f"{LEGACY}:app.py"], timeout=60, max_output=0)
        if c:
            return c, source
        import ast
        tree = ast.parse(source)
        lines = source.splitlines()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                snippet = "\n".join(lines[node.lineno - 1:node.end_lineno])
                return 0, snippet[:9500]
        return 2, f"Function not found: {name}"
    raise AssertionError(action)

def load():
    if not STATE.exists():
        return set()
    data = json.loads(STATE.read_text())
    if not isinstance(data, list) or any(type(x) is not int for x in data):
        raise RuntimeError("Agent state is corrupt")
    return set(data)

def poll(processed):
    raw = gh(f"repos/{REPO}/issues/{ISSUE}/comments?per_page=100")
    if not raw.strip():
        raise RuntimeError("GitHub issue-comments endpoint returned an empty response")
    try:
        comments = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"GitHub issue-comments response was not valid JSON: {raw[:500]!r}"
        ) from e
    if not isinstance(comments, list):
        raise RuntimeError(
            f"GitHub issue-comments response was {type(comments).__name__}, not a list"
        )
    for c in comments:
        cid = c.get("id")
        if type(cid) is not int or cid in processed or (c.get("user") or {}).get("login") != OWNER:
            continue
        body = c.get("body") or ""
        if REQ not in body:
            continue
        req = {}
        try:
            match = re.search(r"```json\s*(\{.*?\})\s*```", body.split(REQ, 1)[1], re.S)
            if not match:
                raise ValueError("Expected fenced JSON request")
            req = json.loads(match.group(1))
            action, args = validate(req)
            code, output = execute(action, args)
        except Exception as e:
            action = str(req.get("action", "invalid")) if isinstance(req, dict) else "invalid"
            code, output = 1, f"{type(e).__name__}: {e}"
        payload = {"id": req.get("id", "invalid") if isinstance(req, dict) else "invalid",
                   "action": action, "exit_code": code, "output": output[:10000]}
        gh(f"repos/{REPO}/issues/{ISSUE}/comments", "-X", "POST", "-f",
           "body=" + RES + "\n```json\n" + json.dumps(payload) + "\n```")
        processed.add(cid)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(sorted(processed)[-3000:]))
        print(f"Processed {cid}: {action}, exit={code}", flush=True)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true")
    p.add_argument("--poll-seconds", type=int, default=20)
    a = p.parse_args()
    if not 10 <= a.poll_seconds <= 300:
        p.error("poll interval must be 10..300 seconds")
    who = json.loads(gh("user")).get("login")
    if who != OWNER:
        print(f"Authenticated account mismatch: {who!r}", file=sys.stderr)
        return 2
    processed = load()
    print(f"Recovery agent connected to {REPO} issue #{ISSUE}; read-only inspection and tests.", flush=True)
    while True:
        try:
            poll(processed)
        except Exception as e:
            print(f"Poll error: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        if a.once:
            return 0
        time.sleep(a.poll_seconds)

if __name__ == "__main__":
    raise SystemExit(main())
