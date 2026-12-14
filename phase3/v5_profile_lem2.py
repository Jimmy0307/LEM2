"""Bounded local diagnostic of V4 LEM2; not a research benchmark."""
from __future__ import annotations

import argparse
import cProfile
import json
from pathlib import Path
import pstats
import time

import pandas as pd

from roughset.core import induce_lem2 as frozen_lem2
from v4.lem2_bitset import induce_lem2
from v4.shadow import canonical

TARGET_FUNCTIONS = {"lower_approximation", "build_blocks", "choose_best_pair", "build_one_complex",
                    "minimize_complex", "remove_redundant_complexes"}


def profile(frame, features, target):
    if len(frame) > 2000 or len(features) > 24:
        raise ValueError("local-smoke guard: no more than 2000 rows or 24 features")
    started, cpu = time.perf_counter(), time.process_time()
    profiler = cProfile.Profile()
    rules = profiler.runcall(induce_lem2, frame, features, target)
    wall, cpu_seconds = time.perf_counter() - started, time.process_time() - cpu
    frozen = frozen_lem2(frame, features, target)
    stats = pstats.Stats(profiler)
    calls = {}
    for (filename, line, function), (primitive, total, self_seconds, cumulative, callers) in stats.stats.items():
        if function in TARGET_FUNCTIONS:
            calls.setdefault(function, []).append({"file": filename, "line": line, "calls": total,
                                                     "self_elapsed_seconds": self_seconds,
                                                     "cumulative_elapsed_seconds": cumulative})
    return {"mode": "LOCAL_SYNTHETIC_OR_PREPARED_DIAGNOSTIC", "profiled_wall_seconds": wall,
            "profiled_process_cpu_seconds": cpu_seconds, "rule_count": len(rules),
            "frozen_rule_sequence_equal": canonical(rules) == canonical(frozen), "functions": calls,
            "candidate_evaluations": None, "bitmap_operations": None, "peak_rss": None,
            "limitations": "cProfile overhead included; unavailable counters are null; no speedup claim"}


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
    if not isinstance(features, list):
        ap.error("features JSON must be an array")
    from phase3.v5_io import read_local_parquet
    result = profile(read_local_parquet(a.table, features), features, a.target)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)


if __name__ == "__main__":
    main()
