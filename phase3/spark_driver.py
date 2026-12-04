"""Remote Spark driver: INTER-MODEL parallelism only (one Spark task = one (dataset, seed, protocol) runner call).

  python -m phase3.spark_driver --contract /work/phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json --stage pilot \
      --manifest /work/docs/research/phase3_20261203/DATASET50_MANIFEST.csv --run /out/pilot --cache /out/cache

Each executor launches `python -m phase3.runner` for its task in a subprocess (own timeout and address-space
limit) and returns only a status record; rules are never merged across Spark partitions (every model is fitted
whole inside one task by the verified CPU path). A task whose log says COMPLETE is skipped (resume).
Datasets outside the frozen manifest and the two permanently excluded datasets are refused before any job.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

from .config import PERMANENTLY_EXCLUDED, params_sha256
from .loader import frozen_meta


def task_list(manifest, seeds, protocols, order="cost_desc", shuffle_seed=None):
    ds = [r["dataset"] for r in csv.DictReader(open(manifest, encoding="utf-8"))]
    bad = [d for d in ds if d in PERMANENTLY_EXCLUDED]
    if bad:
        raise SystemExit(f"manifest contains permanently excluded datasets: {bad}")
    tasks = [{"dataset": d, "seed": s, "protocol": p,
              "cost": int(frozen_meta(d)["used_rows"]) * int(frozen_meta(d)["original_features"])}
             for d in ds for s in seeds for p in protocols]
    if order == "cost_desc":
        tasks.sort(key=lambda t: (-t["cost"], t["dataset"], t["seed"], t["protocol"]))
    elif order == "shuffled":
        random.Random(shuffle_seed).shuffle(tasks)
    return tasks


def task_id(t):
    return f'{t["dataset"].replace(":", "__", 1)}__seed{t["seed"]:02d}__{t["protocol"]}'


def _done(run, t):
    if (Path(run) / "STOP" / (t["dataset"].replace(":", "__", 1) + ".json")).exists():
        return True                     # dataset line stopped by a parity failure: never resubmitted
    p = Path(run) / "task_logs" / f"{task_id(t)}.json"
    return p.exists() and all(r["status"] == "COMPLETE" for r in json.loads(p.read_text()))


def execute(t, run, cache, contract, evidence, timeout_s, mem_gib, orderings):
    """Runs on an executor. Returns a small status dict only."""
    log = Path(run) / "task_logs" / f"{task_id(t)}.json"
    cmd = [sys.executable, "-m", "phase3.runner", "--out", run, "--datasets", t["dataset"], "--seeds", str(t["seed"]),
           "--protocols", t["protocol"], "--cache", cache, "--contract", contract, "--evidence", evidence,
           "--orderings", orderings, "--task-log", str(log)]
    env = dict(os.environ, LEM2_PHASE3_REMOTE="1", PYTHONHASHSEED="0")
    limit = f"ulimit -v {int(mem_gib * 2 ** 20)}; exec " + " ".join(f"'{c}'" for c in cmd)
    t0 = time.time()
    try:
        rc = subprocess.run(["bash", "-c", limit], env=env, timeout=timeout_s, capture_output=True, text=True)
        status = "COMPLETE" if rc.returncode == 0 else f"EXIT_{rc.returncode}"
        tail = (rc.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        status, tail = f"RESOURCE_BLOCKED: TASK_TIMEOUT>{timeout_s}s", ""
    if log.exists() and status.startswith("EXIT"):
        st = [r["status"] for r in json.loads(log.read_text())]
        status = "PARITY_STOP" if any(s.startswith("PARITY_STOP") for s in st) else status
    return {"task": task_id(t), **{k: t[k] for k in ("dataset", "seed", "protocol")}, "status": status,
            "seconds": round(time.time() - t0, 2), "stderr_tail": tail}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--contract", required=True)
    ap.add_argument("--stage", required=True, choices=("acceptance", "pilot", "full"))
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--order", default="cost_desc", choices=("cost_desc", "shuffled"))
    ap.add_argument("--shuffle-seed", type=int, default=0)
    ap.add_argument("--slices", type=int, default=0, help="Spark partitions of the task list (0 = one per task)")
    ap.add_argument("--stop-after", type=int, default=0, help="acceptance resume test: submit only N tasks")
    a = ap.parse_args(argv)
    contract = json.loads(Path(a.contract).read_text())
    if contract["params_sha256"] != params_sha256():
        raise SystemExit("contract was frozen for different analysis parameters")
    stage = contract["stages"][a.stage]
    if a.stage in ("pilot", "full"):
        acc = Path(contract["acceptance_record"])
        rec = json.loads(acc.read_text()) if acc.exists() else {}
        want = {"status": "ACCEPTANCE_PASS", "params_sha256": params_sha256(), "commit": os.environ.get("LEM2_COMMIT", ""),
                "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest()}
        bad = {k: rec.get(k) for k, v in want.items() if rec.get(k) != v or not v}
        if bad:
            raise SystemExit(f"formal compute refused: acceptance record does not match this commit/params/contract: {bad}")
    tasks = task_list(a.manifest, stage["seeds"], stage["protocols"], a.order, a.shuffle_seed)
    todo = [t for t in tasks if not _done(a.run, t)]
    if a.stop_after:
        todo = todo[:a.stop_after]
    from pyspark.sql import SparkSession
    spark = (SparkSession.builder.master(contract["spark"]["master"]).appName(f"lem2-phase3-{a.stage}")
             .config("spark.task.maxFailures", "1").config("spark.python.worker.reuse", "true")
             .config("spark.driver.maxResultSize", "64m").config("spark.ui.enabled", "false")
             .config("spark.executorEnv.PYTHONHASHSEED", "0").getOrCreate())
    sc = spark.sparkContext
    from .config import ROW_EVIDENCE_BY_STAGE
    if stage["evidence"] != ROW_EVIDENCE_BY_STAGE[a.stage]:
        raise SystemExit(f"refused: contract evidence={stage['evidence']!r} for {a.stage}, frozen {ROW_EVIDENCE_BY_STAGE[a.stage]!r}")
    args = (a.run, a.cache, a.contract, stage["evidence"], contract["limits"]["task_timeout_seconds"],
            contract["limits"]["task_memory_gib"], ",".join(stage["orderings"]))
    t0 = time.time()
    out = sc.parallelize(todo, a.slices or max(1, len(todo))).map(lambda t: execute(t, *args)).collect() if todo else []
    spark.stop()
    rec = {"stage": a.stage, "tasks_total": len(tasks), "tasks_submitted": len(todo), "wall_seconds": time.time() - t0,
           "order": a.order, "slices": a.slices or len(todo), "results": out,
           "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest(),
           "params_sha256": params_sha256(), "image": os.environ.get("LEM2_PHASE3_IMAGE", ""),
           "commit": os.environ.get("LEM2_COMMIT", "")}
    Path(a.run).mkdir(parents=True, exist_ok=True)
    (Path(a.run) / f"SPARK_EXECUTION_LOG_{int(t0)}.json").write_text(json.dumps(rec, indent=1))
    bad = [r for r in out if r["status"] != "COMPLETE"]
    print(json.dumps({"submitted": len(todo), "complete": len(out) - len(bad), "not_complete": len(bad)}))
    if len(bad) > contract["limits"]["max_failed_task_fraction"] * max(1, len(todo)):
        return 3
    return int(bool(bad))


if __name__ == "__main__":
    raise SystemExit(main())
