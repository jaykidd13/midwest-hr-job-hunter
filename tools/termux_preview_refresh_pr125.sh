#!/usr/bin/env bash
# Launch the mobile-first HR Job Hunter preview in an isolated worktree and DB snapshot.
# Original repo, original DB, existing preview worktrees, and port 5055 remain untouched.

set +e
OUT="$HOME/.hrjh_mobile_preview_pr125_output.$$"
trap 'rm -f "$OUT"' EXIT

(
  set -euo pipefail

  REPO="$HOME/Midwest-HR-Job-Hunter/midwest_hr_job_hunter"
  WORKTREE="$HOME/hrjh-mobile-preview-pr125-20261214"
  CACHE="$HOME/.cache/hrjh-mobile-preview-pr125-20261214"
  SOURCE_DB="${HR_JOB_HUNTER_DB_PATH:-$REPO/jobs.db}"
  PREVIEW_DB="$WORKTREE/jobs.refresh.db"
  PORT=5059

  [ -d "$REPO/.git" ] || [ -f "$REPO/.git" ] || {
    echo "BLOCKED: expected HR Job Hunter repository not found at $REPO"
    exit 2
  }
  [ -f "$SOURCE_DB" ] || {
    echo "BLOCKED: local jobs.db not found at $SOURCE_DB"
    exit 2
  }
  if curl -fsS "http://127.0.0.1:$PORT/" >/dev/null 2>&1; then
    echo "BLOCKED: port $PORT already has an HTTP service."
    exit 2
  fi

  mkdir -p "$(dirname "$CACHE")"
  mkdir -p "$CACHE"

  echo "=== FETCH MOBILE PREVIEW PR #125 ==="
  git -C "$REPO" fetch origin pull/125/head:refs/remotes/origin/pr-125

  echo
  echo "=== CREATE OR SAFELY REFRESH ISOLATED WORKTREE ==="
  if [ -e "$WORKTREE" ]; then
    [ -f "$WORKTREE/.git" ] || {
      echo "BLOCKED: expected an existing Git worktree at $WORKTREE; refusing to alter it."
      exit 2
    }
    git -C "$WORKTREE" diff --quiet && git -C "$WORKTREE" diff --cached --quiet || {
      echo "BLOCKED: existing preview worktree has tracked changes; preserving it."
      exit 2
    }
    git -C "$WORKTREE" status --porcelain --untracked-files=all |
      while IFS= read -r line; do
        case "$line" in
          "?? jobs.refresh.db"|"?? jobs.refresh.db-"*|"?? __pycache__/"*) ;;
          *) echo "BLOCKED: unexpected existing preview worktree content: $line"; exit 3 ;;
        esac
      done
    STATUS_RC=$?
    [ "$STATUS_RC" -eq 0 ] || exit "$STATUS_RC"
    rm -f "$PREVIEW_DB" "$PREVIEW_DB-journal" "$PREVIEW_DB-wal" "$PREVIEW_DB-shm"
    git -C "$WORKTREE" checkout --detach refs/remotes/origin/pr-125
    echo "WORKTREE_RECOVERY=reused_existing_isolated_worktree"
  else
    git -C "$REPO" worktree add --detach "$WORKTREE" refs/remotes/origin/pr-125
    echo "WORKTREE_RECOVERY=created_new_isolated_worktree"
  fi
  git -C "$WORKTREE" rev-parse --short HEAD

  echo
  echo "=== CREATE CONSISTENT DATABASE SNAPSHOT ==="
  python - "$SOURCE_DB" "$PREVIEW_DB" <<'PY'
import sqlite3
import sys
source_path, target_path = sys.argv[1:3]
source = sqlite3.connect("file:" + source_path + "?mode=ro", uri=True)
target = sqlite3.connect(target_path)
try:
    source.backup(target)
    result = target.execute("PRAGMA integrity_check").fetchone()[0]
    print("DATABASE_INTEGRITY=" + str(result))
    if result != "ok":
        raise SystemExit("Database snapshot failed integrity verification.")
finally:
    target.close()
    source.close()
PY

  echo
  echo "=== START MOBILE PREVIEW ON PORT 5059 ==="
  RUN_ID="$(date +%Y%m%d-%H%M%S)-$"
  LOG="$CACHE/flask-${RUN_ID}.log"
  PIDFILE="$CACHE/app-${RUN_ID}.pid"
  (
    cd "$WORKTREE"
    HR_JOB_HUNTER_DB_PATH="$PREVIEW_DB" \
      python -c 'import app; app.init_db(); app.app.run(host="127.0.0.1", port=5059, debug=False)' \
      >"$LOG" 2>&1
  ) &
  APP_PID=$!
  printf '%s\n' "$APP_PID" > "$PIDFILE"

  sleep 3
  if ! kill -0 "$APP_PID" 2>/dev/null; then
    echo "ERROR: mobile preview Flask process did not stay running."
    cat "$LOG" 2>/dev/null || true
    exit 1
  fi
  curl -fsS "http://127.0.0.1:$PORT/" >/dev/null

  echo "=== FLASK STARTUP LOG ==="
  cat "$LOG"
  echo
  echo "PREVIEW_STATUS=RUNNING"
  echo "PREVIEW_URL=http://127.0.0.1:$PORT/"
  echo "PREVIEW_DB=$PREVIEW_DB"
  echo "PREVIEW_LOG=$LOG"
  echo "PREVIEW_PIDFILE=$PIDFILE"
  echo "NEXT_STEP=Open the preview URL on your phone and inspect the shortlist before scanning."
  echo "SAFETY=Original jobs.db, original worktree, other previews, and port 5055 were not changed."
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
