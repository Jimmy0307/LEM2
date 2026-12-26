"""Runtime and memory of LEM2 induction on nursery / krkp. Run alone: timings are wall clock, single process.

  python -m experiments.closure_20261223.scaling --out docs/research/closure_20261223/data/SCALING.csv
canonical = roughset.core (Python sets), bitset = same algorithm on integer bitmaps; rules are asserted identical.
Federated time = slowest of 3 clients (clients run in parallel in a real deployment).
"""
import argparse
import tracemalloc
from time import perf_counter

import numpy as np
import pandas as pd

from roughset.core import induce_lem2

from .data import load
from .lem2x import induce

CANONICAL_MAX = 5000
REPEATS = 3


def timed(fn):
    best = min(_t(fn) for _ in range(REPEATS))
    tracemalloc.start()
    out = fn()
    peak = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    return out, best, peak


def _t(fn):
    t0 = perf_counter()
    fn()
    return perf_counter() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    rows = []
    out = ap.parse_args().out
    for name, sizes in (("nursery", (500, 1000, 2000, 4000, 8000, 12960)), ("krkp", (500, 1000, 2000, 3196))):
        t = load(name)
        cols, perm = list(t.features), np.random.default_rng(1).permutation(len(t.frame))
        for n in sizes:
            df = t.frame.iloc[perm[:n]].reset_index(drop=True)
            r, sec, mb = timed(lambda: induce(df, cols, t.target).rules)
            rows.append((name, n, "bitset, centralized", sec, mb, len(r)))
            parts = [timed(lambda p=p: induce(df.iloc[p], cols, t.target).rules) for p in np.array_split(np.arange(n), 3)]
            rows.append((name, n, "bitset, slowest of 3 clients", max(p[1] for p in parts), max(p[2] for p in parts),
                         len({x.key for p in parts for x in p[0]})))
            if n <= CANONICAL_MAX:
                c, sec, mb = timed(lambda: induce_lem2(df, cols, t.target))
                if c != r:
                    raise AssertionError("bitset and canonical rules differ")
                rows.append((name, n, "canonical, centralized", sec, mb, len(c)))
            print(rows[-1], flush=True)
    pd.DataFrame(rows, columns=["dataset", "rows", "engine", "seconds", "peak_mb", "rules"]).to_csv(
        out, index=False, float_format="%.5g", lineterminator="\n")


if __name__ == "__main__":
    main()
