#!/usr/bin/env python3
"""Narrow GitHub-issue relay for approved Termux project tasks.

This is deliberately not a remote shell. It accepts structured requests from
the repository owner and executes a small fixed allowlist. Code changes must
pass the project's guarded patch runner.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IPTV_ROOT = Path.home() / "IPTV-Discovery"
REPOSITORY = "jaykidd13/midwest-hr-job-hunter"
ISSUE_NUMBER = 2
REQUEST_MARKER = "<!-- termux-bridge-request -->"
RESULT_MARKER = "<!-- termux-bridge-result -->"
MAX_OUTPUT = 14_000
MAX_PATCH_BYTES = 40_000
PATCHABLE_ROOTS = {
    "app.py", "qualification.py", "discovery.py", "employer_research.py",
    "career_discovery.py", "resume_analysis.py", "resume_job_match.py",
}
PATCHABLE_DIRS = {"templates", "static"}
STATE_FILE = Path.home() / ".cache" / "midwest_hr_job_hunter_bridge" / "processed.json"
OWNER_LOGIN = "jaykidd13"

SAFE_INSPECT_ROOTS = {
    "app.py", "PROJECT_OBJECTIVES.md", "CLAUDE.md", "README.md",
    "requirements.txt", "templates", "static", "tools",
}
FORBIDDEN_PARTS = {
    ".git", ".github", "__pycache__", "jobs.db", "resumes", "resume",
    "credentials", "secrets", "tokens", "backups", "backup", "patches",
    "reports", "audit", "private",
}


def project_python() -> str:
    """Prefer the HR project's virtual environment when available."""
    candidate = ROOT / ".venv" / "bin" / "python"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return sys.executable


def run_process(argv: list[str], timeout: int = 180) -> tuple[int, str]:
    completed = subprocess.run(
        argv, cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout, check=False,
    )
    return completed.returncode, completed.stdout


def resolve_project_root(project: str) -> Path:
    if project == "hr":
        candidate = ROOT
    elif project == "iptv":
        candidate = IPTV_ROOT
    else:
        raise ValueError("project must be 'hr' or 'iptv'")
    if candidate.is_symlink():
        raise ValueError(f"{project} project root cannot be a symlink")
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"{project} project root is unavailable: {exc}") from exc
    if not resolved.is_dir():
        raise ValueError(f"{project} project root is not a directory")
    if project == "iptv" and not (resolved / "app.py").is_file():
        raise ValueError("IPTV project marker app.py is missing")
    return resolved


def run_project_process(argv: list[str], project_root: Path,
                        timeout: int = 180) -> tuple[int, str]:
    completed = subprocess.run(
        argv, cwd=project_root, text=True, stdout=subprocess.PIPE,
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
    if action == "batch":
        if set(args) != {"steps"} or not isinstance(args.get("steps"), list):
            raise ValueError("batch requires only a steps list")
        steps = args["steps"]
        if not 1 <= len(steps) <= 8:
            raise ValueError("batch must contain between 1 and 8 steps")
        validated = []
        for index, step in enumerate(steps, 1):
            if not isinstance(step, dict) or set(step) - {"action", "args"}:
                raise ValueError(f"Invalid batch step {index}")
            child_action = step.get("action")
            if child_action == "batch":
                raise ValueError("Nested batches are not allowed")
            child = {
                "id": f"batch{index}",
                "action": child_action,
                "args": step.get("args", {}),
            }
            normalized_action, normalized_args = validate_request(child)
            validated.append({
                "id": child["id"],
                "action": normalized_action,
                "args": normalized_args,
            })
        return action, {"steps": validated}
    if action == "install_test":
        if set(args) != {"path", "content"}:
            raise ValueError("install_test requires only path and content")
        path, content = args.get("path"), args.get("content")
        if not isinstance(path, str) or not re.fullmatch(
            r"tools/test_[A-Za-z0-9_]+\.py", path
        ):
            raise ValueError("Only tools/test_*.py paths are allowed")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Test content must be non-empty text")
        encoded = content.encode("utf-8")
        if len(encoded) > 30000:
            raise ValueError("Test file exceeds 30000 bytes")
        compile(content, path, "exec")
        return action, {"path": path, "content": content}
    if action == "status":
        if set(args) - {"project"}:
            raise ValueError("status accepts only the optional project selector")
        if "project" in args:
            project = args["project"]
            if project not in {"hr", "iptv"}:
                raise ValueError("project must be 'hr' or 'iptv'")
            resolve_project_root(project)
            return action, {"project": project}
        return action, {}
    if action == "tests":
        if args:
            raise ValueError("tests does not accept arguments and remains HR-only")
        return action, args
    if action == "inspect":
        if set(args) - {"path", "start_line", "end_line", "project"}:
            raise ValueError("inspect received unsupported arguments")
        project = args.get("project", "hr")
        if project not in {"hr", "iptv"}:
            raise ValueError("project must be 'hr' or 'iptv'")
        project_root = resolve_project_root(project)
        path = args.get("path")
        if not isinstance(path, str) or not path or path.startswith(("/", "\\")):
            raise ValueError("inspect requires a relative project file path")
        candidate = Path(path)
        if any(
            part in {"..", ""} or part.lower() in FORBIDDEN_PARTS
            or part.startswith(".")
            for part in candidate.parts
        ):
            raise ValueError("Path is outside the inspection allowlist")
        if candidate.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
            raise ValueError("Database inspection is prohibited")
        if project == "hr":
            allowed_path = bool(candidate.parts) and candidate.parts[0] in SAFE_INSPECT_ROOTS
        else:
            allowed_path = (
                (len(candidate.parts) == 1 and candidate.suffix.lower() in {".py", ".md", ".txt", ".toml", ".ini", ".cfg"})
                or candidate.parts[0] in {"templates", "static", "tools", "tests"}
            )
        if not allowed_path:
            raise ValueError("Path is outside the inspection allowlist")
        cursor = project_root
        for part in candidate.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError("Symlink inspection is prohibited")
        resolved = (project_root / candidate).resolve()
        if not resolved.is_relative_to(project_root) or not resolved.is_file():
            raise ValueError("Requested file does not exist inside the selected project")
        start, end = args.get("start_line"), args.get("end_line")
        if (start is None) != (end is None):
            raise ValueError("Provide both start_line and end_line")
        if start is not None:
            if type(start) is not int or type(end) is not int:
                raise ValueError("Line bounds must be integers")
            if start < 1 or end < start or end - start > 499:
                raise ValueError("Line range must be 1-500 lines")
        result = {"path": candidate.as_posix()}
        if "project" in args:
            result["project"] = project
        if start is not None:
            result.update({"start_line": start, "end_line": end})
        return action, result
    if action == "apply_patch":
        if set(args) != {"patch"} or not isinstance(args.get("patch"), dict):
            raise ValueError("apply_patch requires only a patch object")
        patch = args["patch"]
        encoded = json.dumps(patch, ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_PATCH_BYTES:
            raise ValueError(f"Patch exceeds {MAX_PATCH_BYTES} bytes")
        from patch_runner import validate_patch
        validate_patch(patch)
        for item in patch["files"]:
            path = Path(item["path"])
            if not (
                path.as_posix() in PATCHABLE_ROOTS
                or path.parts[0] in PATCHABLE_DIRS
            ):
                raise ValueError(f"Patch target is outside the bridge allowlist: {path}")
        return action, {"patch": patch}
    raise ValueError("Action is not allowlisted")


def execute_request(request: dict) -> dict:
    action, args = validate_request(request)
    if action == "batch":
        reports = []
        for index, step in enumerate(args["steps"], 1):
            result = execute_request(step)
            reports.append(
                f"STEP {index}/{len(args['steps'])}: {step['action']} "
                f"{'PASS' if result['exit_code'] == 0 else 'FAIL'}"
            )
            if result.get("output"):
                reports.append(result["output"])
            if result["exit_code"] != 0:
                reports.append("BATCH STOPPED: first failed step.")
                return {"exit_code": result["exit_code"], "output": "\n".join(reports)}
        reports.append(f"BATCH COMPLETE: {len(args['steps'])} steps passed.")
        return {"exit_code": 0, "output": "\n".join(reports)}
    if action == "status":
        project = args.get("project", "hr")
        project_root = resolve_project_root(project)
        if project == "iptv" and not (project_root / ".git").exists():
            return {"exit_code": 2, "output": "IPTV project is not an independent Git repository"}
        if project == "hr":
            code, output = run_process(["git", "status", "--short", "--branch"])
            code2, output2 = run_process(["git", "log", "-1", "--format=%h %cs %s"])
        else:
            code, output = run_project_process(
                ["git", "status", "--short", "--branch"], project_root
            )
            code2, output2 = run_project_process(
                ["git", "log", "-1", "--format=%h %cs %s"], project_root
            )
        return {
            "exit_code": max(code, code2),
            "output": f"PROJECT: {project}\\nROOT: {project_root}\\n" + output + "\n" + output2,
        }
    if action == "tests":
        code, output = run_process(
            [project_python(), "-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py"],
            timeout=600,
        )
        return {"exit_code": code, "output": summarize_test_output(code, output)}
    if action == "inspect":
        project_root = resolve_project_root(args.get("project", "hr"))
        target = project_root / args["path"]
        try:
            content = target.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return {"exit_code": 1, "output": f"Inspection failed: {type(exc).__name__}: {exc}"}
        if "start_line" in args:
            lines = content.splitlines()
            start, end = args["start_line"], args["end_line"]
            selected = [
                f"{number}: {line}"
                for number, line in enumerate(lines, 1)
                if start <= number <= end
            ]
            output = f"LINE RANGE: {start}-{min(end, len(lines))} of {len(lines)}\n"
            output += "\n".join(selected)
        else:
            output = content
        return {"exit_code": 0, "output": output[:MAX_OUTPUT] + (
            "\n[TRUNCATED]" if len(output) > MAX_OUTPUT else ""
        )}
    if action == "install_test":
        target = ROOT / args["path"]
        tools_dir = ROOT / "tools"
        if tools_dir.is_symlink() or target.parent.resolve() != tools_dir.resolve():
            raise ValueError("Test destination escaped tools directory")
        if target.exists() or target.is_symlink():
            raise ValueError("Test target already exists; refusing overwrite")
        encoded = args["content"].encode("utf-8")
        temp = tools_dir / f".{target.name}.{time.time_ns()}.tmp"
        try:
            with temp.open("xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temp, target)
            if target.read_bytes() != encoded:
                raise ValueError("Installed test verification failed")
            return {"exit_code": 0, "output":
                f"INSTALLED: {args['path']}\\nSHA256: {hashlib.sha256(encoded).hexdigest()}\\n"}
        finally:
            temp.unlink(missing_ok=True)
    if action == "apply_patch":
        patch = args["patch"]
        patch_dir = ROOT / "tools" / "patches"
        if patch_dir.is_symlink():
            raise ValueError("Patch directory cannot be a symlink")
        patch_dir.mkdir(parents=True, exist_ok=True)
        if not patch_dir.resolve().is_relative_to((ROOT / "tools").resolve()):
            raise ValueError("Patch directory escaped the project tools directory")
        patch_path = patch_dir / f"bridge_{patch['id']}.json"
        encoded = json.dumps(patch, ensure_ascii=False).encode("utf-8")
        digest = hashlib.sha256(encoded).hexdigest()
        created = False
        try:
            with patch_path.open("xb") as stream:
                created = True
                stream.write(encoded)
                stream.flush()
            relative = patch_path.relative_to(ROOT).as_posix()
            code, output = run_process(
                [project_python(), "tools/patch_runner.py", "apply",
                 relative, "--sha256", digest],
                timeout=900,
            )
            return {"exit_code": code, "output": output}
        finally:
            if created:
                patch_path.unlink(missing_ok=True)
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


def fetch_comments(processed: set[int]) -> list[dict]:
    """Fetch only comments newer than the newest already-processed comment.

    GitHub returns newest-first pages. Stop as soon as we reach a known
    comment ID, avoiding a full scan of the issue's entire comment history
    on every poll. Reverse the collected slice before execution so requests
    are handled oldest-first.
    """
    collected: list[dict] = []
    page = 1
    while True:
        raw = gh_api(
            f"repos/{REPOSITORY}/issues/{ISSUE_NUMBER}/comments"
            f"?per_page=100&page={page}&sort=created&direction=desc"
        )
        items = json.loads(raw)
        if not isinstance(items, list):
            raise ValueError("GitHub comments response was not a list")
        if not items:
            break
        reached_checkpoint = False
        for item in items:
            comment_id = item.get("id")
            if isinstance(comment_id, int) and comment_id in processed:
                reached_checkpoint = True
                break
            collected.append(item)
        if reached_checkpoint or len(items) < 100:
            break
        page += 1
    return list(reversed(collected))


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
    comments = fetch_comments(processed)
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
