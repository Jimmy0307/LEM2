#!/bin/bash
# Full Spark evidence run (fixtures only), WSL host side.
#
#   docker/spark/evidence_run.sh <out_dir (new or empty, outside the repo)> <build_log_host_path>
#
# Order: versions -> pytest -> primitive parity -> E5 golden/trace parity (+ invariance, shuffled order, intra-model
# resume) -> E4 uninterrupted -> E4 kill/stop + resume -> measurements (only if every parity step passed) -> assemble.
# Every step runs in a fresh container via run_spark.sh (local[2], --memory 4g, --cpus 2, --network none).
# Exit status: 0 only if every parity / resume step and the assembly succeeded.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$(realpath -m "$1"); BUILD_LOG=$2
R="$HERE/run_spark.sh"
TAG=${LEM2_SPARK_IMAGE_TAG:-lem2-spark:4.0.5-20261202}
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT")" ]; then
  echo "refusing: $OUT is not empty (evidence runs never mix)" >&2; exit 2
fi
mkdir -p "$OUT/logs" "$OUT/primitives" "$OUT/e5" "$OUT/measure"
step() { local name=$1; shift; echo "== $(date -u +%FT%TZ) $name"; "$@"; local rc=$?; echo "== $name rc=$rc"; return $rc; }
PARITY_OK=1
step versions "$R" "$OUT" 300 versions python -m engines.spark.session --out /out/versions.json \
  > "$OUT/logs/versions.log" 2>&1 || PARITY_OK=0
step tests "$R" "$OUT" 1500 tests python -m pytest -p no:cacheprovider -q -rA tests/test_spark_backend.py \
  > "$OUT/logs/tests.log" 2>&1 || PARITY_OK=0
step primitives "$R" "$OUT" 2400 primitives python -m engines.spark.primitive_parity --cases-naive 100 --cases-direct 100 \
  --out /out/primitives/spark_primitive_parity.csv > "$OUT/logs/primitives.log" 2>&1 || PARITY_OK=0
step e5 "$R" "$OUT" 5400 e5 python -m engines.spark.golden_parity --parts lem2 lem2_greedy prism ripper_style drsa \
  invariance shuffled resume --greedy-fixtures all --out-dir /out/e5/run --ckpt-root /out/checkpoints/e5 \
  > "$OUT/logs/e5.log" 2>&1 || PARITY_OK=0
step e4_main "$R" "$OUT" 600 e4_main python -m engines.spark.e4_reference --ckpt-root /out/e4_main/ckpt \
  --out-dir /out/e4_main > "$OUT/logs/e4_main.log" 2>&1 || PARITY_OK=0
step e4_kill_resume "$HERE/e4_kill_resume.sh" "$OUT" 10 > "$OUT/logs/e4_kill_resume.log" 2>&1 || PARITY_OK=0
if [ "$PARITY_OK" = 1 ]; then
  for w in e4 e5_lem2_partial e5_lem2_full_iris e5_drsa_fused16; do
    step "measure_$w" "$R" "$OUT" 2700 "measure_$w" python -m engines.spark.measure --workload "$w" --repeats 3 \
      --out "/out/measure/$w.json" > "$OUT/logs/measure_$w.log" 2>&1
  done
else
  echo "parity did not pass -> measurements NOT_RUN" | tee "$OUT/measure/NOT_RUN.txt"
fi
IMG=$(docker image inspect "$TAG" --format '{{.Id}}')
step assemble "$R" "$OUT" 300 assemble python -m engines.spark.assemble --run /out --final /out/final \
  --build-log "$BUILD_LOG" --image-tag "$TAG" --image-id "$IMG" > "$OUT/logs/assemble.log" 2>&1
ARC=$?
echo "PARITY_OK=$PARITY_OK ASSEMBLE_RC=$ARC"
[ "$PARITY_OK" = 1 ] && [ "$ARC" = 0 ]
