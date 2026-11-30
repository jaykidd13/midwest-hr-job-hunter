#!/usr/bin/env bash
# TASK 01 runner. Builds an isolated git worktree from the pushed feature branch,
# applies the fail-closed patch, verifies, and commits LOCALLY only when the full
# suite passes. It never pushes, merges, resets, cleans or checks out anything in
# the preserved checkout (only fetched refs and git worktree metadata are added).
HR="$HOME/Midwest-HR-Job-Hunter/midwest_hr_job_hunter"
WT="$HOME/Midwest-HR-Job-Hunter/_task01_actionable_shortlist"
BR="feat/actionable-shortlist-20261130"
SC="scratch/task01-apply-20261130"
EXPECTED_MAIN="b515e520d86924c4f3c94c21042d553dfc13cfaa"
stop() { echo "BLOCKED: $*"; exit 1; }

echo "== TASK 01 RUN $(date -Is)  python $(python --version 2>&1)"
echo "== PRESERVED CHECKOUT (read-only evidence)"
git -C "$HR" rev-parse --show-toplevel || stop "preserved checkout not found at $HR"
HEAD_BEFORE="$(git -C "$HR" rev-parse HEAD)"
STATUS_BEFORE="$(git -C "$HR" status --porcelain)"
echo "branch: $(git -C "$HR" rev-parse --abbrev-ref HEAD)  head: $HEAD_BEFORE"
echo "$STATUS_BEFORE" | head -n 10
DB_BEFORE="$(sha256sum "$HR/jobs.db" 2>/dev/null | cut -d' ' -f1)"
echo "jobs.db sha256 before: ${DB_BEFORE:-<no jobs.db at preserved checkout>}"

echo "== FETCH (refs only)"
git -C "$HR" fetch origin main "$BR" "$SC" 2>&1 | tail -n 6
MAIN_SHA="$(git -C "$HR" rev-parse origin/main)"
echo "origin/main: $MAIN_SHA"
[ "$MAIN_SHA" = "$EXPECTED_MAIN" ] || echo "WARNING: origin/main differs from audited $EXPECTED_MAIN"
MB="$(git -C "$HR" merge-base origin/main "origin/$BR")"
echo "feature branch merge-base with main: $MB"
[ "$MB" = "$MAIN_SHA" ] || stop "feature branch is not based on current origin/main; ask for a rebase"
[ ! -e "$WT" ] || stop "$WT already exists; remove it deliberately before re-running"
git -C "$HR" show "origin/$SC:tools/apply_task01_shortlist.py" > /tmp/apply_task01_shortlist.py || stop "patch script missing on $SC"

echo "== WORKTREE"
git -C "$HR" worktree add -b "$BR" "$WT" "origin/$BR" 2>&1 | tail -n 4
cd "$WT" || stop "worktree was not created"
git log --oneline -3
[ -z "$(git status --porcelain)" ] || stop "worktree is not clean"

echo "== APPLY PATCH (fail-closed)"
python /tmp/apply_task01_shortlist.py || stop "patch did not apply; nothing was written"
git diff --stat

echo "== COMPILE"
python -m compileall -q app.py dashboard_queues.py tools; echo "compile exit=$?"

echo "== FOCUSED TESTS (new + touched)"
python -m unittest discover -s tools -p 'test_dashboard_actionable_shortlist.py' -v 2>&1 | tail -n 45
echo "new-suite exit=${PIPESTATUS[0]}"
for pattern in test_dashboard_workflow_filters.py test_dashboard_newest_sort.py test_posting_age.py; do
  python -m unittest discover -s tools -p "$pattern" 2>&1 | tail -n 4
  echo "$pattern exit=${PIPESTATUS[0]}"
done

echo "== FULL SUITE"
START="$(date +%s)"
python -m unittest discover -s tools -p 'test_*.py' > /tmp/task01_full.txt 2>&1
FULL=$?
END="$(date +%s)"
grep -E '^(Ran [0-9]+ tests|OK|FAILED)' /tmp/task01_full.txt
grep -E '^(FAIL|ERROR):' /tmp/task01_full.txt | head -n 40
echo "full-suite exit=$FULL elapsed=$((END-START))s"

echo "== PRESERVATION EVIDENCE"
echo "jobs.db in worktree: $(ls "$WT/jobs.db" 2>&1 | head -n 1)"
DB_AFTER="$(sha256sum "$HR/jobs.db" 2>/dev/null | cut -d' ' -f1)"
echo "jobs.db sha256 after:  ${DB_AFTER:-<none>}  unchanged=$([ "$DB_BEFORE" = "$DB_AFTER" ] && echo yes || echo NO)"
echo "preserved HEAD unchanged=$([ "$(git -C "$HR" rev-parse HEAD)" = "$HEAD_BEFORE" ] && echo yes || echo NO)"
echo "preserved status unchanged=$([ "$(git -C "$HR" status --porcelain)" = "$STATUS_BEFORE" ] && echo yes || echo NO)"

echo "== COMMIT (local only, never pushed)"
if [ "$FULL" -eq 0 ]; then
  git add app.py dashboard_queues.py templates/index.html tools/test_dashboard_workflow_filters.py tools/test_dashboard_actionable_shortlist.py
  git commit -q -m "Make the default dashboard an actionable shortlist with explicit verification queues" && echo committed
  git log --oneline -3
  git diff --stat origin/main...HEAD
else
  echo "NOT COMMITTED: full suite failed. Worktree left in place for diagnosis: $WT"
fi
git worktree list
