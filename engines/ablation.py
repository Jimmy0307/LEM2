"""Ablation driver: runs engines.bench children strictly one at a time (GPU concurrency = 1) with hard timeouts,
decides parity from output digests BEFORE reporting any timing, and writes the ablation + resource CSVs.

  gpu-python -m engines.ablation --out-dir DIR [--engines E0 E1d E1 E2 E3] [--plan full|smoke]

Parity reference per workload: E0 (CPU reference code) output digest.  Where E0 did not finish (TIMEOUT), the row's
parity_reference says so and parity is judged only as cross-backend agreement (weaker, labelled).  A timing is only
reported for status OK and parity MATCH; anything else keeps its timing columns empty.  After a TIMEOUT/OOM/ERROR an
engine is not run on larger sizes of the same workload (SKIPPED_AFTER_<status>), and nothing is ever retried.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"E0": "CPU reference code (fedrs / vendored DOMLEM)", "E1d": "CPU engine, dense bool sets (cpu_dense)",
          "E1": "CPU engine, packed uint64 bitset (cpu_bitset)", "E2": "GPU engine, dense bool (gpu_dense, CuPy)",
          "E3": "GPU engine, packed uint64 bitset + __popcll (gpu_bitset, CuPy)"}
FIXTURE_WORKLOADS = ["lem2_fixtures", "eq_eval_fixtures", "drsa_fixtures", "drsa_fixtures_strict"]
SIZES_FULL = {"lem2_syn": [1000, 2500, 5000], "drsa_syn": [500, 1000, 2000],
              "dominance_syn": [1000, 2500, 5000], "dominance_syn_strict": [1000, 2500, 5000]}
SIZES_SMOKE = {"lem2_syn": [500], "drsa_syn": [300], "dominance_syn": [500], "dominance_syn_strict": [500]}
PIPELINE_TIMEOUT_S = 600
FIELDS = ["engine", "engine_label", "backend", "workload", "n", "dataset_sha256", "status", "parity",
          "parity_reference", "output_digest", "cold_start_s", "first_run_s", "warm_median_s", "warm_runs_s",
          "process_wall_s", "h2d_s", "d2h_s", "transfer_s", "h2d_bytes", "d2h_bytes", "peak_ram_bytes",
          "peak_vram_pool_bytes", "workspace_limit_bytes", "speedup_warm_vs_E0", "speedup_e2e_vs_E0", "repeats",
          "timeout_s", "commit", "engine_version", "python", "executable", "utc", "note"]


def _commit() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
        return sha + ("+dirty" if dirty.strip() else "")
    except OSError:
        return "unknown"


def run_child(python: str, engine: str, workload: str, n: int, repeats: int, timeout: int) -> dict:
    cmd = [python, "-m", "engines.bench", "--engine", engine, "--workload", workload, "--repeats", str(repeats)]
    if n:
        cmd += ["--n", str(n)]
    t = time.perf_counter()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT", "process_wall_s": time.perf_counter() - t,
                "note": f"killed after {timeout}s; not retried"}
    wall = time.perf_counter() - t
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    if not lines:
        return {"status": f"ERROR:exit{p.returncode}", "process_wall_s": wall, "note": p.stderr.strip()[-300:]}
    rec = json.loads(lines[-1])
    rec["process_wall_s"] = wall
    if p.returncode not in (0, 1, 3):
        rec["note"] = p.stderr.strip()[-300:]
    return rec


def plan(engines, which):
    sizes = SIZES_FULL if which == "full" else SIZES_SMOKE
    jobs = [(w, 0) for w in FIXTURE_WORKLOADS]
    for w, ns in sizes.items():
        jobs += [(w, n) for n in ns]
    return jobs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--engines", nargs="+", default=list(LABELS))
    ap.add_argument("--plan", choices=["full", "smoke"], default="full")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=PIPELINE_TIMEOUT_S)
    a = ap.parse_args(argv)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "ablation_E0_E3.csv"
    if dest.exists():
        raise SystemExit(f"refusing to overwrite {dest}")
    from . import ENGINE_VERSION
    common = {"commit": _commit(), "engine_version": ENGINE_VERSION, "python": platform.python_version(),
              "executable": sys.executable, "repeats": a.repeats, "timeout_s": a.timeout}
    rows, stopped, e0_by_input = [], {}, {}
    for workload, n in plan(a.engines, a.plan):
        group = []
        for eng in a.engines:
            base = {"engine": eng, "engine_label": LABELS[eng], "workload": workload, "n": n or "", **common}
            if eng == "E0" and workload.endswith("_strict"):
                group.append({**base, "backend": "reference", "status": "NOT_APPLICABLE",
                              "note": "E0 has no strict/fused mode; the strict layer reread is an engine mode"})
                continue
            if (eng, workload) in stopped:
                group.append({**base, "status": f"SKIPPED_AFTER_{stopped[(eng, workload)]}",
                              "note": "larger size not attempted after a stop event at a smaller size"})
                continue
            rec = run_child(sys.executable, eng, workload, n, a.repeats, a.timeout)
            rec = {**base, **{k: v for k, v in rec.items() if k in FIELDS or k == "output_digest"},
                   "utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
            if rec["status"] != "OK":
                stopped[(eng, workload)] = rec["status"].split(":")[0]
            print(json.dumps({k: rec.get(k) for k in ("engine", "workload", "n", "status", "warm_median_s",
                                                      "process_wall_s")}), flush=True)
            group.append(rec)
        # strict-mode workloads have the same input and the same defined output as their fused sibling: E0 = sibling E0
        sibling = e0_by_input.get((workload.removesuffix("_strict"), n))
        rows += judge(group, sibling)
        e0 = next((r for r in group if r["engine"] == "E0" and r.get("status") == "OK"), None)
        if e0 is not None:
            e0_by_input[(workload, n)] = e0
    with open(dest, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {dest} ({len(rows)} rows)")
    return 0


def judge(group, sibling_e0=None):
    """Parity first; timings survive only for OK + MATCH rows."""
    ok = [r for r in group if r.get("status") == "OK"]
    e0 = next((r for r in ok if r["engine"] == "E0"), None)
    ref_label = "E0 output digest"
    if e0 is None and sibling_e0 is not None:
        e0, ref_label = sibling_e0, f"E0 output digest of {sibling_e0['workload']} (same input, fused/E0 run)"
    digests = {r["output_digest"] for r in ok}
    for r in group:
        if r.get("status") != "OK":
            r["parity"] = "NOT_EVALUATED"
            for k in ("cold_start_s", "first_run_s", "warm_median_s", "warm_runs_s"):
                r.pop(k, None)
            continue
        if e0 is not None:
            r["parity_reference"] = ref_label
            r["parity"] = "MATCH" if r["output_digest"] == e0["output_digest"] else "MISMATCH"
        else:
            r["parity_reference"] = "cross-backend agreement only (E0 not OK for this workload)"
            r["parity"] = "AGREE" if len(digests) == 1 else "DISAGREE"
        if r["parity"] in ("MISMATCH", "DISAGREE"):
            for k in ("cold_start_s", "first_run_s", "warm_median_s", "warm_runs_s"):
                r.pop(k, None)
            r["note"] = "timing withheld: parity failure (stop event)"
            continue
        if "h2d_s" in r:
            r["transfer_s"] = r["h2d_s"] + r["d2h_s"]
        if e0 is not None and r is not e0 and r["parity"] == "MATCH":
            r["speedup_warm_vs_E0"] = e0["warm_median_s"] / r["warm_median_s"]
            r["speedup_e2e_vs_E0"] = e0["process_wall_s"] / r["process_wall_s"]
        if isinstance(r.get("warm_runs_s"), list):
            r["warm_runs_s"] = ";".join(f"{x:.6f}" for x in r["warm_runs_s"])
    return group


if __name__ == "__main__":
    sys.exit(main())
