#!/bin/bash
# Run one command in the Spark container with the fixed resource limits.
#
#   docker/spark/run_spark.sh <out_dir> <timeout_s> <label> <command...>
#
# Repo mounted read-only at /work, <out_dir> read-write at /out.  Limits: --memory 4g (no swap), --cpus 2,
# --pids-limit 1024, --network none (Spark local[2] uses loopback only), --rm.  The command is wrapped in
# `timeout -s KILL <timeout_s>`.  Writes <out_dir>/launcher/<label>.json with wall time and exit code
# (137 without timeout = killed, e.g. cgroup OOM).
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$(realpath -m "$1"); TO=$2; LABEL=$3; shift 3
case "$OUT/" in "$REPO"/*) echo "output dir must be outside the repo ($OUT)" >&2; exit 2;; esac
TAG=${LEM2_SPARK_IMAGE_TAG:-lem2-spark:4.0.5-20261202}
IMG=$(docker image inspect "$TAG" --format '{{.Id}}') || { echo "image $TAG missing" >&2; exit 2; }
COMMIT=$(git -C "$REPO" rev-parse HEAD)
if [ -z "$(git -C "$REPO" status --porcelain)" ]; then CLEAN=yes; else CLEAN=no; fi
mkdir -p "$OUT/launcher"
T0=$(date +%s.%N)
docker run --rm --init --name "lem2spark-${LABEL}-$$" \
  --memory 4g --memory-swap 4g --cpus 2 --pids-limit 1024 --network none --hostname localhost \
  -v "$REPO":/work:ro -v "$OUT":/out:rw \
  -e LEM2_SPARK_IMAGE_ID="$IMG" -e LEM2_SPARK_IMAGE_TAG="$TAG" -e LEM2_COMMIT="$COMMIT" \
  -e LEM2_TREE_CLEAN="$CLEAN" -e LEM2_RUN_LABEL="$LABEL" -e SPARK_LOCAL_DIR=/tmp/spark-local \
  -e SPARK_LOCAL_IP=127.0.0.1 -e SPARK_LOCAL_HOSTNAME=localhost \
  "$TAG" timeout -s KILL "$TO" "$@"
RC=$?
T1=$(date +%s.%N)
python3 - "$OUT/launcher/$LABEL.json" "$T0" "$T1" "$RC" "$TO" "$IMG" "$COMMIT" "$CLEAN" "$*" <<'EOF'
import json, sys
p, t0, t1, rc, to, img, commit, clean, cmd = sys.argv[1:]
rc = int(rc)
status = "OK" if rc == 0 else ("KILLED_137_TIMEOUT_OR_OOM" if rc == 137 else f"EXIT_{rc}")
json.dump({"label": p.rsplit("/", 1)[-1][:-5], "e2e_wall_s": round(float(t1) - float(t0), 3), "exit_code": rc,
           "status": status, "timeout_s": int(to), "image_id": img, "commit": commit, "tree_clean": clean,
           "command": cmd, "limits": {"memory": "4g", "memory_swap": "4g", "cpus": 2, "pids_limit": 1024,
                                      "network": "none"}}, open(p, "w"), indent=1)
EOF
echo "LAUNCHER label=$LABEL rc=$RC wall=$(python3 -c "print(round($T1-$T0,3))")s"
exit $RC
