"""One measured run (child process) of one engine on one workload; prints one JSON line.

  python -m engines.bench --engine E1 --workload drsa_syn --n 1000

Engines: E0 = CPU reference code (no backend), E1d = cpu_dense (supplementary: engine restructuring without bit
packing), E1 = cpu_bitset, E2 = gpu_dense, E3 = gpu_bitset.  Spark engines (E4/E5) are measured in the Spark container.
Timing: cold_start_s = process start -> first result (imports, backend/CUDA init, kernel compilation, first run);
first_run_s = first workload execution; warm runs = median of --repeats further executions.  GPU work is synchronised
(device.synchronize) before every clock read.  A separate instrumented run accumulates host<->device transfer time.
Every run emits an output digest; parity is decided by the driver (engines.ablation) before any timing is reported.
"""
from __future__ import annotations

import time

T_START = time.perf_counter()

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import resource  # noqa: E402
import statistics  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ENGINES = {"E0": None, "E1d": "cpu_dense", "E1": "cpu_bitset", "E2": "gpu_dense", "E3": "gpu_bitset"}
MAX_ROWS = 5000


def _digest(obj) -> str:
    from reference_baseline import golden
    return hashlib.sha256(golden.canonical(obj).encode()).hexdigest()


# ------------------------------------------------------------------------------------------ workloads
def wl_lem2_fixtures(be):
    from reference_baseline import golden
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    from . import trace as T
    from .reference_traces import CACHE
    reg = DatasetRegistry(csv_cache=CACHE)
    out = {}
    for ds in golden.FIXTURE_DATASETS:
        data = reg.load(ds)
        for sc in SCENARIOS:
            _, p = T.equality_run(data, "lem2", sc, be, "reference" if be is None else "engine")
            out[f"{ds}|{sc}"] = T.sha(p)
    return out


def wl_eq_eval_fixtures(be):
    from reference_baseline import golden
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    from . import trace as T
    from .reference_traces import CACHE, load
    reg = DatasetRegistry(csv_cache=CACHE)
    out = {}
    for lane in ("prism", "ripper_style"):
        for ds in golden.FIXTURE_DATASETS:
            data = reg.load(ds)
            for sc in SCENARIOS:
                ref = load(f"{lane}/{ds.replace(':', '__', 1)}__seed01__{sc}.json")["trace"]
                _, p = T.equality_run(data, lane, sc, be, "replay", ref)
                out[f"{lane}|{ds}|{sc}"] = T.sha(p)
    return out


def wl_drsa_fixtures(be, mode="fused"):
    from reference_baseline import golden
    from . import trace as T
    return {name: T.sha(T.drsa_run(name, be, mode, 256)[1]) for name in golden.DRSA_FIXTURES}


def syn_equality(n: int, seed: int = 7):
    """Discrete synthetic table (8 attributes, 3-4 values, 3 classes, rule structure + 15 % label noise)."""
    rng = np.random.default_rng(seed)
    X = rng.integers(0, 4, size=(n, 8))
    X[:, 4:] %= 3
    y = np.where((X[:, 0] >= 2) & (X[:, 1] <= 1), "c2", np.where(X[:, 2] == X[:, 3], "c1", "c0")).astype(object)
    flip = rng.random(n) < 0.15
    y[flip] = rng.choice(np.array(["c0", "c1", "c2"], dtype=object), size=int(flip.sum()))
    df = pd.DataFrame({f"a{j}": [f"v{v}" for v in X[:, j]] for j in range(8)})
    df["y"] = y
    idx = rng.permutation(n)
    cut = int(0.8 * n)
    return df.iloc[np.sort(idx[:cut])].reset_index(drop=True), df.iloc[np.sort(idx[cut:])].reset_index(drop=True)


def wl_lem2_syn(be, n):
    from fedrs.metrics import scores
    from fedrs.predict import POLICIES, candidate_profile, resolve_scalable, variant_matrix
    from harness.pipeline import VARIANTS
    train, test = syn_equality(n)
    attrs = [f"a{j}" for j in range(8)]
    if be is None:
        from fedrs import predict as P
        from fedrs.induce import induce_client
        m = induce_client("central", train, attrs, "y")
        rules, reduct = tuple(m.rules), m.reduct
        ctx = P.build_context(rules, train, "y", train["y"].value_counts().idxmax())
        M = P.match_matrix(test, rules)
    else:
        from . import equality_eval as EV
        from .lem2_engine import induce_client
        rules, reduct, _ = induce_client("central", train, attrs, "y", be)
        ctx, _ = EV.build_context(be, rules, train, "y", train["y"].value_counts().idxmax())
        M = EV.match_matrix(be, test, rules)
    truth = test["y"].astype(str).to_numpy()
    preds = {}
    for v in VARIANTS:
        mv = variant_matrix(M, ctx, v)
        prof = candidate_profile(mv, ctx, truth)
        preds[v] = [float(prof["no_hit"].mean()), float(prof["multi"].mean())]
        for p in POLICIES:
            pr = resolve_scalable(mv, ctx, p)
            preds[f"{v}|{p}"] = [str(x) for x in pr] + [scores(truth, pr)["accuracy"]]
    return {"reduct": list(reduct), "rules": [[sorted([a, str(x)] for a, x in r.conditions), str(r.decision)]
                                              for r in rules], "weights": [int(w) for w in ctx.weights],
            "predictions": preds}


def wl_drsa_syn(be, n, mode="fused"):
    from reference_baseline import golden
    from reference_baseline.drsa import adapter as A
    train, test, spec = golden.synthetic_ordinal(11, n=n)
    if be is None:
        rules = A.induce(train, spec)
        apx = A.approximations(train, spec)
        pred = A.predict_interval(test, rules, spec)
    else:
        from . import drsa_engine as D
        p = D.DrsaProblem(train, spec, be)
        rules = D.induce(p, mode, 256)
        apx = D.approximations(p, mode, 256)
        pred = D.predict_interval(be, test, rules, spec)
    return {"rules": A.canonical_rules(rules), "approximations": apx,
            "predictions": [pred.lower.astype(int).tolist(), pred.upper.astype(int).tolist(),
                            [str(s) for s in pred.status]]}


def wl_dominance_syn(be, n, mode="fused"):
    """Approximations only (dominance engine), all unions."""
    from reference_baseline import golden
    from reference_baseline.drsa import adapter as A
    train, _, spec = golden.synthetic_ordinal(11, n=n)
    if be is None:
        return A.approximations(train, spec)
    from . import drsa_engine as D
    return D.approximations(D.DrsaProblem(train, spec, be), mode, 256)


def dataset_hash(workload: str, n: int) -> str:
    """SHA-256 of the exact input tables of a workload (fixture CSVs, or the generated synthetic frames)."""
    from reference_baseline import golden
    h = hashlib.sha256()
    if workload in ("lem2_fixtures", "eq_eval_fixtures"):
        from pathlib import Path
        from .reference_traces import CACHE
        for f in sorted(Path(CACHE).rglob("*.csv")):
            h.update(f.name.encode())
            h.update(f.read_bytes())
    elif workload.startswith("drsa_fixtures"):
        from reference_baseline.drsa import adapter as A
        train, _ = A.greco_table_1_spec()
        h.update(train.to_csv().encode())
        for s in (1, 2, 3):
            tr, te, _ = golden.synthetic_ordinal(s)
            h.update(tr.to_csv().encode() + te.to_csv().encode())
    elif workload == "lem2_syn":
        tr, te = syn_equality(n)
        h.update(tr.to_csv().encode() + te.to_csv().encode())
    else:
        tr, te, _ = golden.synthetic_ordinal(11, n=n)
        h.update(tr.to_csv().encode() + te.to_csv().encode())
    return h.hexdigest()


WORKLOADS = {"lem2_fixtures": wl_lem2_fixtures, "eq_eval_fixtures": wl_eq_eval_fixtures,
             "drsa_fixtures": wl_drsa_fixtures, "drsa_fixtures_strict": lambda be: wl_drsa_fixtures(be, "strict"),
             "lem2_syn": wl_lem2_syn, "drsa_syn": wl_drsa_syn, "dominance_syn": wl_dominance_syn,
             "dominance_syn_strict": lambda be, n: wl_dominance_syn(be, n, "strict")}
SIZED = {"lem2_syn", "drsa_syn", "dominance_syn", "dominance_syn_strict"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=list(ENGINES))
    ap.add_argument("--workload", required=True, choices=list(WORKLOADS))
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workspace-bytes", type=int, default=2 * 1024 ** 3)
    a = ap.parse_args(argv)
    if a.workload in SIZED and not (0 < a.n <= MAX_ROWS):
        print(json.dumps({"status": "REFUSED_RESOURCE_GATE", "n": a.n}))
        return 3
    name = ENGINES[a.engine]
    be = None
    if name:
        from .primitives import get_backend
        opts = {"workspace_bytes": a.workspace_bytes} if name.startswith("gpu") else {}
        be = get_backend(name, **opts)
    fn = WORKLOADS[a.workload]
    run = (lambda: fn(be, a.n)) if a.workload in SIZED else (lambda: fn(be))

    def timed():
        if be is not None:
            be.synchronize()
        t = time.perf_counter()
        out = run()
        if be is not None:
            be.synchronize()
        return out, time.perf_counter() - t

    try:
        out, first = timed()
        cold = time.perf_counter() - T_START
        warm = [timed()[1] for _ in range(a.repeats)]
        transfer = {}
        if be is not None and be.device == "gpu":
            be.instrument = True
            be.reset_counters()
            timed()
            transfer = {"h2d_s": be.h2d_s, "d2h_s": be.d2h_s, "h2d_bytes": be.h2d_bytes, "d2h_bytes": be.d2h_bytes,
                        "peak_vram_pool_bytes": be.peak_pool_bytes, "workspace_limit_bytes": be.workspace_bytes}
        status = "OK"
    except Exception as exc:  # noqa: BLE001 - recorded as evidence, never retried
        kind = type(exc).__name__
        status = "OOM" if "OutOfMemory" in kind else f"ERROR:{kind}:{str(exc)[:200]}"
        out, first, cold, warm, transfer = None, None, time.perf_counter() - T_START, [], {}
    rec = {"engine": a.engine, "backend": name or "reference", "workload": a.workload, "n": a.n or "",
           "status": status, "cold_start_s": cold, "first_run_s": first,
           "warm_median_s": statistics.median(warm) if warm else None, "warm_runs_s": warm,
           "peak_ram_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
           "output_digest": _digest(out) if out is not None else None,
           "dataset_sha256": dataset_hash(a.workload, a.n), **transfer}
    print(json.dumps(rec, default=str))
    return 0 if status == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
