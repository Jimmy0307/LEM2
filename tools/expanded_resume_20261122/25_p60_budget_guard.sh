#!/usr/bin/env bash
# 2026-12-02: finite resource budget for the remaining 60/20/20 models (researcher instruction: no unlimited
# timeout, no retries). At the deadline: stop admitting NEW jobs (live control max_jobs=0); running jobs finish;
# nothing is killed; the idle driver stays alive so the autopilot does not relaunch it. Unfinished models are
# reported as RESOURCE_BLOCKED (budget), never retried. Launch detached (WMI) once.
set -u
RUN=/home/user/lem2_runs/protocol_602020_20261130
DEADLINE="2026-12-02T18:00:00+08:00"
LOG=/mnt/d/Desk/LEM2_expanded_resume/reports/p60_budget_guard.log
echo "$(date -Is) guard start; deadline $DEADLINE" >> "$LOG"
target=$(date -d "$DEADLINE" +%s)
while [ "$(date +%s)" -lt "$target" ]; do
  n=$(find "$RUN/checkpoints" -name 'seed*__*.json' | wc -l)
  if [ "$n" -ge 31248 ]; then echo "$(date -Is) complete ($n) before deadline; guard exit" >> "$LOG"; exit 0; fi
  sleep 300
done
cp "$RUN/ORCHESTRATOR_CONTROL.json" "$RUN/ORCHESTRATOR_CONTROL.before_budget.json"
printf '%s' '{"max_jobs": 0, "max_heavy": 0, "mem_budget_gb": 6.0, "mem_reserve_gb": 2.0}' > "$RUN/ORCHESTRATOR_CONTROL.json.tmp"
mv "$RUN/ORCHESTRATOR_CONTROL.json.tmp" "$RUN/ORCHESTRATOR_CONTROL.json"
n=$(find "$RUN/checkpoints" -name 'seed*__*.json' | wc -l)
printf '{"status": "RESOURCE_BUDGET_REACHED", "deadline": "%s", "decided_at_deadline": %s, "expected": 31248, "note": "no new jobs admitted; running jobs allowed to finish; remaining models RESOURCE_BLOCKED, not retried"}\n' "$DEADLINE" "$n" > "$RUN/P60_RESOURCE_BUDGET.json"
echo "$(date -Is) BUDGET REACHED: admission stopped at $n/31248" >> "$LOG"
