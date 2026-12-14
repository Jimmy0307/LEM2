"""Bounded V3 versus V4-wide exact comparison on one prepared table."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time

import pandas as pd

from phase3.fast.reduct import ReductStats, _select_minimum_reduct_v3
from phase3.fast.wide_exact import select_minimum_reduct_wide


def benchmark(frame, features, target):
    if len(frame) > 1000 or len(features) > 12:
        raise ValueError("benchmark guard: <=1000 rows and <=12 features")
    outputs = {}
    for name, solve in (("v3", _select_minimum_reduct_v3), ("v4_wide", select_minimum_reduct_wide)):
        stats = ReductStats()
        start = time.perf_counter()
        result = solve(frame, features, target, stats=stats)
        wall = time.perf_counter() - start
        outputs[name] = {"wall_seconds": wall, "result": asdict(result), "stats": stats.as_dict()}
    parity = outputs["v3"]["result"] == outputs["v4_wide"]["result"]
    if not parity:
        raise RuntimeError("complete candidate-set parity failed")
    return {"rows": len(frame), "features": len(features), "parity": parity, "results": outputs,
            "interpretation": "single small prepared input, no warmup, not representative or formal acceptance"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--table", type=Path, required=True)
    ap.add_argument("--features-json", type=Path, required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.resolve() in (a.table.resolve(), a.features_json.resolve()):
        ap.error("output must not overwrite an input")
    features = json.loads(a.features_json.read_text(encoding="utf-8"))
    from phase3.v5_io import read_local_parquet
    report = benchmark(read_local_parquet(a.table, features, max_rows=1000, max_features=12), features, a.target)
    report["table_sha256"] = hashlib.sha256(a.table.read_bytes()).hexdigest()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, default=str)


if __name__ == "__main__":
    main()
