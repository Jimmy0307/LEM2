#!/bin/bash
# Phase 3 V3 launcher (Amendment A5). V3 commit mounted read-only at /work.
# V3.1 hotfix (2026-12-11): default image lem2-phase3:v31-git-20261211 = the V2 image + git only (docker/phase3/
# Dockerfile.v31; identical Python environment). The acceptance stage refuses an image without git.
# The V2 launcher docker/phase3/remote_run.sh is kept unchanged for V2 reproduction.
#
#   docker/phase3/remote_run_v3.sh <stage> <out_dir> [arg]
#   stages:  acceptance [V2_RUN_DIR] | oom_drill | audit_v2 V2_RUN_DIR | pilot | full | assemble [run] | package [run]
#
# Formal stages (pilot / full) are refused by phase3.scheduler unless $OUT/acceptance_v3/ACCEPTANCE_RECORD.json is an
# ACCEPTANCE_PASS for exactly this commit, params SHA, execution version and contract.
# A V2 run directory is only ever mounted READ-ONLY (/v2ro); the audit writes to $OUT/v2_audit.
# Exit codes: 0 ok, 1 step failed, 2 usage / refused, 3 stop rule (>5% failed tasks), 4 circuit breaker open
# (diagnose, then rerun with LEM2_DIAGNOSIS_ACK=/out/<ack.json>), 75 operator stop.
set -u
STAGE=${1:?stage}; OUT=$(realpath -m "${2:?out_dir}")
REPO=$(cd "$(dirname "$0")/../.." && pwd)
case "$OUT/" in "$REPO"/*) echo "output dir must be outside the repo" >&2; exit 2;; esac
TAG=${LEM2_PHASE3_IMAGE_TAG:-lem2-phase3:v31-git-20261211}
CPUS=${P3_CPUS:-16}; MEM=${P3_MEMORY:-64g}
CONTRACT=/work/phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json
MANIFEST=/work/docs/research/phase3_20261203/DATASET50_MANIFEST.csv
ACC_MANIFEST=/work/phase3/remote/ACCEPTANCE_MANIFEST.csv
COMMIT=$(git -C "$REPO" rev-parse HEAD)
[ -z "$(git -C "$REPO" status --porcelain)" ] || { echo "refusing: repo tree is not clean" >&2; exit 2; }
mkdir -p "$OUT/logs"
EXTRA_MOUNT=()
# git metadata outside the checkout (a `git worktree`): mount it read-only at the same path so git works in /work
GIT_COMMON=$(git -C "$REPO" rev-parse --path-format=absolute --git-common-dir)
GIT_MOUNT=()
case "$GIT_COMMON/" in "$REPO"/*) ;; *) GIT_MOUNT=(-v "$GIT_COMMON":"$GIT_COMMON":ro);; esac

run() {  # run <timeout_s> <label> <cmd...>   (always --network none)
  # V3.1 (D3): the batch deadline is exported to the container; when `timeout` fires (124 TERM, 137 KILL) the exit is
  # recorded in $OUT/BATCH_DEADLINES.jsonl, which lets the next invocation verify that the deadline (and not a crash or
  # an OOM kill) interrupted a job, so the interrupted arm attempt does not consume its retry. Limits are unchanged.
  local TO=$1 LABEL=$2 DL RC; shift 2
  DL=$(( $(date +%s) + TO ))
  # batch logs are appended, never overwritten: an earlier batch's log is deadline evidence (V3.1)
  printf '=== %s start %s commit %s deadline_epoch %s ===\n' "$LABEL" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$COMMIT" "$DL" >> "$OUT/logs/${LABEL}.log"
  docker run --rm --init --name "lem2p3v3-${LABEL}-$$" --cpus "$CPUS" --memory "$MEM" --memory-swap "$MEM" \
    --pids-limit 4096 --network none -v "$REPO":/work:ro -v "$OUT":/out:rw "${GIT_MOUNT[@]}" "${EXTRA_MOUNT[@]}" \
    -e LEM2_COMMIT="$COMMIT" -e LEM2_PHASE3_IMAGE="$TAG" -e PYTHONHASHSEED=0 -e PYTHONDONTWRITEBYTECODE=1 \
    -e LEM2_V3_TEST_CACHE=/out/cache -e LEM2_OOM_DRILL="${LEM2_OOM_DRILL:-0}" \
    -e LEM2_BATCH_DEADLINE_EPOCH="$DL" -e LEM2_BATCH_DEADLINE_LOG=/out/BATCH_DEADLINES.jsonl \
    -e LEM2_REQUIRE_GIT="${LEM2_REQUIRE_GIT:-0}" -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory \
    -e GIT_CONFIG_VALUE_0=/work \
    -w /work "$TAG" timeout -s TERM -k 300 "$TO" "$@" 2>&1 | tee -a "$OUT/logs/${LABEL}.log"
  RC=${PIPESTATUS[0]}
  if [ "$RC" = 124 ] || [ "$RC" = 137 ]; then
    printf '{"source":"LAUNCHER","label":"%s","deadline_epoch":%d,"rc":%d,"ended_epoch":%d,"ended_utc":"%s","commit":"%s"}\n' \
      "$LABEL" "$DL" "$RC" "$(date +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$COMMIT" >> "$OUT/BATCH_DEADLINES.jsonl"
  fi
  return "$RC"
}

ACK=()
[ -n "${LEM2_DIAGNOSIS_ACK:-}" ] && ACK=(--diagnosis-ack "$LEM2_DIAGNOSIS_ACK")

case "$STAGE" in
  acceptance)
    V2ARG=()
    if [ -n "${3:-}" ]; then EXTRA_MOUNT=(-v "$(realpath "$3")":/v2ro:ro); V2ARG=(--v2-run /v2ro); fi
    # git is required here: the fingerprint / declared-equivalence tests must not be skipped (V3.1 hotfix)
    docker image inspect "$TAG" >/dev/null 2>&1 \
      || { echo "refusing: image $TAG not found (build docker/phase3/Dockerfile.v31, runbook step 3)" >&2; exit 2; }
    docker run --rm --network none -v "$REPO":/work:ro "${GIT_MOUNT[@]}" -e GIT_CONFIG_COUNT=1 \
      -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/work -w /work "$TAG" \
      sh -c 'git --version && cat /opt/phase3-lock/git-version.txt 2>/dev/null; test "$(git rev-parse HEAD)" = "$1"' \
      sh "$COMMIT" >> "$OUT/logs/v3_tests.log" 2>&1 \
      || { echo "refusing: image $TAG has no git, or git cannot read $REPO at $COMMIT (build docker/phase3/Dockerfile.v31)" >&2; exit 2; }
    LEM2_REQUIRE_GIT=1 run 7200 v3_tests python -m pytest -p no:cacheprovider -q -rs tests/test_phase3.py tests/test_phase3_v3_exact.py \
      tests/test_phase3_v3_scheduler.py tests/test_phase3_v3_integration.py tests/test_phase3_v3_remote_audit.py \
      tests/test_phase3_v31_audit_recovery.py tests/test_phase3_v31_stage_profile.py tests/test_phase3_v31_cost_registry.py \
      tests/test_phase3_v31_defect_dotted_cache.py && \
    run 21600 v3_acceptance python -m phase3.acceptance_v3 --contract "$CONTRACT" --manifest "$ACC_MANIFEST" \
      --cache /out/cache --out /out/acceptance_v3 "${V2ARG[@]}" ;;
  oom_drill)   # real kernel OOM kill inside a 1 GB container -> OOM_KILLED -> breaker -> ack -> retry
    MEM=1g CPUS=2 LEM2_OOM_DRILL=1 run 1800 v3_oom_drill python -m pytest -p no:cacheprovider -q \
      tests/test_phase3_v3_scheduler.py -k real_cgroup_oom ;;
  audit_v2)    # read-only compatibility audit of the archived V2 checkpoints (decisions Q2 / Q9)
    EXTRA_MOUNT=(-v "$(realpath "${3:?V2 run dir}")":/v2ro:ro)
    # V3.1: LEM2_AUDIT_ARGS passes audit flags through (e.g. "--legacy-producer-commit 528afd9e --status-only",
    # "--workers 1"); the 24 h batch limit (run 86400) and every timeout are unchanged. Resume = same command.
    read -r -a AUDIT_EXTRA <<< "${LEM2_AUDIT_ARGS:-}"
    run 86400 v3_audit_v2 python -m phase3.checkpoint_audit /v2ro /out/v2_audit --cache /out/cache --sample 32 \
      --resume-test --contract "$CONTRACT" "${AUDIT_EXTRA[@]}" ;;
  pilot|full)
    run 2419200 "v3_$STAGE" python -m phase3.scheduler --contract "$CONTRACT" --stage "$STAGE" \
      --manifest "$MANIFEST" --run "/out/v3_$STAGE" --cache /out/cache "${ACK[@]}" ;;
  assemble)
    R=${3:-pilot}
    run 21600 "v3_assemble_$R" python -m phase3.assemble "/out/v3_$R" "/out/v3_results_$R" \
      --hist /work/phase3/data/HISTORICAL_REFERENCE_PILOT.csv.gz && \
    run 21600 "v3_stats_$R" python -m phase3.stats results "/out/v3_results_$R" "/out/v3_results_$R/statistics" ;;
  package)
    R=${3:-pilot}
    ( set -eo pipefail
      cd "$OUT"
      tar --sort=name --mtime='2026-12-07 00:00Z' --owner=0 --group=0 -czf "v3_evidence_${R}.tar.gz" "v3_$R"
      sha256sum "v3_evidence_${R}.tar.gz" > "v3_evidence_${R}.tar.gz.sha256"
      cd "v3_results_$R"
      cp "../v3_$R/scheduler/PROGRESS.json" ../v3_$R/scheduler/SCHEDULER_SUMMARY_*.json "../v3_evidence_${R}.tar.gz.sha256" .
      [ -f ../IMAGE_ID.txt ] && cp ../IMAGE_ID.txt .
      if [ -d "../v3_$R/STOP" ]; then rm -rf STOP_MARKERS; cp -r "../v3_$R/STOP" STOP_MARKERS; fi
      find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS ) || exit 1 ;;
  *) echo "unknown stage $STAGE" >&2; exit 2 ;;
esac
