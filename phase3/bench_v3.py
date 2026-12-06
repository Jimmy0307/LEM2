"""Phase 3 V3 optimisation ablation and resource-bounded stepwise scale benchmarks (local; no pilot data).

ablation  one runner process per configuration on the same small cached tasks (default: iris, openml_1480, ecoli,
          openml_40994; seed 1; 60_20_20; evidence all): V2 code (frozen paths, separate worktree), V3 all-off,
          V3 all-on, each single optimisation switched off, and minimal cache caps. Records wall / CPU / child peak
          RSS, aggregated counters from the checkpoints, and exact parity of every configuration against V3 all-on
          (field by field, phase3.compare_v2_v3) -> gate 12 (cache consistency) and per-optimisation parity.
micro     synthetic exact-reduct and greedy scale steps, frozen vs V3, one subprocess per measurement (peak RSS of
          that measurement only), with a per-measurement time limit; covers inconsistent tables, duplicates, high
          cardinality, no core, many equivalent reducts, empty reduct, worst case, high dimension.
usage: python -m phase3.bench_v3 ablation OUT --cache CACHE [--v2-repo DIR] [--parallel 4]
       python -m phase3.bench_v3 micro OUT [--limit-seconds 120] [--max-rows 100000]
The figures are local measurements on these inputs only; they are not extrapolated to covertype or 1M rows.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import resource
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATASETS = "UCI20:iris,OML51:openml_1480,PMLB:ecoli,OML51:openml_40994"
SINGLE_OFF = ("fast_reduct", "core_pruning", "slim_lem2", "greedy_iter", "disc_reuse", "f1_compatible_reduct",
              "rule_table_cache", "b2_reuse", "single_dedup", "bitset_support", "lean_evidence")
ALL_OFF = ",".join(f"{k}=0" for k in SINGLE_OFF)
WRAP = ("import json,resource,subprocess,sys,time;t=time.perf_counter();"
        "rc=subprocess.call(sys.argv[2:],stdout=open(sys.argv[1],'w'),stderr=subprocess.STDOUT);"
        "r=resource.getrusage(resource.RUSAGE_CHILDREN);"
        "print(json.dumps({'rc':rc,'wall_seconds':time.perf_counter()-t,'cpu_seconds':r.ru_utime+r.ru_stime,"
        "'peak_rss_mb':r.ru_maxrss/1024}))")


def _measure(cmd, cwd, env, log):
    p = subprocess.run([sys.executable, "-c", WRAP, str(log), *cmd], cwd=cwd, env=env, capture_output=True, text=True)
    return json.loads(p.stdout.strip().splitlines()[-1])


def configs(v2_repo):
    out = [("V2_CODE", v2_repo, ""), ("V3_ALL_OFF", REPO, ALL_OFF), ("V3_ALL_ON", REPO, "")]
    out += [(f"V3_WITHOUT_{k.upper()}", REPO, f"{k}=0") for k in SINGLE_OFF]
    out += [("V3_MIN_CACHES", REPO, "greedy_cache_bytes=1,bitset_memo_limit=1")]
    return [c for c in out if c[1] is not None and Path(c[1]).exists()]


def counters(run: Path) -> dict:
    c = Counter()
    rows = pats = 0
    src = Counter()
    for p in run.glob("checkpoints/*/*.json"):
        rec = json.loads(p.read_text())
        for arm, e in rec.get("controls", {}).items():
            c["arms"] += 1
            c["arms_ok"] += e.get("status") == "OK"
            perf = e.get("perf") or {}
            for r in perf.get("reduct", []):
                for k in ("candidates", "pos_queries", "subsets_evaluated", "frozen_subsets", "pruned_subsets",
                          "column_merges", "prefix_reuses", "frozen_groupby_ops"):
                    c[k] += int(r.get(k) or 0)
                rows += int(r.get("n_rows") or 0)
                pats += int(r.get("n_patterns") or 0)
            for k in ("dedup_calls", "eval_rows", "unique_match_patterns", "b2_reused", "bitset_memo_hits",
                      "bitset_memo_misses", "str_column_conversions", "str_column_hits", "greedy_pos_requests",
                      "greedy_partition_hits", "greedy_partition_misses"):
                c[k] += int(perf.get(k) or 0)
            ru = e.get("reuse") or {}
            if "global_reduct_source" in ru:
                src[ru["global_reduct_source"]] += 1
    d = dict(c)
    d["compression_ratio"] = round(rows / pats, 4) if pats else None
    d["f1_global_reduct_source"] = json.dumps(dict(src), sort_keys=True)
    return d


def ablation(a):
    from .compare_v2_v3 import compare
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfgs = configs(a.v2_repo)

    def one(cfg):
        name, repo, opts = cfg
        run = out / "runs" / name
        if (run / "DONE.json").exists():
            return name, json.loads((run / "DONE.json").read_text())
        env = {**os.environ, "PYTHONHASHSEED": "0", "LEM2_V3_OPTS": opts, "OMP_NUM_THREADS": "1",
               "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        run.mkdir(parents=True, exist_ok=True)
        m = _measure([sys.executable, "-m", "phase3.runner", "--out", str(run), "--datasets", a.datasets, "--seeds",
                      a.seeds, "--protocols", a.protocols, "--cache", a.cache, "--evidence", "all"], repo, env,
                     out / "runs" / f"{name}.log")
        m.update(config=name, opts=opts or "(default all on)", code=str(repo))
        (run / "DONE.json").write_text(json.dumps(m))
        return name, m

    with ThreadPoolExecutor(a.parallel) as ex:
        res = dict(ex.map(one, cfgs))
    ref = out / "runs" / "V3_ALL_ON"
    rows = []
    for name, _repo, _opts in cfgs:
        m = res[name]
        run = out / "runs" / name
        counts, table, succ, mism = compare(str(run), str(ref))
        row = {**m, **counters(run), "checkpoints": counts["common"] + counts["only_v2"],
               "fields_compared_vs_all_on": sum(t["compared"] for t in table),
               "field_differences_vs_all_on": sum(t["different"] for t in table),
               "success_set_changes_vs_all_on": len(succ), "exact_parity_vs_all_on":
                   bool(counts["common"] and not mism and not succ and not counts["only_v2"] and not counts["only_v3"])}
        row["models_per_second"] = round(row.get("arms_ok", 0) / row["wall_seconds"], 3) if row["wall_seconds"] else None
        rows.append(row)
    base = next(r for r in rows if r["config"] == "V3_ALL_ON")
    for r in rows:
        r["wall_vs_all_on"] = round(r["wall_seconds"] / base["wall_seconds"], 3)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(out / "OPTIMIZATION_ABLATION.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    bad = [r["config"] for r in rows if not r["exact_parity_vs_all_on"] or r["rc"] != 0]
    print(json.dumps({"configs": len(rows), "not_identical_or_failed": bad}))
    return int(bool(bad))


# ------------------------------------------------------------------ micro --
MICRO_CHILD = r'''
import json, resource, sys, time
import numpy as np, pandas as pd
sys.setrecursionlimit(10000)
spec = json.loads(sys.argv[1])
rng = np.random.default_rng(spec["seed"])
n, k, card, ndec = spec["rows"], spec["k"], spec["card"], spec["n_dec"]
X = rng.integers(0, card, size=(n, k))
kind = spec["kind"]
if kind == "no_core":                 # every feature duplicated: no core, 2^(k/2) equivalent reducts
    X[:, k // 2:] = X[:, :k // 2][:, : k - k // 2]
if kind == "duplicates":
    X = X[rng.integers(0, max(1, n // 20), n)]
w = rng.integers(1, 3, size=k)
y = (X[:, : spec.get("rel", k)] * w[: spec.get("rel", k)]).sum(axis=1) % ndec
if kind == "empty_reduct":
    y = np.zeros(n, dtype=int)
if spec.get("noise"):
    y = np.where(rng.random(n) < spec["noise"], rng.integers(0, ndec, n), y)
cols = [f"a{j:03d}" for j in range(k)]
df = pd.DataFrame(X, columns=cols).astype(str).radd("v")
df["y"] = np.asarray([f"c{v}" for v in y], dtype=object)
t0, c0 = time.perf_counter(), time.process_time()
out = {}
if spec["algo"] == "frozen_exact":
    from roughset.reduct import select_minimum_reduct
    r = select_minimum_reduct(df, cols, "y")
    out = {"selected": list(r.selected_reduct), "candidates": r.candidate_count,
           "candidate_reducts_sha": __import__("hashlib").sha256(repr(r.candidate_reducts).encode()).hexdigest()[:16]}
elif spec["algo"] == "v3_exact":
    from phase3.fast.reduct import ReductStats, select_minimum_reduct_fast
    st = ReductStats()
    r = select_minimum_reduct_fast(df, cols, "y", stats=st)
    out = {"selected": list(r.selected_reduct), "candidates": r.candidate_count,
           "candidate_reducts_sha": __import__("hashlib").sha256(repr(r.candidate_reducts).encode()).hexdigest()[:16],
           **st.as_dict()}
elif spec["algo"] == "frozen_greedy":
    from roughset.reduct_fast import greedy_pos
    r = greedy_pos(df, cols, "y")
    out = {"selected": list(r.selected), "pos_queries": r.positive_region_queries}
elif spec["algo"] == "v3_greedy":
    from phase3.fast.greedy import cache_entries_for, greedy_pos_iter
    st = {}
    r = greedy_pos_iter(df, cols, "y", max_cache_entries=cache_entries_for(n, 1 << 30), stats=st)
    out = {"selected": list(r.selected), "pos_queries": r.positive_region_queries, **st}
out.update(wall_seconds=time.perf_counter() - t0, cpu_seconds=time.process_time() - c0,
           peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
print(json.dumps(out))
'''

MICRO_CASES = [
    # kind, rows, k, card, n_dec, noise, rel
    ("inconsistent", 500, 8, 3, 2, 0.15, None), ("inconsistent", 2000, 10, 3, 3, 0.15, None),
    ("inconsistent", 20000, 12, 3, 2, 0.10, None), ("inconsistent", 100000, 12, 3, 2, 0.10, None),
    ("duplicates", 20000, 12, 3, 2, 0.05, None), ("high_cardinality", 20000, 8, 200, 2, 0.0, 3),
    ("no_core", 2000, 12, 3, 2, 0.0, 6), ("no_core", 20000, 14, 3, 2, 0.0, 7),
    ("many_equivalent", 2000, 12, 2, 2, 0.0, 3), ("empty_reduct", 20000, 12, 3, 2, 0.0, None),
    ("worst_case_mid_size", 5000, 14, 2, 2, 0.0, 7), ("worst_case_mid_size", 5000, 16, 2, 2, 0.0, 8),
]
GREEDY_CASES = [("high_dim", 300, 200, 3, 2, 0.05, 20), ("high_dim", 300, 600, 3, 2, 0.05, 30),
                ("high_dim", 300, 1200, 3, 2, 0.05, 30), ("high_dim", 2000, 2000, 3, 2, 0.05, 40)]


def micro(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for algos, cases in ((("frozen_exact", "v3_exact"), MICRO_CASES), (("frozen_greedy", "v3_greedy"), GREEDY_CASES)):
        for kind, n, k, card, nd, noise, rel in cases:
            if n > a.max_rows:
                continue
            res = {}
            for algo in algos:
                spec = {"kind": kind, "rows": n, "k": k, "card": card, "n_dec": nd, "noise": noise, "seed": 7, "algo": algo}
                if rel:
                    spec["rel"] = rel
                try:
                    p = subprocess.run([sys.executable, "-c", MICRO_CHILD, json.dumps(spec)], cwd=REPO,
                                       capture_output=True, text=True, timeout=a.limit_seconds,
                                       env={**os.environ, "OMP_NUM_THREADS": "1", "PYTHONHASHSEED": "0"})
                    r = json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else \
                        {"error": (p.stderr or "")[-300:].replace("\n", " | ")}
                except subprocess.TimeoutExpired:
                    r = {"error": f"TIME_LIMIT>{a.limit_seconds}s"}
                res[algo] = r
                row = {"case": kind, "rows": n, "k": k, "cardinality": card, "n_dec": nd, "noise": noise, "algo": algo,
                       **{kk: (json.dumps(v) if isinstance(v, (list, dict)) else v) for kk, v in r.items()}}
                rows.append(row)
            f, v = (res[x] for x in algos)
            same = ("error" not in f and "error" not in v and f["selected"] == v["selected"]
                    and f.get("candidate_reducts_sha", f.get("pos_queries")) ==
                    v.get("candidate_reducts_sha", v.get("pos_queries")))
            rows[-1]["exact_parity_vs_frozen"] = same if "error" not in f else "FROZEN_NOT_COMPLETED"
            rows[-1]["speedup_wall"] = round(f["wall_seconds"] / v["wall_seconds"], 2) \
                if "error" not in f and "error" not in v and v["wall_seconds"] > 0 else None
            print(json.dumps({k2: rows[-1].get(k2) for k2 in ("case", "rows", "k", "algo", "wall_seconds",
                                                              "exact_parity_vs_frozen", "speedup_wall")}), flush=True)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(out / "SCALE_MICROBENCH.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r.get("exact_parity_vs_frozen") is False]
    return int(bool(bad))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("ablation", "micro"))
    ap.add_argument("out")
    ap.add_argument("--cache", default="")
    ap.add_argument("--v2-repo", default="")
    ap.add_argument("--datasets", default=DATASETS)
    ap.add_argument("--seeds", default="1")
    ap.add_argument("--protocols", default="60_20_20")
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--limit-seconds", type=int, default=120)
    ap.add_argument("--max-rows", type=int, default=100000)
    a = ap.parse_args(argv)
    a.v2_repo = a.v2_repo or None
    return ablation(a) if a.mode == "ablation" else micro(a)


if __name__ == "__main__":
    raise SystemExit(main())
