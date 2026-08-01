#!/usr/bin/env bash
#
# Orchestrator for .claude/plans/partitioned-shimmying-widget.md
#
# Runs each phase as its own headless `claude -p "/goal ..."` invocation, then
# audits it in a SEPARATE cold-context session before allowing the next phase.
#
# Why one process per phase: every `claude -p` starts with a fresh context
# window, so phase 7 is not competing for room with phase 1's transcript.
# Why a separate auditor: a session that just did the work will vouch for the
# work. A session with no memory of doing it has nothing to defend.
#
# Usage:
#   ./run-plan.sh              # run phases 1-7
#   ./run-plan.sh 3            # resume at phase 3
#   ./run-plan.sh 3 5          # run phases 3 through 5 only
#
# Stops immediately on the first failed audit and leaves the tree as-is for
# inspection. Logs land in orchestrator-logs/.

set -uo pipefail

PLAN=".claude/plans/partitioned-shimmying-widget.md"
LOGDIR="orchestrator-logs"
BRANCH="blitzprospector-rewrite"

START="${1:-1}"
END="${2:-7}"

# Override with CLAUDE_BIN=claude ./run-plan.sh if you want the other account.
CLAUDE_BIN="${CLAUDE_BIN:-skaled-claude}"

# pytest lives in backend/.venv, not on PATH. Spelling the interpreter out
# beats hoping each phase's agent rediscovers the venv on its own.
TEST_CMD="cd backend && .venv/bin/python -m pytest -q"
BUILD_CMD="npm --prefix frontend run build"

# Hard ceiling per phase so a runaway loop can't spin all night. Override with
# PHASE_TIMEOUT=7200 ./run-plan.sh
PHASE_TIMEOUT="${PHASE_TIMEOUT:-5400}"

TIMEOUT_BIN=""
if command -v timeout >/dev/null 2>&1; then
  TIMEOUT_BIN="timeout"
elif command -v gtimeout >/dev/null 2>&1; then
  TIMEOUT_BIN="gtimeout"
else
  echo ">> note: no timeout(1) found; phases will run without a time ceiling."
  echo ">> install with: brew install coreutils"
fi

# Injected into every session. The single biggest unattended failure mode is a
# command that never returns, so it is called out first and explicitly.
UNATTENDED="You are running UNATTENDED. No human is available to answer anything or to press Ctrl+C.

Never run a command that blocks forever. Specifically: no foreground servers, no 'docker compose up' without -d, no 'npm run dev' or 'vite', no watch or --watch modes, no 'tail -f', no pagers, and no git command that opens an editor. Long-running processes must be detached or backgrounded, polled for readiness with a bounded number of retries, and then shut down before you finish.

If you hit a decision a human would normally make, pick the most conservative reversible option, state clearly in your output what you chose and why, and keep going. Never stop to ask.

Do not claim a command succeeded without running it. Paste real output.

The backend has a virtualenv at backend/.venv. Run Python and pytest through it (backend/.venv/bin/python -m pytest -q), and install any new dependency into it (backend/.venv/bin/pip install <pkg>) as well as adding it to backend/requirements.txt. Bare 'pytest' and 'pip' are not on PATH."

# ---------------------------------------------------------------------------
# Goal conditions: what makes each phase "done".
# Phrased to demand pasted verbatim output, because the /goal evaluator is
# read-only -- it can only judge text already surfaced in the conversation.
# ---------------------------------------------------------------------------
GOALS=()

GOALS[1]="Phase 1 of $PLAN is complete: every Phase 1 checkbox is ticked in the plan file; backend/app/icp.py, llm.py, subindustry.py and blocklist.py are deleted; clients.py is now suppression.py with no client parameter; and you have pasted verbatim into this conversation (a) the full output of \`$TEST_CMD\` showing 0 failed and 0 errors, and (b) the output of \`grep -rn 'icp\\|llm\\|subindustry\\|blocklist' backend/app\` with a note on every remaining hit confirming it is not a live reference to a deleted module."

GOALS[2]="Phase 2 of $PLAN is complete: every Phase 2 checkbox ticked; User and Session tables exist in db.py; auth.py, routers/auth.py and routers/users.py exist; bcrypt is in requirements.txt; and you have written NEW tests covering bootstrap-creates-first-admin, bootstrap-refuses-when-users-exist, login success, login with wrong password, logout invalidating the session, an unauthenticated /api/* request returning 401, and a non-admin hitting an admin route returning 403 -- and pasted the verbatim \`$TEST_CMD\` output listing those new tests by name, all passing, 0 failed."

GOALS[3]="Phase 3 of $PLAN is complete: every Phase 3 checkbox ticked; backend/app/verifiers/ contains base.py, millionverifier.py, noop.py and __init__.py; both MillionVerifier instantiation sites in jobs.py now call get_verifier(); and you have written a NEW test proving that with MV_API_KEY unset the registry returns NoopVerifier and NO outbound HTTP request is made -- plus pasted verbatim \`$TEST_CMD\` output, 0 failed."

GOALS[4]="Phase 4 of $PLAN is complete: every Phase 4 checkbox ticked; the Settings table and admin-only /api/settings endpoint exist with env vars taking precedence over DB values; GET /api/jobs/{id}/leads is implemented and wired into the Pulls tab; the Manage-clients modal and header client dropdown are gone; and you have pasted verbatim (a) \`$TEST_CMD\` with 0 failed, (b) \`$BUILD_CMD\` completing with no errors, and (c) \`grep -rin 'client' frontend/src/App.jsx\` with a line-by-line note on each remaining hit confirming it is not the deleted agency client dimension."

GOALS[5]="Phase 5 of $PLAN is complete: every Phase 5 checkbox ticked; styles.css defines a coherent token set for color, spacing and typography; a working light/dark theme toggle exists and is applied across the search, results, job-status, login, settings and admin screens; the credits indicator reads from the existing blitz.py remaining-credits endpoint; and you have pasted verbatim \`$BUILD_CMD\` with no errors and \`$TEST_CMD\` with 0 failed.

Most of this phase already landed in a previous run. Read the **[audit 2026-08-01]** note in the plan file first -- it records exactly what was verified good (theme toggle, modal theming, credits badge, docs link) and the one thing that failed. Do not redo the working parts.

The outstanding work is the design-system checkbox, which was unticked for cause: roughly 45 hardcoded color literals remain in frontend/src/styles.css outside the :root token blocks -- .badge, .credits, .toast, .conn-card, .pill.*, .warn, .banner-*, .err all use raw rgba(59,130,246,...) / rgba(34,197,94,...) / rgba(240,97,109,...) / rgba(244,183,64,...) tuples, and .stop{background:#e5484d} plus .run.maxpool{background:#6d4bd8} are solid hex with NO dark-theme override at all. Introduce RGB-triplet tokens (e.g. --accent-rgb: 59,130,246) so alpha variants can be written as rgba(var(--accent-rgb), .15), define them under both :root and :root[data-theme=dark], and convert every one of those sites. Then prove it: paste the output of \`grep -nE '#[0-9a-fA-F]{3,8}|rgba?\\(' frontend/src/styles.css\` and account for every remaining hit -- only :root token definitions and rgba(var(--...)) forms are acceptable.

Also delete the dead .clientsel rules from styles.css: Phase 4 removed the client dropdown and no JSX references that class any more. Confirm with a grep over frontend/src/*.jsx.

Re-verify the theme visually after the conversion -- boot the backend and vite, drive both themes with Playwright, and confirm nothing regressed. Clean up any temp database, screenshots and servers when done."

GOALS[6]="Phase 6 of $PLAN is complete: every Phase 6 checkbox ticked; backend/app/export_profiles.py defines column mappings for Instantly, Smartlead and HubSpot; the optional profile= param is wired into routers/export.py and routers/jobs.py; an 'Export for...' dropdown sits beside the existing CSV/XLSX buttons; and you have written NEW tests asserting the exact output column headers for each of the three profiles and pasted verbatim \`$TEST_CMD\` output showing them passing, 0 failed."

GOALS[7]="Phase 7 of $PLAN is complete: every Phase 7 checkbox ticked AND every checkbox in the plan's Verification section ticked; backend/Dockerfile has a Node build stage and main.py serves the built frontend via StaticFiles; LICENSE (MIT) and CONTRIBUTING.md exist; README.md is rewritten for a self-hosting audience with a Roadmap section and embedded screenshots; and you have pasted verbatim (a) \`docker compose up --build -d\` followed by a bounded readiness poll and a curl of http://localhost:8000 returning the app HTML, then \`docker compose down\`, (b) \`grep -rni 'salesboutique\\|sales boutique\\|brent\\|tim 20\\|n8n' --exclude-dir=.git .\` returning nothing, (c) \`$TEST_CMD\` with 0 failed, and (d) an ls of docs/screenshots/ with README.md referencing each file.

CRITICAL: run docker compose detached (-d) and tear it down when done. Never run it in the foreground -- it does not exit and will hang this unattended run indefinitely.

The plan says to confirm some deletions with the user. There is no user available, so apply these decisions instead of asking: delete FIELD_TEST_KIT.md (it hardcodes a live client URL); delete PEOPLE_SDET_TEST.csv and filter-verification-test.csv; keep render.yaml and wrangler.jsonc but genericize every client-specific value in them; fold any still-useful technical content from docs/DEPLOY.md, docs/PORT_NOTES.md and docs/FILTER_MAP.md into README.md or CONTRIBUTING.md, then delete those three files. Record each of these decisions in your output.

If the screenshots cannot be captured because no browser tooling is available in this environment, do NOT block. Create docs/screenshots/ with a README.md placeholder in it explaining what still needs capturing, leave only the screenshot checkbox unticked, say so explicitly in your output, and treat the rest of Phase 7 as completable."

# ---------------------------------------------------------------------------
# Audit checks: what the cold auditor must independently prove.
# ---------------------------------------------------------------------------
CHECKS=()

CHECKS[1]="- backend/app/icp.py, llm.py, subindustry.py, blocklist.py no longer exist.
- No module in backend/ imports any of them. Prove with grep.
- backend/app/suppression.py exists; clients.py does not; no function there takes a client argument.
- RunConfig no longer has forcefit_industries, social_proof_map or social_proof_fallback.
- db.run_get no longer derives 'delivered' from counts['ICP_Passed_With_Email'], and App.jsx's funnel no longer renders the old ICP bucket keys.
- tests/test_icp.py is deleted.
- \`$TEST_CMD\` exits 0 with 0 failed. Run it yourself."

CHECKS[2]="- db.py defines User (with role and active) and Session (with expires_at) tables.
- auth.py exposes create_session, get_current_user and require_admin.
- bcrypt appears in backend/requirements.txt.
- main.py gates /api/* behind get_current_user, exempting /api/auth/* and /health.
- Tests exist AND FAIL LOUDLY if auth is bypassed. Verify by reading the test bodies: a test that only asserts a 200 on a happy path does not count. There must be explicit assertions of 401 for unauthenticated access and 403 for non-admin access to an admin route.
- \`$TEST_CMD\` exits 0 with 0 failed. Run it yourself and confirm the auth test names appear."

CHECKS[3]="- backend/app/verifiers/{base,millionverifier,noop,__init__}.py all exist.
- get_verifier returns NoopVerifier when MV_API_KEY is unset, MillionVerifier when set.
- grep jobs.py: zero remaining direct MillionVerifier() instantiations.
- A test proves no HTTP call is made with an empty key. Read the test body and confirm it actually asserts on a mocked transport rather than just calling the function.
- CONTRIBUTING.md documents how to add a provider.
- \`$TEST_CMD\` exits 0 with 0 failed. Run it yourself."

CHECKS[4]="- A Settings table and admin-gated /api/settings exist; confirm in code that a non-blank env var takes precedence over the DB row.
- GET /api/jobs/{id}/leads exists, paginates via offset/limit, and reads the persisted leads.jsonl.
- The Pulls tab renders results via the existing ResultsTable component.
- App.jsx contains no Manage-clients modal, no header client dropdown, and no Google-Sheet-connect section in the DNC modal.
- The preset UI copy says 'Saved Search', not 'Saved ICP presets'.
- jobs.py no longer surfaces a raw f\"{type(e).__name__}: {e}\" failure string.
- \`$TEST_CMD\` exits 0 and \`$BUILD_CMD\` completes with no errors. Run both yourself."

CHECKS[5]="- Run \`grep -nE '#[0-9a-fA-F]{3,8}|rgba?\\(' frontend/src/styles.css\` yourself. Every hit must be either a :root/:root[data-theme=dark] token definition or an rgba(var(--...)) form. A raw numeric tuple or bare hex in a normal rule is a FAIL. Pay specific attention to .badge, .credits, .toast, .conn-card, .pill.*, .warn, .banner-*, .err, .stop and .run.maxpool -- these were the documented offenders.
- .stop and .run.maxpool must have working values in BOTH themes, not just light.
- The dead .clientsel rules are gone from styles.css.
- styles.css defines reusable color/spacing/typography tokens rather than scattered literals; spot-check that components consume them.
- A theme toggle exists and both themes are actually applied to the login, settings and admin screens, not just the main search view.
- The credits indicator calls the existing remaining-credits endpoint in blitz.py; confirm it is not hardcoded or faked.
- README.md links the /docs OpenAPI page.
- \`$BUILD_CMD\` completes with no errors and \`$TEST_CMD\` exits 0. Run both yourself."

CHECKS[6]="- backend/app/export_profiles.py defines Instantly, Smartlead and HubSpot column mappings.
- routers/export.py and routers/jobs.py both accept the optional profile= param, and an unknown profile is rejected rather than silently ignored.
- Tests assert exact header rows per profile. Read the test bodies and confirm the expected headers are spelled out literally, not computed from the same mapping the code uses -- a test that derives its expectation from the implementation proves nothing.
- \`$TEST_CMD\` exits 0 with 0 failed. Run it yourself."

CHECKS[7]="- backend/Dockerfile has a Node stage running npm ci && npm run build and copies dist/ into the Python image.
- main.py mounts StaticFiles(html=True) AFTER all /api routers.
- LICENSE (MIT) and CONTRIBUTING.md exist and are non-trivial.
- README.md has a quick start, a feature list, a Roadmap section, and image references that resolve to real files in docs/screenshots/. Confirm each referenced file exists on disk.
- \`grep -rni 'salesboutique\\|sales boutique\\|brent\\|tim 20\\|n8n' --exclude-dir=.git .\` returns nothing. Run it yourself.
- package.json and frontend/package.json are renamed and package-lock.json is regenerated, not hand-edited.
- \`docker compose up --build -d\` reaches a healthy container and http://localhost:8000 serves the app. Run it yourself DETACHED, curl the root, then \`docker compose down\`. Never run it in the foreground.
- The screenshot checkbox may legitimately remain unticked if no browser tooling exists here; that alone is not a FAIL, provided docs/screenshots/ has a placeholder explaining what is missing. Every other check is still mandatory.
- \`$TEST_CMD\` exits 0 with 0 failed."

# ---------------------------------------------------------------------------

mkdir -p "$LOGDIR"

# Fail before the branch dance if the binary is wrong -- cheapest possible
# failure, and the one you'd most hate to discover two hours from now.
if ! command -v "$CLAUDE_BIN" >/dev/null 2>&1; then
  echo "!! '$CLAUDE_BIN' not found on PATH." >&2
  echo "!! fix the name, or run: CLAUDE_BIN=claude $0 $START $END" >&2
  exit 1
fi
echo ">> using $CLAUDE_BIN ($(command -v "$CLAUDE_BIN"))"

if ! git rev-parse --verify "$BRANCH" >/dev/null 2>&1; then
  echo ">> creating branch $BRANCH"
  git checkout -b "$BRANCH" || exit 1
else
  git checkout "$BRANCH" || exit 1
fi

# Our own logs would otherwise register as untracked changes and trip the
# dirty-tree guard below, and get swept into the per-phase commits by `git add
# -A`. Excluded locally via .git/info/exclude so the tracked .gitignore is
# left alone.
EXCLUDE_FILE=".git/info/exclude"
if [ -f "$EXCLUDE_FILE" ] && ! grep -qxF "$LOGDIR/" "$EXCLUDE_FILE"; then
  echo "$LOGDIR/" >> "$EXCLUDE_FILE"
  echo ">> added $LOGDIR/ to $EXCLUDE_FILE"
fi

DIRTY="$(git status --porcelain)"
if [ -n "$DIRTY" ]; then
  echo "!! working tree is dirty. Commit or stash first:" >&2
  echo "$DIRTY" >&2
  exit 1
fi

# Wraps a claude invocation with the time ceiling if one is available.
claude_run() {
  if [ -n "$TIMEOUT_BIN" ]; then
    "$TIMEOUT_BIN" "${PHASE_TIMEOUT}s" "$CLAUDE_BIN" "$@"
  else
    "$CLAUDE_BIN" "$@"
  fi
}

run_phase() {
  local n="$1"
  local rc=0
  echo
  echo "==================== PHASE $n : EXECUTE ===================="
  echo ">> started $(date '+%Y-%m-%d %H:%M:%S')"

  claude_run -p "/goal ${GOALS[$n]}" \
    --output-format stream-json --verbose \
    --dangerously-skip-permissions \
    --append-system-prompt "$UNATTENDED" \
    2>&1 | tee "$LOGDIR/phase-$n-execute.jsonl" || rc=$?

  if [ "$rc" -eq 124 ]; then
    echo "!! phase $n hit the ${PHASE_TIMEOUT}s ceiling and was killed." >&2
  elif [ "$rc" -ne 0 ]; then
    echo "!! phase $n exited $rc." >&2
  fi

  # Deliberately never fatal: the audit decides whether the work is real,
  # not the exit code. A timed-out phase may still have finished the work.
  return 0
}

audit_phase() {
  local n="$1"
  local log="$LOGDIR/phase-$n-audit.log"
  echo
  echo "==================== PHASE $n : AUDIT ======================"

  claude_run -p "You are an independent auditor. You did not do this work and have no memory of it. Be adversarial: your job is to find the gap, not to confirm the happy path.

Audit Phase $n of $PLAN against the actual state of this repository.

Checks you must substantiate:
${CHECKS[$n]}

Rules:
- Verify everything yourself by running commands and reading files. A ticked checkbox in the plan file is a CLAIM, not evidence. Ignore the checkboxes entirely when deciding.
- For each check, name the command you ran and quote its real output.
- Where a check concerns tests, read the test bodies. Tests that assert nothing meaningful, are skipped, are xfail, or that assert against the implementation's own output do not count as coverage.
- If any check fails, or you cannot obtain evidence for it, the verdict is FAIL. Absence of evidence is FAIL, not PASS.
- Untick any checkbox in $PLAN you were unable to substantiate, and list what is missing.

End your reply with exactly one line, either:
VERDICT: PASS
or
VERDICT: FAIL" \
    --dangerously-skip-permissions \
    --append-system-prompt "$UNATTENDED" \
    2>&1 | tee "$log" || true

  # Trailing verdict only, so a mid-response mention of the word can't spoof it.
  tail -n 5 "$log" | grep -qE '^VERDICT: PASS[[:space:]]*$'
}

# A dropped connection leaves no verdict line at all, which is indistinguishable
# from a rejection by the exit status alone. Retry once in that case only --
# an explicit "VERDICT: FAIL" is a real judgement and must never be retried away.
audit_phase_with_retry() {
  local n="$1"
  local log="$LOGDIR/phase-$n-audit.log"

  if audit_phase "$n"; then
    return 0
  fi

  if grep -qE '^VERDICT: FAIL[[:space:]]*$' "$log"; then
    return 1   # genuine rejection; respect it
  fi

  echo
  echo ">> phase $n audit produced no verdict (likely a dropped connection)." >&2
  echo ">> retrying the audit once." >&2
  cp "$log" "$LOGDIR/phase-$n-audit.attempt1.log"
  audit_phase "$n"
}

SUMMARY="$LOGDIR/SUMMARY.txt"
{
  echo "run started $(date '+%Y-%m-%d %H:%M:%S')"
  echo "phases $START-$END via $CLAUDE_BIN, ${PHASE_TIMEOUT}s ceiling per phase"
  echo
} >> "$SUMMARY"

for n in $(seq "$START" "$END"); do
  run_phase "$n"

  if audit_phase_with_retry "$n"; then
    git add -A
    git commit -q -m "Phase $n complete" || echo ">> nothing to commit for phase $n"
    echo ">> phase $n PASSED and committed"
    echo "phase $n PASS  $(date '+%H:%M:%S')  $(git rev-parse --short HEAD)" >> "$SUMMARY"
  else
    echo
    echo "!! phase $n FAILED audit. Stopping." >&2
    echo "phase $n FAIL  $(date '+%H:%M:%S')  -- stopped here" >> "$SUMMARY"
    echo "!! read $LOGDIR/phase-$n-audit.log, then re-run: $0 $n" >&2
    echo "!! phase $n's work is left UNCOMMITTED in the tree for inspection." >&2
    {
      echo
      echo "--- last 40 lines of the failing audit ---"
      tail -n 40 "$LOGDIR/phase-$n-audit.log"
    } >> "$SUMMARY"
    exit 1
  fi
done

{
  echo
  echo "all requested phases passed. unticked items remaining:"
  grep -nE '^[[:space:]]*(-|[0-9]+\.) \[ \]' "$PLAN" || echo "none -- plan fully ticked."
  echo "run finished $(date '+%Y-%m-%d %H:%M:%S')"
} >> "$SUMMARY"

echo
echo ">> phases $START-$END complete."
echo ">> summary: $SUMMARY"
echo ">> unticked items remaining in the plan:"
grep -nE '^[[:space:]]*(-|[0-9]+\.) \[ \]' "$PLAN" || echo ">> none -- plan fully ticked."
