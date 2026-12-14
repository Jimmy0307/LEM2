"""Small paired V4/V5 LEM2 comparison; experimental and not formal acceptance."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path
import statistics
import time

import numpy as np
import pandas as pd

from phase3.v5_lem2 import induce_lem2 as candidate
from v4.lem2_bitset import induce_lem2 as baseline
from v4.shadow import canonical


def benchmark(frame, features, target, repeats=5):
    if len(frame) > 2000 or len(features) > 24 or not 1 <= repeats <= 10:
        raise ValueError("local smoke limits: <=2000 rows, <=24 features, 1–10 repeats")
    b = canonical(baseline(frame, features, target))
    v = canonical(candidate(frame, features, target))
    if b != v:
        raise RuntimeError("rule parity failed; benchmark aborted")
    samples = {"v4": [], "v5": []}
    funcs = {"v4": baseline, "v5": candidate}
    for i in range(repeats):
        for name in (("v4", "v5") if i % 2 == 0 else ("v5", "v4")):
            start = time.perf_counter()
            rules = funcs[name](frame, features, target)
            samples[name].append(time.perf_counter() - start)
            if canonical(rules) != b:
                raise RuntimeError("rule parity failed during benchmark")
    medians = {k: statistics.median(v) for k, v in samples.items()}
    return {"rows": len(frame), "features": len(features), "repeats": repeats, "rule_count": len(b),
            "rule_sequence_parity": True, "wall_seconds_samples": samples, "median_wall_seconds": medians,
            "v4_over_v5_median": medians["v4"] / medians["v5"] if medians["v5"] else None,
            "python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
            "interpretation": "small local diagnostic on one input; not formal acceptance or general performance"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--table", type=Path, required=True)
    ap.add_argument("--features-json", type=Path, required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.resolve() in (a.table.resolve(), a.features_json.resolve()):
        ap.error("output must not overwrite an input")
    features = json.loads(a.features_json.read_text(encoding="utf-8"))
    from phase3.v5_io import read_local_parquet
    result = benchmark(read_local_parquet(a.table, features), features, a.target, a.repeats)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)


if __name__ == "__main__":
    main()
