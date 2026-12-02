"""E4 Spark Reference (inter-model): unmodified reference fixture builders run as Spark tasks.

  python -m engines.spark.e4_reference --ckpt-root /out/e4/ckpt --out-dir /out/e4/run1 [--stop-after k] [--pace-s x]

One Spark task per (lane, fixture):
  lem2          golden.equality_fixture(data, "lem2", scenario)      + E0 trace  engines.trace.equality_run(...)
  prism         engines.trace.equality_run(data, lane, sc, be=None, induce="replay", replay=<sealed trace>)
  ripper_style  same as prism
  drsa_domlem   golden.drsa_fixture(name)                           + E0 trace  engines.trace.drsa_run(name)
Executors return only SHA-256 strings and timings (never row data); the driver collects them through CollectGuard.
Each executor publishes its result atomically (tmp -> link, never overwritten) under a task hash of
(algorithm, fixture, config, input sha, code commit); the driver keeps the append-only manifest.  A rerun with the
same store skips every validated task (resume after a kill or a deliberate stop).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from functools import partial
from pathlib import Path

from reference_baseline import golden

from .. import trace as T
from ..reference_traces import CACHE, GOLD, ROOT, TRACES
from . import SPARK_ENGINE_VERSION
from . import governance as G
from .checkpoint import Store, publish, task_hash
from .guard import CollectGuard
from .session import build_session, container_identity

LANES = ("lem2", "prism", "ripper_style", "drsa_domlem")
CONFIG = {"seed": golden.FIXTURE_SEED, "protocol": golden.FIXTURE_PROTOCOL, "golden_version": golden.GOLDEN_VERSION,
          "trace_version": T.TRACE_VERSION, "engine": "E4", "spark_engine_version": SPARK_ENGINE_VERSION}


def _sha_files(*paths) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()


def task_specs(commit: str, lanes=LANES):
    from harness.contracts import SCENARIOS
    specs = []
    for lane in lanes:
        if lane == "drsa_domlem":
            for name in golden.DRSA_FIXTURES:
                inp = _sha_files(ROOT / "reference_baseline" / "drsa" / "adapter.py", ROOT / "reference_baseline" / "golden.py")
                specs.append({"lane": lane, "fixture": name, "dataset": None, "scenario": None,
                              "rel": f"{lane}/{name}.json", "input_sha256": inp, "dataset_hash": f"fixture:{name}"})
            continue
        for ds in golden.FIXTURE_DATASETS:
            stem = ds.replace(":", "__", 1)
            meta = json.loads((Path(CACHE) / f"{stem}.json").read_text(encoding="utf-8"))
            for sc in SCENARIOS:
                rel = f"{lane}/{stem}__seed01__{sc}.json"
                files = [Path(CACHE) / f"{stem}.csv", Path(CACHE) / f"{stem}.json"]
                if lane != "lem2":
                    files.append(TRACES / rel)
                specs.append({"lane": lane, "fixture": rel.split("/", 1)[1][:-5], "dataset": ds, "scenario": sc,
                              "rel": rel, "input_sha256": _sha_files(*files), "dataset_hash": meta["prepared_sha256"]})
    for s in specs:
        s["task_hash"] = task_hash(algorithm=s["lane"], fixture=s["fixture"], config=CONFIG,
                                   input_sha256=s["input_sha256"], code_commit=commit)
    return specs


def admit_all(specs):
    """Resource routing on the driver before any Spark job (row gate + exclusion registry)."""
    from harness.components import DatasetRegistry
    reg = DatasetRegistry(csv_cache=CACHE)
    for ds in sorted({s["dataset"] for s in specs if s["dataset"]}):
        G.admit(ds)
        G.admit(ds, len(reg.load(ds).frame))


# ------------------------------------------------------------------------------------------ executor side
def execute(spec: dict, tasks_dir: str, pace_s: float = 0.0) -> dict:
    t0 = time.perf_counter()
    lane = spec["lane"]
    if lane == "drsa_domlem":
        psha = golden.seal(golden.drsa_fixture(spec["fixture"]))["payload_sha256"]
        t, p2 = T.drsa_run(spec["fixture"])
    else:
        from harness.components import DatasetRegistry
        data = DatasetRegistry(csv_cache=CACHE).load(spec["dataset"])
        golden.resource_gate(data.frame, spec["dataset"])
        if lane == "lem2":
            psha = golden.seal(golden.equality_fixture(data, "lem2", spec["scenario"]))["payload_sha256"]
            t, p2 = T.equality_run(data, "lem2", spec["scenario"])
        else:
            ref = json.loads((TRACES / spec["rel"]).read_text(encoding="utf-8"))["trace"]
            t, p2 = T.equality_run(data, lane, spec["scenario"], None, "replay", ref)
            psha = T.sha(p2)
    if pace_s:
        time.sleep(pace_s)            # kill-test pacing only; does not touch any result
    res = {"task_hash": spec["task_hash"], "lane": lane, "fixture": spec["fixture"], "payload_sha256": psha,
           "trace_payload_sha256": T.sha(p2), "trace_sha256": T.sha(t),
           "elapsed_s": round(time.perf_counter() - t0, 4), "worker_pid": os.getpid()}
    res["published"] = publish(Path(tasks_dir) / f"{spec['task_hash']}.json", res)
    return res


# ------------------------------------------------------------------------------------------ driver side
def run(spark, ckpt_root, commit, stop_after=None, pace_s=0.0, partitions=2, lanes=LANES, guard=None):
    specs = task_specs(commit, lanes)
    admit_all(specs)
    store = Store(ckpt_root, commit, {**CONFIG, "task_set": hashlib.sha256(
        "".join(sorted(s["task_hash"] for s in specs)).encode()).hexdigest()})
    adopted = store.adopt_orphans()
    before = store.completed()
    todo = [s for s in specs if s["task_hash"] not in before]
    if stop_after is not None:
        todo = todo[:int(stop_after)]
    guard = guard or CollectGuard()
    executed = []
    if todo:
        rdd = spark.sparkContext.parallelize(todo, partitions).map(
            partial(execute, tasks_dir=str(store.tasks), pace_s=pace_s))
        executed = guard.collect_rdd("e4.task_shas", rdd, len(todo), 2048)
        for r in executed:
            store.append_manifest(r["task_hash"], "completed")
    final = store.completed()
    rows = []
    for s in specs:
        r = final.get(s["task_hash"])
        gsha = json.loads((GOLD / s["rel"]).read_text(encoding="utf-8"))["payload_sha256"]
        tsha = json.loads((TRACES / s["rel"]).read_text(encoding="utf-8"))["trace_sha256"]
        row = {"engine": "E4", "test_kind": "parity", "lane": s["lane"], "fixture": s["fixture"],
               "mode": "reference_builder_as_spark_task", "dataset_hash": s["dataset_hash"],
               "task_hash": s["task_hash"], "partitions": partitions,
               "induction_on_backend": "reference builder (unmodified) inside a Spark task"}
        if r is None:
            row.update({"PASS": False, "status": "NOT_RUN_THIS_INVOCATION"})
        else:
            row.update({"golden_sha_match": r["payload_sha256"] == gsha, "trace_sha_match": r["trace_sha256"] == tsha,
                        "trace_payload_sha_match": r["trace_payload_sha256"] == gsha,
                        "payload_sha256": r["payload_sha256"], "trace_sha256": r["trace_sha256"],
                        "task_elapsed_s": r["elapsed_s"], "from_checkpoint": s["task_hash"] in before})
            row["PASS"] = bool(row["golden_sha_match"] and row["trace_sha_match"] and row["trace_payload_sha_match"])
            row["status"] = "PASS" if row["PASS"] else "PARITY_FAIL"
        rows.append(row)
    summary = {"tasks": len(specs), "completed_before": len(before), "adopted_orphans": adopted,
               "executed_now": len(executed), "completed_after": len(final), "store": str(store.dir),
               "manifest_lines": len(store.manifest_entries()), "stop_after": stop_after,
               "final": {h: [b["payload_sha256"], b["trace_sha256"]] for h, b in sorted(final.items())},
               "collect_ledger": guard.ledger}
    return rows, summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt-root", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--stop-after", type=int, default=None, help="deliberate stop after k tasks (resume test)")
    ap.add_argument("--pace-s", type=float, default=0.0, help="per-task sleep (kill-test pacing only)")
    ap.add_argument("--partitions", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=G.BENCHMARK_TIMEOUT_S)
    a = ap.parse_args(argv)
    ident = container_identity()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    spark = build_session()
    evidence = []
    try:
        status, val = G.run_task(lambda: run(spark, a.ckpt_root, ident["commit"], a.stop_after, a.pace_s,
                                             a.partitions), "e4", spark, a.timeout, evidence)
    finally:
        spark.stop()
    if status != "OK":
        (out / "e4_failure.json").write_text(json.dumps(evidence, indent=1))
        print(json.dumps({"status": status, "evidence": str(out / "e4_failure.json")}))
        return 1
    rows, summary = val
    meta = {"commit": ident["commit"], "image_id": ident["image_id"], "golden_version": golden.GOLDEN_VERSION,
            "spark_engine_version": SPARK_ENGINE_VERSION}
    for r in rows:
        r.update(meta)
    summary.update(meta, elapsed_s=round(time.perf_counter() - t0, 3))
    (out / "e4_rows.json").write_text(json.dumps(rows, indent=1))
    (out / "e4_summary.json").write_text(json.dumps(summary, indent=1))
    n_pass = sum(r["PASS"] for r in rows)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("final", "collect_ledger")} | {"pass": n_pass}))
    complete = summary["completed_after"] == summary["tasks"]
    return 0 if (complete and n_pass == len(rows)) or a.stop_after is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
