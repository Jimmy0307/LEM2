"""Compute-primitive parity: every backend vs cpu_dense, and cpu_dense vs naive Python definitions.

  python -m engines.primitive_parity --backends cpu_bitset [gpu_dense gpu_bitset] --cases 1000 --out P.csv

Random seeded cases with edge sizes (n = 0, 1, 63, 64, 65, 127, 128, 129 and random), empty / full sets, NaN-free
integer codes with ties, float grids with ties for thresholds and dominance.  Equality is exact (no tolerance).
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
from itertools import product

import numpy as np

from .parity import commit
from .primitives import get_backend

EDGE_N = (0, 1, 63, 64, 65, 127, 128, 129)


def _n(rng, i):
    return EDGE_N[i % len(EDGE_N)] if i < 3 * len(EDGE_N) else int(rng.integers(1, 400))


def _bool(rng, n, kind):
    if kind == 0:
        return np.zeros(n, dtype=bool)
    if kind == 1:
        return np.ones(n, dtype=bool)
    return rng.random(n) < rng.uniform(0.05, 0.95)


def _host(be, s, n):
    return np.asarray(be.to_host(be.to_bool(s, n)))[..., :n].astype(bool)


# ---------------------------------------------------------------------------------------------- naive references
def naive_pos(codes, y):
    groups = {}
    for i in range(len(y)):
        groups.setdefault(tuple(codes[i].tolist()), []).append(int(y[i]))
    if codes.shape[1] == 0:
        return len(y) if len(set(y.tolist())) == 1 else 0
    return sum(len(v) for v in groups.values() if len(set(v)) == 1)


def naive_extrema(Xo, rank):
    n = len(rank)
    mn, mx = np.zeros(n, dtype=np.int64), np.zeros(n, dtype=np.int64)
    for i in range(n):
        plus = [rank[j] for j in range(n) if np.all(Xo[j] >= Xo[i])]
        minus = [rank[j] for j in range(n) if np.all(Xo[i] >= Xo[j])]
        mn[i], mx[i] = min(plus), max(minus)
    return mn, mx


# ---------------------------------------------------------------------------------------------- cases
def check_sets(be, ref, rng, i):
    n = _n(rng, i)
    a, b, t = (_bool(rng, n, int(rng.integers(0, 5))) for _ in range(3))
    A, B = be.from_bool(be.asarray(a)), be.from_bool(be.asarray(b))
    k = int(rng.integers(0, 6))
    stack_np = np.stack([_bool(rng, n, int(rng.integers(0, 5))) for _ in range(k)]) if k else np.zeros((0, n), bool)
    S = be.stack([be.from_bool(be.asarray(r)) for r in stack_np]) if k else be.stack([])
    out = {
        "and": np.array_equal(_host(be, be.and_(A, B), n), a & b),
        "or": np.array_equal(_host(be, be.or_(A, B), n), a | b),
        "andnot": np.array_equal(_host(be, be.andnot(A, B), n), a & ~b),
        "popcount": be.popcount(A) == int(a.sum()),
        "any": be.any(A) == bool(a.any()),
        "is_subset": be.is_subset(A, B) == bool(not (a & ~b).any()),
        "equal": be.equal(A, B) == bool(np.array_equal(a, b)),
        "full_empty": be.popcount(be.full(n)) == n and be.popcount(be.empty(n)) == 0,
    }
    if k:
        c1, c2 = be.popcount_and_many(S, A, be.from_bool(be.asarray(t)))
        out["popcount_and_many"] = (np.array_equal(np.asarray(be.to_host(c1)), (stack_np & a).sum(1))
                                    and np.array_equal(np.asarray(be.to_host(c2)), (stack_np & a & t).sum(1)))
        out["or_reduce"] = np.array_equal(_host(be, be.or_reduce(S, n), n), stack_np.any(0))
    return out


def check_matching(be, ref, rng, i):
    n, m = _n(rng, i), int(rng.integers(1, 5))
    codes = rng.integers(0, 4, size=(n, m)).astype(np.int32)
    rules = [[(int(c), int(rng.integers(-1, 4))) for c in rng.choice(m, size=int(rng.integers(0, m + 1)), replace=False)]
             for _ in range(int(rng.integers(1, 6)))]
    exp = np.ones((len(rules), n), dtype=bool)
    for r, conds in enumerate(rules):
        for c, v in conds:
            exp[r] &= (codes[:, c] == v) if v >= 0 else False
    got = _host(be, be.equality_match(be.asarray(codes), rules), n)
    return {"equality_match": np.array_equal(got, exp)}


def check_support(be, ref, rng, i):
    n, k = _n(rng, i), int(rng.integers(0, 4))
    codes = rng.integers(0, 3, size=(n, k)).astype(np.int32)
    y = rng.integers(0, int(rng.integers(1, 4)), size=n).astype(np.int32)
    out = {"positive_region_size": be.positive_region_size(be.asarray(codes), be.asarray(y)) == naive_pos(codes, y)}
    if n and k:
        concept = y == 0
        exp = np.zeros(n, dtype=bool)
        for key in {tuple(r) for r in codes.tolist()}:
            rows = np.all(codes == np.asarray(key), axis=1)
            if not (rows & ~concept).any():
                exp |= rows
        got = _host(be, be.class_lower_mask(be.asarray(codes), be.from_bool(be.asarray(concept))), n)
        out["class_lower_mask"] = np.array_equal(got, exp)
    if n:
        v = np.round(rng.uniform(0, 3, n), 1)
        cover, tgt = _bool(rng, n, int(rng.integers(0, 5))), _bool(rng, n, int(rng.integers(0, 5)))
        thr = sorted({float(x) for x in rng.choice(v, size=min(n, 6))})
        for op in (">=", "<="):
            tot, hit = be.threshold_counts(be.asarray(v), thr, op, be.from_bool(be.asarray(cover)),
                                           be.from_bool(be.asarray(tgt)))
            m_ = np.stack([(v >= t) if op == ">=" else (v <= t) for t in thr])
            ok = (np.array_equal(np.asarray(be.to_host(tot)), (m_ & cover).sum(1))
                  and np.array_equal(np.asarray(be.to_host(hit)), (m_ & cover & tgt).sum(1)))
            out[f"threshold_counts{op}"] = ok
            out[f"compare_mask{op}"] = np.array_equal(_host(be, be.compare_mask(be.asarray(v), op, thr[0]), n),
                                                       (v >= thr[0]) if op == ">=" else (v <= thr[0]))
    return out


def check_dominance(be, ref, rng, i):
    n, m = max(1, _n(rng, i) % 90), int(rng.integers(1, 4))
    Xo = np.round(rng.uniform(0, 3, size=(n, m)), 0)
    rank = rng.integers(1, 4, size=n).astype(np.int32)
    block = int(rng.choice([1, 3, 7, 64, 1024]))
    mn, mx = be.dominance_extrema(be.asarray(Xo), be.asarray(rank), block)
    emn, emx = naive_extrema(Xo, rank)
    out = {"dominance_extrema": np.array_equal(np.asarray(be.to_host(mn)), emn)
           and np.array_equal(np.asarray(be.to_host(mx)), emx)}
    t = int(rng.integers(1, 4))
    for sense in ("upward", "downward"):
        u = rank >= t if sense == "upward" else rank <= t
        lo, up = be.dominance_layer(be.asarray(Xo), be.from_bool(be.asarray(u)), sense, block)
        if sense == "upward":
            elo, eup = emn >= t, emx >= t
        else:
            elo, eup = emx <= t, emn <= t
        out[f"dominance_layer_{sense}"] = (np.array_equal(_host(be, lo, n), elo)
                                           and np.array_equal(_host(be, up, n), eup))
    return out


GROUPS = {"set_algebra": check_sets, "boolean_matching": check_matching, "integer_support": check_support,
          "dominance": check_dominance}


def run(backends, cases, seed=20261202):
    ref = get_backend("cpu_dense")
    rows = []
    for name in backends:
        be = get_backend(name)
        for gi, (group, fn) in enumerate(GROUPS.items()):
            n_cases = cases if group != "dominance" else max(50, cases // 10)
            stats = {}
            rng = np.random.default_rng([seed, gi])          # deterministic (no salted str hash)
            for i in range(n_cases):
                for prim, ok in fn(be, ref, rng, i).items():
                    s = stats.setdefault(prim, [0, 0])
                    s[0] += 1
                    s[1] += int(not ok)
            for prim, (n, bad) in sorted(stats.items()):
                rows.append({"backend": name, "group": group, "primitive": prim, "cases": n, "mismatches": bad,
                             "PASS": bad == 0, "reference": "naive Python/NumPy definition (exact integer)"})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", nargs="+", default=["cpu_dense", "cpu_bitset"])
    ap.add_argument("--cases", type=int, default=1000)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = run(a.backends, a.cases)
    meta = {"commit": commit(), "python": platform.python_version(), "executable": sys.prefix,
            "numpy": np.__version__}
    for r in rows:
        r.update(meta)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if not r["PASS"]]
    print(json.dumps({"rows": len(rows), "fail": len(bad), **meta}))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
