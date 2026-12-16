"""Small paired diagnostic of exhaustive and lazy persistent exact search."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import time

from phase3.v5_io import read_local_parquet
from phase3.v5_lazy_persistent import search as lazy
from phase3.v5_persistent_exact import iter_solutions, search as exhaustive


def benchmark(frame, features, target, out):
    if len(frame) > 1000 or len(features) > 12:
        raise ValueError("benchmark guard: <=1000 rows and <=12 features")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    context = {"dataset_fingerprint": "paired-diagnostic", "training_scope": {"control": "C1", "scope": "fixture"},
               "row_identity": "ordered-paired-diagnostic", "discretization": "already-discrete",
               "scientific_parameters": {"reduct": "all-minimum", "fixture": "paired"}}
    reports = {}
    for name, solver in (("exhaustive", exhaustive), ("lazy", lazy)):
        start = time.perf_counter()
        result = solver(frame, features, target, out / f"{name}.sqlite", context, max_seconds=60)
        elapsed = time.perf_counter() - start
        if not result["enumeration_complete"]:
            raise RuntimeError(f"{name} search incomplete")
        reports[name] = {"wall_seconds": elapsed, "candidate_count": result["candidate_count"],
                         "minimum_size": result["minimum_size"], "selected_reduct": result["selected_reduct"],
                         "work_units": result.get("subsets_checked", result.get("nodes_checked"))}
    left = sorted(iter_solutions(out / "exhaustive.sqlite"))
    right = sorted(iter_solutions(out / "lazy.sqlite"))
    if left != right:
        raise RuntimeError("candidate-set mismatch")
    return {"rows": len(frame), "features": len(features), "candidate_set_equal": True, "results": reports,
            "interpretation": "single small prepared input; work units differ; not formal performance evidence"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--table", type=Path, required=True)
    ap.add_argument("--features-json", type=Path, required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.resolve() in (a.table.resolve(), a.features_json.resolve()) or a.out.resolve() in a.table.resolve().parents:
        ap.error("output must not overlap the table")
    features = json.loads(a.features_json.read_text(encoding="utf-8"))
    frame = read_local_parquet(a.table, features, max_rows=1000, max_features=12)
    report = benchmark(frame, features, a.target, a.out)
    report["table_sha256"] = hashlib.sha256(a.table.read_bytes()).hexdigest()
    (a.out / "REPORT.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
