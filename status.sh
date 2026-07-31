#!/usr/bin/env bash
# Status of the run-plan.sh orchestrator. Safe to run any time.
LOGDIR="orchestrator-logs"

PID="$(pgrep -f '[r]un-plan.sh' | head -1)"
if [ -n "$PID" ]; then
  echo "RUNNING  pid $PID  elapsed $(ps -p "$PID" -o etime= | tr -d ' ')"
else
  echo "NOT RUNNING"
fi

echo
echo "--- phases ---"
grep -E '^phase [0-9]' "$LOGDIR/SUMMARY.txt" 2>/dev/null || echo "(none finished yet)"

echo
echo "--- current phase ---"
grep -a '^====\|^>> started\|^!!' "$LOGDIR/run.log" 2>/dev/null | tail -3

echo
echo "--- last activity ---"
if [ -f "$LOGDIR/run.log" ]; then
  echo "log last written: $(date -r "$LOGDIR/run.log" '+%H:%M:%S')  ($(du -h "$LOGDIR/run.log" | cut -f1))"
fi

echo
echo "--- commits so far ---"
git log --oneline "$(git rev-parse --abbrev-ref HEAD)" 2>/dev/null | head -5
