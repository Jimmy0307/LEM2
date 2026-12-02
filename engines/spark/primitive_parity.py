"""Spark primitive parity (E5): SparkBackend vs cpu_dense (direct output equality) and vs the naive definitions.

  python -m engines.spark.primitive_parity --cases-naive 100 --cases-direct 100 --out /out/spark_primitive_parity.csv

Two kinds of rows, same column layout as `engines.primitive_parity`:
  reference = "naive Python/NumPy definition (exact integer)"  -> the unmodified check functions of
              engines.primitive_parity run against the Spark backend (whole contract, incl. inherited host set algebra);
  reference = "cpu_dense (direct output equality)"             -> every Spark-computed integer primitive compared
              output-for-output with cpu_dense on the same random case.
Equality is exact (no tolerance).  Seeds are fixed; case counts are recorded per row.
"""
from __future__ import annotations

import argparse
import csv
import json
import time

import numpy as np

from .. import primitive_parity as PP
from ..primitives import get_backend
from . import SPARK_ENGINE_VERSION
from .backend import SparkBackend
from .session import build_session, container_identity, versions

NAIVE = "naive Python/NumPy definition (exact integer)"
DIRECT = "cpu_dense (direct output equality)"


def _eq(a, b) -> bool:
    if isinstance(a, tuple):
        return len(a) == len(b) and all(_eq(x, y) for x, y in zip(a, b))
    return np.array_equal(np.asarray(a), np.asarray(b))


def direct_case(sbe, ref, rng, i) -> dict:
    n = PP._n(rng, i)
    out = {}
    k = int(rng.integers(0, 4))
    codes = rng.integers(0, 3, size=(n, k)).astype(np.int32)
    y = rng.integers(0, int(rng.integers(1, 4)), size=n).astype(np.int32)
    out["positive_region_size"] = sbe.positive_region_size(codes, y) == ref.positive_region_size(codes, y)
    if n:
        concept = rng.random(n) < rng.uniform(0.05, 0.95)
        out["class_lower_mask"] = _eq(sbe.class_lower_mask(codes, concept), ref.class_lower_mask(codes, concept))
        v = np.round(rng.uniform(0, 3, n), 1)
        cover, tgt = PP._bool(rng, n, int(rng.integers(0, 5))), PP._bool(rng, n, int(rng.integers(0, 5)))
        thr = sorted({float(x) for x in rng.choice(v, size=min(n, 8))})
        vnan = np.where(rng.random(n) < 0.2, np.nan, v)                 # NaN values + NaN / off-grid thresholds
        thr_nan = thr + [float("nan"), float(rng.uniform(-1, 4))] + thr[:1]   # also duplicate thresholds
        for op in (">=", "<="):
            out[f"threshold_counts{op}"] = _eq(sbe.threshold_counts(v, thr, op, cover, tgt),
                                               ref.threshold_counts(v, thr, op, cover, tgt))
            out[f"threshold_counts_nan_dup{op}"] = _eq(sbe.threshold_counts(vnan, thr_nan, op, cover, tgt),
                                                       ref.threshold_counts(vnan, thr_nan, op, cover, tgt))
            out[f"threshold_counts_empty_thr{op}"] = _eq(sbe.threshold_counts(v, [], op, cover, tgt),
                                                         ref.threshold_counts(v, [], op, cover, tgt))
        m = int(rng.integers(1, 5))
        c2 = rng.integers(0, 4, size=(n, m)).astype(np.int32)
        rules = [[(int(c), int(rng.integers(-1, 4))) for c in rng.choice(m, size=int(rng.integers(0, m + 1)),
                                                                         replace=False)]
                 for _ in range(int(rng.integers(1, 6)))]
        y2 = rng.integers(0, 3, size=n).astype(np.int64)
        dec = [int(d) for d in rng.integers(-1, 3, size=len(rules))]
        match = ref.equality_match(c2, rules)
        exp = [ref.popcount(ref.and_(match[j], y2 == dec[j])) for j in range(len(rules))]
        out["support_counts"] = _eq(sbe.support_counts(c2, rules, y2, dec), exp)
        kk = int(rng.integers(1, 6))
        stack = np.stack([PP._bool(rng, n, int(rng.integers(0, 5))) for _ in range(kk)])
        s, t = PP._bool(rng, n, int(rng.integers(0, 5))), PP._bool(rng, n, int(rng.integers(0, 5)))
        out["popcount_and_many"] = (_eq(sbe.popcount_and_many(stack, s, t), ref.popcount_and_many(stack, s, t))
                                    and _eq(sbe.popcount_and_many(stack, s), ref.popcount_and_many(stack, s)))
    nd, md = max(1, n % 90), int(rng.integers(1, 4))
    Xo = np.round(rng.uniform(0, 3, size=(nd, md)), 0)
    rank = rng.integers(1, 4, size=nd).astype(np.int32)
    block = int(rng.choice([1, 3, 7, 16, 64, 1024]))
    out["dominance_extrema"] = _eq(sbe.dominance_extrema(Xo, rank, block), ref.dominance_extrema(Xo, rank, block))
    union = rank >= int(rng.integers(1, 4))
    for sense in ("upward", "downward"):
        out[f"dominance_layer_{sense}"] = _eq(sbe.dominance_layer(Xo, union, sense, block),
                                              ref.dominance_layer(Xo, union, sense, block))
    return out


def _tally(rows, name, group, fn, sbe, ref, n_cases, seed, reference):
    stats = {}
    rng = np.random.default_rng(seed)
    for i in range(n_cases):
        for prim, ok in fn(sbe, ref, rng, i).items():
            s = stats.setdefault(prim, [0, 0])
            s[0] += 1
            s[1] += int(not ok)
    for prim, (n, bad) in sorted(stats.items()):
        rows.append({"backend": name, "group": group, "primitive": prim, "cases": n, "mismatches": bad,
                     "PASS": bad == 0, "reference": reference})


def run(spark, cases_naive: int, cases_direct: int, seed: int = 20261202, partitions: int = 2):
    sbe = SparkBackend(spark, partitions=partitions, greedy_on_spark=True)
    ref = get_backend("cpu_dense")
    rows = []
    for gi, (group, fn) in enumerate(PP.GROUPS.items()):
        n_cases = cases_naive if group != "dominance" else max(50, cases_naive // 2)
        _tally(rows, sbe.name, group, fn, sbe, ref, n_cases, [seed, gi], NAIVE)
    _tally(rows, sbe.name, "spark_integer_primitives", direct_case, sbe, ref, cases_direct, [seed, 99], DIRECT)
    return rows, sbe


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases-naive", type=int, default=100)
    ap.add_argument("--cases-direct", type=int, default=100)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    spark = build_session()
    try:
        rows, sbe = run(spark, a.cases_naive, a.cases_direct)
        ident = container_identity()
        meta = {"engine_version": SPARK_ENGINE_VERSION, "commit": ident["commit"], "image_id": ident["image_id"],
                "python": versions()["python"], "numpy": np.__version__, "spark": spark.version,
                "partitions": sbe.partitions, "dataset": "random seeded cases (seed 20261202)",
                "spark_jobs_total": sum(sbe.jobs.values())}
    finally:
        spark.stop()
    for r in rows:
        r.update(meta)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if not r["PASS"]]
    print(json.dumps({"rows": len(rows), "fail": len(bad), "elapsed_s": round(time.perf_counter() - t0, 1),
                      "jobs": sbe.jobs, **meta}))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
