"""Experimental prepared-table exact reduct checkpoint, separate from Phase 3 runner.

This API accepts a table after the caller has applied the correct training scope
and discretization. It is not a Census launcher, cache, resume or resource guard.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import pickle
import tempfile

import pandas as pd

from phase3.fast.reduct import CompressedTable, PosOracle, ReductStats, select_minimum_reduct_fast

VERSION = "v5-prepared-table-checkpoint-1"
REQUIRED_CONTEXT = ("dataset_fingerprint", "training_scope", "row_identity", "discretization", "scientific_parameters")


def compute_checkpoint(frame: pd.DataFrame, features, target: str, path: Path, context: dict):
    """Compute every minimum reduct, validate POS, and atomically persist it.

    Each unique training scope needs its own output path and context. The
    checkpoint must not already exist. Partial searches write no checkpoint.
    """
    features = list(features)
    if not isinstance(context, dict) or any(not context.get(k) for k in REQUIRED_CONTEXT):
        raise ValueError("complete training-scope context required")
    if not isinstance(target, str) or any(not isinstance(f, str) for f in features):
        raise ValueError("target and feature names must be strings")
    if len(set(frame.columns)) != len(frame.columns) or len(set(features)) != len(features):
        raise ValueError("duplicate column or feature names")
    if target in features or target not in frame or any(f not in frame for f in features):
        raise ValueError("invalid target or feature list")
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    # Includes column order, values, indexes and pandas dtypes. It is an
    # integrity fingerprint, not a cross-version canonical cache key.
    input_hash = hashlib.sha256(pickle.dumps(frame[features + [target]], protocol=5)).hexdigest()
    context_json = json.dumps(context, sort_keys=True, allow_nan=False)
    stats = ReductStats()
    result = select_minimum_reduct_fast(frame, features, target, stats=stats)
    table = CompressedTable(frame, features, target)
    oracle = PosOracle(table, ReductStats())
    full_pos = oracle.pos(tuple(range(len(features))))
    index = {name: i for i, name in enumerate(features)}
    candidates = result.candidate_reducts
    if (not candidates or len(set(candidates)) != len(candidates)
            or len(candidates) != result.candidate_count
            or tuple(sorted(candidates)) != candidates
            or result.selected_reduct != candidates[0]
            or any(len(candidate) != result.minimum_reduct_size or
                   oracle.pos(tuple(index[a] for a in candidate)) != full_pos for candidate in candidates)):
        raise RuntimeError("reduct verification failed")
    record = {"state": "REDUCT_COMPLETE", "version": VERSION, "solver": "v4-dispatch",
              "input_sha256": input_hash, "context": json.loads(context_json),
              "pandas_version": pd.__version__, "features": features, "target": target,
              "row_count": len(frame), "full_positive_region_size": full_pos,
              "optimality_proven": True, "enumeration_complete": True,
              "result": asdict(result), "stats": stats.as_dict()}
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        # Exclusive creation prevents silently overwriting another result.
        os.link(temporary, path)
    finally:
        os.unlink(temporary)
    return result


def main():
    parser = argparse.ArgumentParser(description="Experimental exact search on ONE already-prepared Parquet table")
    parser.add_argument("--table", type=Path, required=True)
    parser.add_argument("--features-json", type=Path, required=True, help="JSON array in feature order")
    parser.add_argument("--target", required=True)
    parser.add_argument("--context", type=Path, required=True, help="scope and scientific context JSON")
    parser.add_argument("--out", type=Path, required=True, help="new checkpoint; never overwrites")
    args = parser.parse_args()
    features = json.loads(args.features_json.read_text(encoding="utf-8"))
    if not isinstance(features, list):
        parser.error("features JSON must be an array")
    context = json.loads(args.context.read_text(encoding="utf-8"))
    frame = pd.read_parquet(args.table)
    result = compute_checkpoint(frame, features, args.target, args.out, context)
    print(json.dumps({"state": "REDUCT_COMPLETE", "minimum_size": result.minimum_reduct_size,
                      "candidate_count": result.candidate_count, "checkpoint": str(args.out)}))


if __name__ == "__main__":
    main()
