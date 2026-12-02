"""Resource measurements of E4 / E5 on the fixtures (run only after parity passed; no speed-up claims).

  python -m engines.spark.measure --workload e4 --repeats 3 --out /out/measure/e4.json

cold_s        fresh SparkSession (JVM start) + first execution of the workload, in a fresh container process
warm_*        the workload repeated `repeats` times in the same session; median reported
peak_ram      cgroup v2 `memory.peak` of the container (whole container: JVM driver + Python workers + page cache),
              read at the end of the process; one container per workload, so the peak belongs to that workload
e2e_s         recorded by docker/spark/run_spark.sh (docker run wall time, container start to exit)
Every execution runs under the 600 s benchmark deadline (governance.Deadline); a breach stops the workload.
"""
from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from reference_baseline import golden

from .. import trace as T
from ..reference_traces import CACHE, GOLD
from . import governance as G
from .backend import SparkBackend
from .session import build_session, container_identity, versions

WORKLOADS = ("e4", "e5_lem2_partial", "e5_lem2_full_iris", "e5_drsa_fused16")


def _gold(rel):
    return json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]


def workload(name, spark, scratch):
    """Run once; return the number of fixtures whose golden payload SHA matched (must equal the total)."""
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    if name == "e4":
        from .e4_reference import run
        rows, _ = run(spark, tempfile.mkdtemp(dir=scratch), container_identity()["commit"])
        return sum(r["PASS"] for r in rows), len(rows)
    reg = DatasetRegistry(csv_cache=CACHE)
    ok = tot = 0
    if name in ("e5_lem2_partial", "e5_lem2_full_iris"):
        greedy = name == "e5_lem2_full_iris"
        for ds in (("UCI20:iris",) if greedy else golden.FIXTURE_DATASETS):
            data = reg.load(ds)
            G.admit(ds, len(data.frame))
            for sc in (("CENTRALIZED",) if greedy else SCENARIOS):
                _, p = T.equality_run(data, "lem2", sc, SparkBackend(spark, greedy_on_spark=greedy), "engine")
                ok += T.sha(p) == _gold(f"lem2/{ds.replace(':', '__', 1)}__seed01__{sc}.json")
                tot += 1
        return ok, tot
    if name == "e5_drsa_fused16":
        for fx in golden.DRSA_FIXTURES:
            _, p = T.drsa_run(fx, SparkBackend(spark), "fused", 16)
            ok += T.sha(p) == _gold(f"drsa_domlem/{fx}.json")
            tot += 1
        return ok, tot
    raise ValueError(name)


def peak_bytes():
    try:
        return int(Path("/sys/fs/cgroup/memory.peak").read_text().strip())
    except (OSError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workload", required=True, choices=WORKLOADS)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=G.BENCHMARK_TIMEOUT_S)
    a = ap.parse_args(argv)
    scratch = tempfile.mkdtemp(prefix="measure-")
    rec = {"workload": a.workload, "timeout_s": a.timeout, "repeats": a.repeats, **container_identity(),
           "measurement_method": "cgroup v2 memory.peak (container-wide, read at process end)"}
    t0 = time.perf_counter()
    spark = build_session()
    rec["session_start_s"] = round(time.perf_counter() - t0, 3)
    evidence, runs = [], []
    try:
        for i in range(a.repeats + 1):
            s = time.perf_counter()
            status, val = G.run_task(lambda: workload(a.workload, spark, scratch), f"{a.workload}#{i}", spark,
                                     a.timeout, evidence)
            dt = time.perf_counter() - s
            if status != "OK":
                rec.update(status=status, failure=evidence[-1])
                break
            runs.append({"elapsed_s": round(dt, 3), "golden_match": val[0], "fixtures": val[1]})
            if i == 0:
                rec["cold_s"] = round(time.perf_counter() - t0, 3)       # session start + first execution
            if val[0] != val[1]:
                rec.update(status="PARITY_FAIL")
                break
        else:
            rec["status"] = "OK"
        rec["versions"] = versions(spark)
    finally:
        spark.stop()
    warm = [r["elapsed_s"] for r in runs[1:]]
    rec.update(runs=runs, warm_runs_s=warm, warm_median_s=round(statistics.median(warm), 3) if warm else None,
               process_total_s=round(time.perf_counter() - t0, 3), peak_ram_bytes=peak_bytes())
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rec, indent=1))
    print(json.dumps({k: rec.get(k) for k in ("workload", "status", "cold_s", "warm_median_s", "peak_ram_bytes")}))
    return 0 if rec.get("status") == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
