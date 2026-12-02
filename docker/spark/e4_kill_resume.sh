#!/bin/bash
# E4 inter-model checkpoint/resume evidence (host side, WSL docker).
#
#   docker/spark/e4_kill_resume.sh <out_dir> [k=10]
#
# 1. starts E4 (paced 0.4 s/task so the kill lands midway) in the Spark container;
# 2. polls the checkpoint store from the host and SIGKILLs the whole container (docker kill) once >= k task
#    results are published;
# 3. reruns E4 on the same store (resume) -> completed tasks are skipped;
# 4. deliberate-stop variant: --stop-after 7 on a second store, then resume.
# The uninterrupted reference run is produced separately (label e4_main).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$(realpath -m "$1"); K=${2:-10}
D=$OUT/e4_kill
mkdir -p "$D"
"$HERE/run_spark.sh" "$OUT" 600 e4_killed python -m engines.spark.e4_reference --ckpt-root /out/e4_kill/ckpt \
    --out-dir /out/e4_kill/killed_run --pace-s 0.4 > "$D/killed_run.log" 2>&1 &
LPID=$!
for i in $(seq 1 1200); do
  N=$(ls "$D"/ckpt/*/tasks/*.json 2>/dev/null | wc -l)
  [ "$N" -ge "$K" ] && break
  sleep 0.25
done
CID=$(docker ps -q --filter "name=lem2spark-e4_killed-")
KILL_TS=$(date -u +%FT%T.%NZ)
FAIL=0
if [ -z "$CID" ]; then
  echo "kill NOT sent: no running e4_killed container (files seen: $N)" >&2; FAIL=1
else
  docker kill --signal KILL "$CID" > /dev/null || FAIL=1
fi
wait $LPID; RC=$?
[ "$RC" = 137 ] || FAIL=1
N_AFTER=$(ls "$D"/ckpt/*/tasks/*.json 2>/dev/null | wc -l)
TMP_LEFT=$(ls -a "$D"/ckpt/*/tasks/ 2>/dev/null | grep -c '\.tmp-' )
MAN=$(cat "$D"/ckpt/*/manifest.jsonl 2>/dev/null | wc -l)
printf '{"k_threshold": %s, "files_seen_when_kill_sent": %s, "files_after_kill": %s, "tmp_files_left": %s, "manifest_lines_after_kill": %s, "killed_run_exit_code": %s, "kill_sent_utc": "%s", "container": "%s"}\n' \
  "$K" "$N" "$N_AFTER" "$TMP_LEFT" "$MAN" "$RC" "$KILL_TS" "$CID" > "$D/kill_record.json"
cat "$D/kill_record.json"
"$HERE/run_spark.sh" "$OUT" 600 e4_resumed python -m engines.spark.e4_reference --ckpt-root /out/e4_kill/ckpt \
    --out-dir /out/e4_kill/resumed_run > "$D/resumed_run.log" 2>&1
RR=$?; echo "resumed rc=$RR"; [ "$RR" = 0 ] || FAIL=1
S=$OUT/e4_stop
mkdir -p "$S"
"$HERE/run_spark.sh" "$OUT" 600 e4_stopped python -m engines.spark.e4_reference --ckpt-root /out/e4_stop/ckpt \
    --out-dir /out/e4_stop/stopped_run --stop-after 7 > "$S/stopped_run.log" 2>&1
SR=$?; echo "stopped rc=$SR"; [ "$SR" = 0 ] || FAIL=1
"$HERE/run_spark.sh" "$OUT" 600 e4_stop_resumed python -m engines.spark.e4_reference --ckpt-root /out/e4_stop/ckpt \
    --out-dir /out/e4_stop/resumed_run > "$S/resumed_run.log" 2>&1
SRR=$?; echo "stop-resumed rc=$SRR"; [ "$SRR" = 0 ] || FAIL=1
exit $FAIL
