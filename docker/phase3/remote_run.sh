#!/bin/bash
# Phase 3 remote launcher (run on the REMOTE host only; large datasets are never run on the local workstation).
#
#   docker/phase3/remote_run.sh <stage> <out_dir>
#   stages, in order:  build | fetch | acceptance | pilot | full | assemble | package
#
# Repo mounted read-only at /work, <out_dir> read-write at /out.  Every stage except `fetch` runs with
# --network none.  Resources come from the contract (phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json):
#   P3_CPUS (default 16) / P3_MEMORY (default 64g) for the container; Spark master local[P3_CPUS].
# Exit codes: 0 ok, 1 step failed, 2 usage / refused, 3 too many failed tasks (stop rule).
set -u
STAGE=${1:?stage}; OUT=$(realpath -m "${2:?out_dir}")
REPO=$(cd "$(dirname "$0")/../.." && pwd)
case "$OUT/" in "$REPO"/*) echo "output dir must be outside the repo" >&2; exit 2;; esac
TAG=${LEM2_PHASE3_IMAGE_TAG:-lem2-phase3:v1-20261203}
CPUS=${P3_CPUS:-16}; MEM=${P3_MEMORY:-64g}
CONTRACT=/work/phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json
MANIFEST=/work/docs/research/phase3_20261203/DATASET50_MANIFEST.csv
ACC_MANIFEST=/work/phase3/remote/ACCEPTANCE_MANIFEST.csv
COMMIT=$(git -C "$REPO" rev-parse HEAD)
[ -z "$(git -C "$REPO" status --porcelain)" ] || { echo "refusing: repo tree is not clean" >&2; exit 2; }
mkdir -p "$OUT/logs"

run() {  # run <network: none|bridge> <timeout_s> <label> <cmd...>
  local NET=$1 TO=$2 LABEL=$3; shift 3
  docker run --rm --init --name "lem2p3-${LABEL}-$$" --cpus "$CPUS" --memory "$MEM" --memory-swap "$MEM" \
    --pids-limit 4096 --network "$NET" -v "$REPO":/work:ro -v "$OUT":/out:rw \
    -e LEM2_COMMIT="$COMMIT" -e LEM2_PHASE3_IMAGE="$TAG" -e PYTHONHASHSEED=0 -e SPARK_LOCAL_IP=127.0.0.1 \
    "$TAG" timeout -s KILL "$TO" "$@" 2>&1 | tee "$OUT/logs/${LABEL}.log"
  return "${PIPESTATUS[0]}"
}

case "$STAGE" in
  build)
    docker build -t lem2-spark:4.0.5-20261202 "$REPO/docker/spark" && \
    docker build --build-arg BASE=lem2-spark:4.0.5-20261202 -t "$TAG" "$REPO/docker/phase3" && \
    docker image inspect "$TAG" --format '{{.Id}}' | tee "$OUT/IMAGE_ID.txt" ;;
  fetch)       # the ONLY networked stage: downloads + raw SHA verification + fixed cohort + F6 check
    run bridge 21600 fetch python -m phase3.fetch --manifest "$MANIFEST" --cache /out/cache \
      --registry-out /out/FEATURE_BUDGET_REGISTRY.csv ;;
  acceptance)  # golden fixtures + Spark backend tests, then Phase 3 invariance / resume / parity gates
    run none 3600 acc_tests python -m pytest -p no:cacheprovider -q tests/test_phase3.py tests/test_spark_backend.py && \
    run none 7200 acc_golden python -m engines.spark.golden_parity --parts lem2 invariance shuffled resume \
      --out-dir /out/acceptance/golden --ckpt-root /out/acceptance/golden_ckpt && \
    run none 14400 acc_phase3 python -m phase3.acceptance --contract "$CONTRACT" --manifest "$ACC_MANIFEST" \
      --cache /out/cache --out /out/acceptance ;;
  pilot|full)  # refused by phase3.spark_driver unless /out/acceptance/ACCEPTANCE_RECORD.json says ACCEPTANCE_PASS
    run none 1209600 "$STAGE" python -m phase3.spark_driver --contract "$CONTRACT" --stage "$STAGE" \
      --manifest "$MANIFEST" --run "/out/$STAGE" --cache /out/cache ;;
  assemble)
    R=${3:-pilot}
    run none 21600 "assemble_$R" python -m phase3.assemble "/out/$R" "/out/results_$R" \
      --hist /work/phase3/data/HISTORICAL_REFERENCE_PILOT.csv.gz && \
    run none 21600 "stats_$R" python -m phase3.stats results "/out/results_$R" "/out/results_$R/statistics" ;;
  package)     # results bundle (aggregates only) + SHA256SUMS; per-row evidence stays in the archive
    R=${3:-pilot}
    ( set -eo pipefail
      cd "$OUT"
      tar --sort=name --mtime='2026-12-03 00:00Z' --owner=0 --group=0 -czf "evidence_${R}.tar.gz" "$R"
      sha256sum "evidence_${R}.tar.gz" > "evidence_${R}.tar.gz.sha256"
      cd "results_$R"
      cp ../FEATURE_BUDGET_REGISTRY.csv ../IMAGE_ID.txt "../evidence_${R}.tar.gz.sha256" .
      if [ -d "../$R/STOP" ]; then rm -rf STOP_MARKERS; cp -r "../$R/STOP" STOP_MARKERS; fi
      find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS ) || exit 1 ;;
  *) echo "unknown stage $STAGE" >&2; exit 2 ;;
esac
