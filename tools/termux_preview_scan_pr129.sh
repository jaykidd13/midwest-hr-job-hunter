#!/usr/bin/env bash
# Isolated PR #129 preview: snapshot local DB, start app, and run one live scan.
# The production database is only opened read-only; all scan writes go to preview DB.

set +e
OUT="$HOME/.hrjh_michigan_scan_pr129_output.$$"
trap 'rm -f "$OUT"' EXIT

(
  set -euo pipefail

  REPO="$HOME/Midwest-HR-Job-Hunter/midwest_hr_job_hunter"
  WORKTREE="$HOME/hrjh-mobile-preview-pr125-20261214"
  CACHE="$HOME/.cache/hrjh-mobile-preview-pr125-20261214"
  SOURCE_DB="${HR_JOB_HUNTER_DB_PATH:-$REPO/jobs.db}"
  PREVIEW_DB="$WORKTREE/jobs.refresh.db"
  # Find an unused loopback TCP port in a browser-safe range.
  # Chrome blocks several otherwise-valid ports (including 5061).
  PORT="$(python - <<'PY'
import socket
for port in range(8000, 8100):
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        continue
    else:
        print(port)
        sock.close()
        break
else:
    raise SystemExit("BLOCKED: no free browser-safe preview port in 8000-8099.")
PY
)"
  RUN_ID="$(date +%Y%m%d-%H%M%S)-$$"
  LOG="$CACHE/flask-pr129-$RUN_ID.log"
  PIDFILE="$CACHE/app-pr129-$RUN_ID.pid"
  SCAN_BODY="$CACHE/scan-pr129-$RUN_ID.body"
  SCAN_PAGE="$CACHE/scan-pr129-$RUN_ID.html"

  [ -d "$REPO/.git" ] || [ -f "$REPO/.git" ] || {
    echo "BLOCKED: expected HR Job Hunter repository not found at $REPO"
    exit 2
  }
  [ -f "$SOURCE_DB" ] || {
    echo "BLOCKED: local jobs.db not found at $SOURCE_DB"
    exit 2
  }
  mkdir -p "$CACHE"
  echo "=== FETCH PR #129 ==="
  git -C "$REPO" fetch origin pull/129/head:refs/remotes/origin/pr-129

  echo
  echo "=== REUSE OR CREATE ISOLATED PREVIEW WORKTREE ==="
  if [ -e "$WORKTREE" ]; then
    [ -f "$WORKTREE/.git" ] || {
      echo "BLOCKED: $WORKTREE exists but is not a Git worktree."
      exit 2
    }
    git -C "$WORKTREE" diff --quiet && git -C "$WORKTREE" diff --cached --quiet || {
      echo "BLOCKED: preview worktree has tracked edits; preserving them."
      exit 2
    }
    git -C "$WORKTREE" status --porcelain --untracked-files=all |
      while IFS= read -r line; do
        case "$line" in
          "?? jobs.refresh.db"|"?? jobs.refresh.db-"*|"?? __pycache__/"*) ;;
          *) echo "BLOCKED: unexpected preview content: $line"; exit 3 ;;
        esac
      done
    STATUS_RC=$?
    [ "$STATUS_RC" -eq 0 ] || exit "$STATUS_RC"

    if [ -f "$PREVIEW_DB" ]; then
      echo "Preserving previous preview database before refresh."
      python - "$PREVIEW_DB" "$CACHE/previous-preview-$RUN_ID.db" <<'PY'
import sqlite3
import sys
src = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
try:
    src.backup(dst)
    result = dst.execute("PRAGMA integrity_check").fetchone()[0]
    print("PREVIOUS_PREVIEW_BACKUP_INTEGRITY=" + str(result))
    if result != "ok":
        raise SystemExit("Previous preview backup failed integrity check.")
finally:
    dst.close()
    src.close()
PY
    fi
    rm -f "$PREVIEW_DB" "$PREVIEW_DB-journal" "$PREVIEW_DB-wal" "$PREVIEW_DB-shm"
    git -C "$WORKTREE" checkout --detach refs/remotes/origin/pr-129
    echo "WORKTREE_RECOVERY=reused_existing_clean_preview"
  else
    git -C "$REPO" worktree add --detach "$WORKTREE" refs/remotes/origin/pr-129
    echo "WORKTREE_RECOVERY=created_isolated_preview"
  fi
  echo "PREVIEW_COMMIT=$(git -C "$WORKTREE" rev-parse HEAD)"

  echo
  echo "=== SNAPSHOT PRODUCTION DB INTO PREVIEW DB ==="
  python - "$SOURCE_DB" "$PREVIEW_DB" <<'PY'
import sqlite3
import sys
src = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
try:
    src.backup(dst)
    result = dst.execute("PRAGMA integrity_check").fetchone()[0]
    print("PREVIEW_DATABASE_INTEGRITY=" + str(result))
    if result != "ok":
        raise SystemExit("Preview snapshot failed integrity verification.")
finally:
    dst.close()
    src.close()
PY

  BASELINE_RUN_ID="$(python - "$PREVIEW_DB" <<'PY'
import sqlite3, sys
c = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
try:
    exists = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='employer_scan_runs'").fetchone()
    print(c.execute("SELECT COALESCE(MAX(id), 0) FROM employer_scan_runs").fetchone()[0] if exists else 0)
finally:
    c.close()
PY
)"
  BASELINE_JOB_COUNT="$(python - "$PREVIEW_DB" <<'PY'
import sqlite3, sys
c = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
try:
    print(c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
finally:
    c.close()
PY
)"
  echo "BASELINE_SCAN_RUN_ID=$BASELINE_RUN_ID"
  echo "BASELINE_JOB_COUNT=$BASELINE_JOB_COUNT"

  echo
  echo "=== START PR #129 PREVIEW ON PORT $PORT ==="
  (
    cd "$WORKTREE"
    HR_JOB_HUNTER_DB_PATH="$PREVIEW_DB" HR_JOB_HUNTER_PREVIEW_PORT="$PORT" \
      python -c 'import os, app; app.init_db(); app.app.run(host="127.0.0.1", port=int(os.environ["HR_JOB_HUNTER_PREVIEW_PORT"]), debug=False)' \
      >"$LOG" 2>&1
  ) &
  APP_PID=$!
  printf '%s\n' "$APP_PID" > "$PIDFILE"

  sleep 3
  if ! kill -0 "$APP_PID" 2>/dev/null; then
    echo "ERROR: preview Flask process did not stay running."
    cat "$LOG" 2>/dev/null || true
    exit 1
  fi
  if ! curl -fsS "http://127.0.0.1:$PORT/" >/dev/null; then
    echo "ERROR: preview HTTP health check failed."
    cat "$LOG" 2>/dev/null || true
    kill "$APP_PID" 2>/dev/null || true
    exit 1
  fi

  echo
  echo "=== RUN ONE LIVE EMPLOYER-BOARD SCAN AGAINST PREVIEW DB ==="
  SCAN_HTTP="$(curl -sS --max-time 2400 -o "$SCAN_BODY" -w '%{http_code}' -X POST "http://127.0.0.1:$PORT/discover/scan")"
  echo "SCAN_HTTP_STATUS=$SCAN_HTTP"
  if [ "$SCAN_HTTP" != "302" ]; then
    echo "ERROR: scan endpoint did not return its expected redirect."
    cat "$SCAN_BODY" 2>/dev/null || true
    cat "$LOG" 2>/dev/null || true
    exit 1
  fi
  curl -fsS "http://127.0.0.1:$PORT/" -o "$SCAN_PAGE"

  echo
  echo "=== LIVE SCAN RESULTS ==="
  python - "$PREVIEW_DB" "$BASELINE_RUN_ID" "$BASELINE_JOB_COUNT" "$SCAN_PAGE" <<'PY'
import html
import re
import sqlite3
import sys
db_path, baseline_run, baseline_jobs, page_path = sys.argv[1:5]
conn = sqlite3.connect("file:" + db_path + "?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
try:
    baseline_run = int(baseline_run)
    baseline_jobs = int(baseline_jobs)
    rows = conn.execute(
        "SELECT company, status, listings_found, error FROM employer_scan_runs WHERE id > ? ORDER BY id",
        (baseline_run,),
    ).fetchall()
    jobs_now = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    print("BOARDS_SCANNED=" + str(len(rows)))
    print("JOB_ROWS_BEFORE=" + str(baseline_jobs))
    print("JOB_ROWS_AFTER=" + str(jobs_now))
    print("JOB_ROW_DELTA=" + str(jobs_now - baseline_jobs))
    totals = {}
    for row in rows:
        status = str(row["status"] or "unknown")
        totals[status] = totals.get(status, 0) + 1
    for status, count in sorted(totals.items()):
        print("BOARD_STATUS_" + status.upper().replace(" ", "_") + "=" + str(count))
    print("SOURCE_LISTINGS_FOUND=" + str(sum(int(r["listings_found"] or 0) for r in rows)))
    for row in rows:
        error = (row["error"] or "").replace("\n", " ").strip()
        print("BOARD_RESULT=" + " | ".join((str(row["company"] or ""), str(row["status"] or ""), str(row["listings_found"] or 0), error[:220])))
    if not rows:
        raise SystemExit("No employer scan-run records were written.")
finally:
    conn.close()

with open(page_path, encoding="utf-8", errors="replace") as f:
    page = html.unescape(re.sub(r"<[^>]+>", " ", f.read()))
page = re.sub(r"\s+", " ", page)
for marker in ("Live scan complete.", "Discovery issue:"):
    pos = page.find(marker)
    if pos >= 0:
        print("DASHBOARD_MESSAGE=" + page[pos:pos+700])
PY

  echo
  echo "=== PREVIEW DETAILS ==="
  echo "PREVIEW_STATUS=RUNNING"
  echo "PREVIEW_URL=http://127.0.0.1:$PORT/"
  echo "PREVIEW_DB=$PREVIEW_DB"
  echo "PREVIEW_LOG=$LOG"
  echo "PREVIEW_PIDFILE=$PIDFILE"
  echo "NEXT_STEP=Open the preview URL and review the scanned jobs."
  echo "SAFETY=Original jobs.db was opened read-only for snapshotting; all scan writes went to jobs.refresh.db. Previous preview DB was backed up before refresh."
  echo
  echo "=== FLASK LOG ==="
  cat "$LOG"
) >"$OUT" 2>&1
COMMAND_EXIT_CODE=$?

printf '\nCOMMAND_EXIT_CODE=%s\n' "$COMMAND_EXIT_CODE" >>"$OUT"
if command -v termux-clipboard-set >/dev/null 2>&1; then
  printf 'CLIPBOARD_STATUS=available\n' >>"$OUT"
  if ! termux-clipboard-set <"$OUT" >/dev/null 2>&1; then
    sed -i 's/CLIPBOARD_STATUS=available/CLIPBOARD_STATUS=failed/' "$OUT"
    termux-clipboard-set <"$OUT" >/dev/null 2>&1 || true
  fi
else
  printf 'CLIPBOARD_STATUS=unavailable (termux-clipboard-set not found)\n' >>"$OUT"
fi

cat "$OUT"
exit "$COMMAND_EXIT_CODE"
