"""Real-data scaling benchmark, V2 vs V3 (engineering evidence only; NOT a formal research result).

Sampled tables are fixed and reproducible but are never part of the Phase 3 study: dataset names carry the prefix
BENCH: so they can never be mistaken for, or merged into, a formal run.

  python -m phase3.bench_scale prepare   OUT --cache CACHE [--datasets ...] [--sizes 1000,10000,50000,100000,full]
  python -m phase3.bench_scale primitive OUT [--budgets 6,12,16] [--limit-seconds 600] [--rss-cap-mb 3072]
  python -m phase3.bench_scale e2e       OUT --v2-repo DIR [--budgets 6,12,16] [--arm-timeout 900] [--wall-cap 2400]
                                         [--rss-cap-mb 3072] [--lanes 2]
  python -m phase3.bench_scale report    OUT

Every measured unit runs in its own single-threaded subprocess (OMP/MKL/OPENBLAS = 1, PYTHONHASHSEED = 0) under the
same wall cap and resident-memory cap for V2 and V3. A unit that hits a cap is CENSORED: its true runtime is unknown
and only a lower bound (the cap) is reported; larger sizes of the same (dataset, budget, version) are not started.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import pickle
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATASETS = ("UCI20:covertype", "OML51:openml_42769")
SIZES = ("1000", "10000", "50000", "100000", "full")
PERM_SEED = 20261207
PROTOCOL = "60_20_20"
SEED = 1
# representative arms: LEM2 without reduct (C0), central exact (C1), shared global exact (F1), per-client exact (F2),
# recombined exact (F3, parity pair with C1) and the greedy reduct (C1G)
CONTROLS = ("C0", "C1", "F1", "F2", "F3", "C1G")
HOST_MIN_AVAILABLE_MB = 1200
THREAD_ENV = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
              "NUMEXPR_NUM_THREADS": "1", "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1"}


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------------------------------------- prepare
def prepare(out: Path, cache: str, datasets, sizes, perm_seed: int):
    import numpy as np
    from .loader import FullSource, _sha, load_cached
    samples = out / "samples"
    samples.mkdir(parents=True, exist_ok=True)
    rows = []
    for d in datasets:
        full = load_cached(d, cache)
        n_all = len(full.frame)
        perm = np.random.default_rng(perm_seed).permutation(n_all)
        short = d.split(":", 1)[1]
        for s in sizes:
            n = n_all if s == "full" else int(s)
            if n > n_all:
                continue
            idx = np.sort(perm[:n])                                  # nested prefixes of one permutation, source order
            frame = full.frame.iloc[idx].reset_index(drop=True)
            name = f"BENCH:{short}_n{n}"
            fs = FullSource(name, frame, list(full.features), list(full.continuous), list(full.categorical),
                            full.target, full.raw_sha256, _sha(frame), [], {},
                            {"rule": "ENGINEERING_BENCHMARK_SAMPLE_NOT_A_RESEARCH_RESULT", "source": d,
                             "perm_seed": perm_seed, "rows": n, "dynamic_types": full.notes.get("dynamic_types", False)})
            p = samples / f"{name.replace(':', '__')}.pkl"
            p.write_bytes(pickle.dumps(fs, protocol=5))
            rows.append({"sample": name, "source_dataset": d, "source_rows": n_all, "rows": n, "size_label": s,
                         "features": len(full.features), "target": full.target, "perm_seed": perm_seed,
                         "row_index_sha256": _sha_bytes(idx.astype("int64").tobytes()),
                         "frame_sha256": fs.full_prepared_sha256, "source_raw_sha256": full.raw_sha256,
                         "source_prepared_sha256": full.full_prepared_sha256, "pickle_sha256": _sha_bytes(p.read_bytes()),
                         "classes": int(frame[full.target].nunique()),
                         "use": "ENGINEERING_BENCHMARK_ONLY"})
            print(json.dumps({k: rows[-1][k] for k in ("sample", "rows", "classes", "frame_sha256")}), flush=True)
    _write_csv(out / "BENCH_SAMPLE_MANIFEST.csv", rows)


# ------------------------------------------------------------------------------------------- measurement
def _rss_mb(pid):
    try:
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        return None
    return None


def _host_available_mb():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024.0
    return float("inf")


def measure(cmd, cwd, wall_cap, rss_cap_mb, log_path):
    """Run cmd in its own session; returns (outcome, metrics). outcome in OK / ERROR / CENSORED_WALL /
    CENSORED_RSS_CAP / CENSORED_HOST_MEMORY / KILLED_EXTERNAL."""
    env = {**os.environ, **THREAD_ENV, "PYTHONPATH": str(cwd)}
    with open(log_path, "w") as log:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=log, env=env, start_new_session=True)
        t0, peak, reason = time.perf_counter(), 0.0, None
        out_chunks = []
        reader = threading.Thread(target=lambda: out_chunks.append(p.stdout.read()), daemon=True)
        reader.start()
        while True:
            pid, status, ru = os.wait4(p.pid, os.WNOHANG)
            if pid:
                break
            r = _rss_mb(p.pid)
            peak = max(peak, r or 0.0)
            el = time.perf_counter() - t0
            if reason is None:
                if el > wall_cap:
                    reason = "CENSORED_WALL"
                elif r and r > rss_cap_mb:
                    reason = "CENSORED_RSS_CAP"
                elif _host_available_mb() < HOST_MIN_AVAILABLE_MB:
                    reason = "CENSORED_HOST_MEMORY"
                if reason:
                    os.killpg(p.pid, signal.SIGKILL)
            time.sleep(min(0.2, 0.005 + el / 20))            # fine polling for short units, 0.2 s for long ones
        wall = time.perf_counter() - t0
    reader.join(5)
    rc = os.waitstatus_to_exitcode(status)
    m = {"wall_seconds": round(wall, 3), "cpu_seconds": round(ru.ru_utime + ru.ru_stime, 3),
         "peak_rss_mb": round(max(peak, ru.ru_maxrss / 1024.0), 1), "rc": rc}
    if reason:
        return reason, m
    if rc != 0:
        return ("KILLED_EXTERNAL" if rc < 0 else "ERROR"), m
    stdout = b"".join(c for c in out_chunks if c).decode()
    try:
        m["child"] = json.loads(stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return "ERROR", m
    return "OK", m


# --------------------------------------------------------------------------------------------- primitive
PRIM_PREP = r'''
import json, pickle, sys
spec = json.loads(sys.argv[1])
from phase3 import runner as R
from phase3.controls import BudgetDisc, make_layout
from phase3.orderings import budget_features, order_features
from fedrs import discretize as dz
full = pickle.load(open(spec["sample"], "rb"))
base = make_layout(full.frame.copy(), full.target, 1, spec["protocol"])
c0, k0 = R.types_for(full, base.train, full.features)
ordered, _ = order_features("SOURCE", full.features, 1, base.train, c0, k0, full.target)
res = {}
for k in spec["budgets"]:
    feats = budget_features("SOURCE", ordered, k)
    keep = feats + [full.target, "__row_id__"]
    lay = type(base)(base.protocol, base.train[keep], base.val[keep], base.test[keep],
                     {c: v[keep] for c, v in base.iid_clients.items()}, base.row_order, base.hashes)
    cont, cat = R.types_for(full, lay.train, feats)
    cond = dz.condition_columns(feats, cont)
    tab = BudgetDisc(lay, cont, cat, full.target).clients("CENTRALIZED")["central"][cond + [full.target]]
    p = spec["dir"] + f"/F{k}.parquet"
    tab.reset_index(drop=True).to_parquet(p, index=False)
    res[str(k)] = {"table": p, "cols": cond, "target": full.target, "rows": len(tab)}
print(json.dumps(res))
'''

PRIM_CHILD = r'''
import hashlib, json, sys, time
import pandas as pd
sys.setrecursionlimit(10000)
spec = json.loads(sys.argv[1])
df = pd.read_parquet(spec["table"])
cols, y = spec["cols"], spec["target"]
t0, c0 = time.perf_counter(), time.process_time()
if spec["algo"] == "frozen_exact":
    from roughset.reduct import select_minimum_reduct
    r = select_minimum_reduct(df, cols, y)
    out = {"selected": list(r.selected_reduct), "candidates": r.candidate_count, "min_size": r.minimum_reduct_size,
           "candidate_reducts_sha": hashlib.sha256(repr(r.candidate_reducts).encode()).hexdigest()[:16]}
elif spec["algo"] == "v3_exact":
    from phase3.fast.reduct import ReductStats, select_minimum_reduct_fast
    st = ReductStats()
    r = select_minimum_reduct_fast(df, cols, y, stats=st)
    out = {"selected": list(r.selected_reduct), "candidates": r.candidate_count, "min_size": r.minimum_reduct_size,
           "candidate_reducts_sha": hashlib.sha256(repr(r.candidate_reducts).encode()).hexdigest()[:16], **st.as_dict()}
elif spec["algo"] == "frozen_greedy":
    from roughset.reduct_fast import greedy_pos
    r = greedy_pos(df, cols, y)
    out = {"selected": list(r.selected), "pos_queries": r.positive_region_queries}
else:
    from phase3.fast.greedy import cache_entries_for, greedy_pos_iter
    st = {}
    r = greedy_pos_iter(df, cols, y, max_cache_entries=cache_entries_for(len(df), 1 << 30), stats=st)
    out = {"selected": list(r.selected), "pos_queries": r.positive_region_queries, **st}
out.update(inner_wall_seconds=time.perf_counter() - t0, inner_cpu_seconds=time.process_time() - c0)
print(json.dumps(out))
'''


def primitive(out: Path, budgets, limit, rss_cap, sizes_filter=None):
    man = [m for m in csv.DictReader(open(out / "BENCH_SAMPLE_MANIFEST.csv"))
           if not sizes_filter or m["size_label"] in sizes_filter or m["rows"] in sizes_filter]
    man.sort(key=lambda m: (m["source_dataset"], int(m["rows"])))
    rows, censored = [], {}                      # (dataset, k, algo) -> smallest censored row count
    tag = "_".join(sorted({m["size_label"] for m in man})) or "none"
    dest = out / f"PRIMITIVE_{tag}.csv"
    done_blocks = set()
    if dest.exists():                            # resume: keep only complete (sample, k) blocks, redo the rest
        old = [r for r in csv.DictReader(open(dest)) if r.get("algo") != "PREP"]
        per = {}
        for r in old:
            per.setdefault((r["sample"], int(r["k"])), []).append(r)
        for blk, rs in per.items():
            if len({r["algo"] for r in rs}) == 4:
                done_blocks.add(blk)
                rows.extend(rs)
    for prev in sorted(out.glob("PRIMITIVE_*.csv")):          # censors of an earlier invocation still apply
        for r in csv.DictReader(open(prev)):
            if r.get("k") and (r.get("outcome", "").startswith("CENSORED") or r.get("outcome") == "KILLED_EXTERNAL"):
                key = (r["source_dataset"], int(r["k"]), r["algo"])
                censored[key] = min(censored.get(key, 1 << 62), int(r["rows"]))
    pdir = out / "primitive"
    pdir.mkdir(parents=True, exist_ok=True)
    for m in man:
        d = pdir / m["sample"].replace(":", "__")
        d.mkdir(exist_ok=True)
        if all((m["sample"], k) in done_blocks for k in budgets):
            continue
        spec = {"sample": str(out / "samples" / (m["sample"].replace(":", "__") + ".pkl")), "protocol": PROTOCOL,
                "budgets": budgets, "dir": str(d)}
        oc, pm = measure([sys.executable, "-c", PRIM_PREP, json.dumps(spec)], REPO, limit * 2, rss_cap, d / "prep.log")
        if oc != "OK":
            rows.append({"sample": m["sample"], "rows": m["rows"], "algo": "PREP", "outcome": oc, **pm})
            print(json.dumps(rows[-1]), flush=True)
            continue
        for k in budgets:
            if (m["sample"], k) in done_blocks:
                continue
            t = pm["child"][str(k)]
            res = {}
            for algo in ("frozen_exact", "v3_exact", "frozen_greedy", "v3_greedy"):
                key = (m["source_dataset"], k, algo)
                base = {"sample": m["sample"], "source_dataset": m["source_dataset"], "rows": int(m["rows"]),
                        "train_rows": t["rows"], "k": k, "algo": algo}
                if int(m["rows"]) >= censored.get(key, 1 << 62):
                    rows.append({**base, "outcome": "NOT_RUN_AFTER_CENSOR"})
                    res[algo] = None
                    continue
                cmd = [sys.executable, "-c", PRIM_CHILD, json.dumps({**t, "algo": algo})]
                oc, r = measure(cmd, REPO, limit, rss_cap, d / f"F{k}__{algo}.log")
                if oc.startswith("CENSORED") or oc == "KILLED_EXTERNAL":
                    censored[key] = min(censored.get(key, 1 << 62), int(m["rows"]))
                child = r.pop("child", {})
                res[algo] = child if oc == "OK" else None
                rows.append({**base, "outcome": oc, **r,
                             **{kk: (json.dumps(v) if isinstance(v, (list, dict)) else v) for kk, v in child.items()}})
            for a, b in (("frozen_exact", "v3_exact"), ("frozen_greedy", "v3_greedy")):
                fa, fb = res.get(a), res.get(b)
                ra = next(r for r in rows[::-1] if r.get("algo") == b and r.get("k") == k and r["sample"] == m["sample"])
                ra_f = next(r for r in rows[::-1] if r.get("algo") == a and r.get("k") == k and r["sample"] == m["sample"])
                if fa and fb:
                    tag = "candidate_reducts_sha" if a == "frozen_exact" else "pos_queries"
                    ra["parity_vs_frozen"] = fa["selected"] == fb["selected"] and fa.get(tag) == fb.get(tag)
                    ra["speedup_wall"] = round(fa["inner_wall_seconds"] / max(fb["inner_wall_seconds"], 1e-6), 2)
                elif fb and (ra_f.get("outcome", "").startswith(("CENSORED", "NOT_RUN"))
                             or ra_f.get("outcome") == "KILLED_EXTERNAL"):
                    ra["parity_vs_frozen"] = "FROZEN_CENSORED"
                    if ra_f.get("outcome", "").startswith("CENSORED") or ra_f.get("outcome") == "KILLED_EXTERNAL":
                        ra["speedup_wall_lower_bound"] = round(ra_f["wall_seconds"] / ra["wall_seconds"], 2)
                print(json.dumps({x: ra.get(x) for x in ("sample", "k", "algo", "outcome", "wall_seconds",
                                                          "peak_rss_mb", "parity_vs_frozen", "speedup_wall",
                                                          "speedup_wall_lower_bound")}), flush=True)
            _write_csv(dest, rows)                # persist after every (sample, k) block
    _write_csv(dest, rows)


# --------------------------------------------------------------------------------------------------- e2e
E2E_CHILD = r'''
import json, pickle, sys, time
from pathlib import Path
spec = json.loads(sys.argv[1])
from phase3 import config as C
from phase3 import runner as R
from phase3.controls import make_layout
from phase3.orderings import order_features
R.EVIDENCE_MODE[0] = "none"
C.CONTROLS_BY_ORDERING = dict(C.CONTROLS_BY_ORDERING, SOURCE=tuple(spec["controls"]))
full = pickle.load(open(spec["sample"], "rb"))
k, protocol, seed = spec["k"], spec["protocol"], 1
t0 = time.perf_counter()
base = make_layout(full.frame.copy(), full.target, seed, protocol)
c0, k0 = R.types_for(full, base.train, full.features)
ordered, mi = order_features("SOURCE", full.features, seed, base.train, c0, k0, full.target)
t_layout = time.perf_counter() - t0
path = Path(spec["out"]) / "checkpoints" / full.dataset.replace(":", "__", 1) / f"seed01__{protocol}__SOURCE__F{k}.json"
rec = {"dataset": full.dataset, "seed": seed, "protocol": protocol, "ordering": "SOURCE", "budget": f"F{k}", "k": k,
       "budget_status": "APPLICABLE", "evidence_mode": "none", "layout": base.hashes, "row_order": base.row_order,
       "full_prepared_sha256": full.full_prepared_sha256, "ordered_features": ordered, "mi_train_nats": mi,
       "controls": {}, "parity": {}, "benchmark_only": True}
t1 = time.perf_counter()
if spec["version"] == "v3":
    o = R.run_budget(full, base, "SOURCE", ordered, k, seed, spec["timeout"], path, {})
else:
    o = R.run_budget(full, base, "SOURCE", ordered, k, seed, spec["timeout"], path)
t_budget = time.perf_counter() - t1
rec.update(o)
rec["complete"] = True
R._atomic(path, rec)
info = {"layout_seconds": t_layout, "budget_seconds": t_budget}
back = json.loads(path.read_text())
info["checkpoint_roundtrip"] = back["controls"].keys() == rec["controls"].keys() and back["complete"] is True
if spec["version"] == "v3":                     # resume: every arm must load from its arm checkpoint, none recomputed
    t2 = time.perf_counter()
    o2 = R.run_budget(full, base, "SOURCE", ordered, k, seed, spec["timeout"], path, {})
    info["resume_seconds"] = time.perf_counter() - t2
    info["resume_identical"] = json.dumps(o2["controls"], sort_keys=True, default=str) == json.dumps(
        json.loads(json.dumps(o["controls"], default=R._json_default)), sort_keys=True, default=str)
    arms = sorted(p.name for p in (path.parent / "arms").glob(path.stem + "__*.json") if not p.name.endswith(".attempts.json"))
    info["arm_files"] = len(arms)
print(json.dumps(info))
'''


def e2e(out: Path, v2_repo: Path, budgets, arm_timeout, wall_cap, rss_cap, lanes, sizes_filter=None):
    man = [m for m in csv.DictReader(open(out / "BENCH_SAMPLE_MANIFEST.csv"))
           if not sizes_filter or m["size_label"] in sizes_filter or m["rows"] in sizes_filter]
    man.sort(key=lambda m: (int(m["rows"]), m["source_dataset"]))
    results_path = out / "e2e_results.jsonl"
    done, censored = set(), set()
    if results_path.exists():                    # resume; a censor recorded earlier still blocks larger sizes
        for line in results_path.read_text().splitlines():
            r = json.loads(line)
            done.add((r["sample"], r["k"], r["version"]))
            if r.get("censor_reason") or r["outcome"] == "NOT_RUN_AFTER_CENSOR":
                censored.add((r["source_dataset"], r["k"], r["version"]))
    lock = threading.Lock()

    def lane(version, repo):
        for m in man:
            for k in budgets:
                key = (m["source_dataset"], k, version)
                if (m["sample"], k, version) in done:
                    continue
                base = {"sample": m["sample"], "source_dataset": m["source_dataset"], "rows": int(m["rows"]),
                        "size_label": m["size_label"], "k": k, "version": version}
                if key in censored:
                    row = {**base, "outcome": "NOT_RUN_AFTER_CENSOR"}
                else:
                    run_dir = out / "e2e" / version
                    logd = out / "e2e" / "logs"
                    logd.mkdir(parents=True, exist_ok=True)
                    spec = {"sample": str(out / "samples" / (m["sample"].replace(":", "__") + ".pkl")), "k": k,
                            "protocol": PROTOCOL, "out": str(run_dir), "version": version, "timeout": arm_timeout,
                            "controls": list(CONTROLS)}
                    _clear_unit(run_dir, m["sample"], k)      # a re-measured unit never resumes earlier arms
                    oc, r = measure([sys.executable, "-c", E2E_CHILD, json.dumps(spec)], repo, wall_cap, rss_cap,
                                    logd / f"{m['sample'].replace(':', '__')}__F{k}__{version}.log")
                    row = {**base, "outcome": oc, **r}
                    blocked = _arm_blocked(run_dir, m["sample"], k) if oc == "OK" else []
                    if oc.startswith("CENSORED") or oc == "KILLED_EXTERNAL" or blocked:
                        censored.add(key)
                        row["censor_reason"] = oc if oc != "OK" else "ARM_RESOURCE_BLOCKED: " + ",".join(blocked)
                with lock:
                    with open(results_path, "a") as fh:
                        fh.write(json.dumps(row) + "\n")
                    print(json.dumps({x: row.get(x) for x in ("sample", "k", "version", "outcome", "wall_seconds",
                                                              "peak_rss_mb", "censor_reason")}), flush=True)

    threads = [threading.Thread(target=lane, args=a) for a in (("v3", REPO), ("v2", v2_repo))]
    if lanes == 1:
        for t in threads:
            t.start()
            t.join()
    else:
        for t in threads:
            t.start()
        for t in threads:
            t.join()


def _ckpt(run_dir: Path, sample: str, k: int):
    p = run_dir / "checkpoints" / sample.replace(":", "__") / f"seed01__{PROTOCOL}__SOURCE__F{k}.json"
    return json.loads(p.read_text()) if p.exists() else None


def _clear_unit(run_dir: Path, sample: str, k: int):
    d = run_dir / "checkpoints" / sample.replace(":", "__")
    stem = f"seed01__{PROTOCOL}__SOURCE__F{k}"
    for p in list(d.glob(stem + ".*")) + list((d / "arms").glob(stem + "__*")):
        p.unlink()


def _arm_blocked(run_dir, sample, k):
    c = _ckpt(run_dir, sample, k)
    return [a for a, e in (c or {}).get("controls", {}).items() if e.get("status") != "OK"]


def _write_csv(path: Path, rows):
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("prepare", "primitive", "e2e"))
    ap.add_argument("out")
    ap.add_argument("--cache", default="")
    ap.add_argument("--datasets", default=",".join(DATASETS))
    ap.add_argument("--sizes", default=",".join(SIZES))
    ap.add_argument("--perm-seed", type=int, default=PERM_SEED)
    ap.add_argument("--budgets", default="6,12,16")
    ap.add_argument("--limit-seconds", type=int, default=600)
    ap.add_argument("--rss-cap-mb", type=float, default=3072)
    ap.add_argument("--v2-repo", default="")
    ap.add_argument("--arm-timeout", type=int, default=900)
    ap.add_argument("--wall-cap", type=int, default=2400)
    ap.add_argument("--lanes", type=int, default=2)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    budgets = [int(x) for x in a.budgets.split(",")]
    if a.mode == "prepare":
        prepare(out, a.cache, a.datasets.split(","), a.sizes.split(","), a.perm_seed)
    elif a.mode == "primitive":
        primitive(out, budgets, a.limit_seconds, a.rss_cap_mb, a.sizes.split(","))
    else:
        e2e(out, Path(a.v2_repo), budgets, a.arm_timeout, a.wall_cap, a.rss_cap_mb, a.lanes, a.sizes.split(","))
    return 0


if __name__ == "__main__":
    sys.exit(main())
