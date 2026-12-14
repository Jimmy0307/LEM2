"""Experimental prepared-table exact reduct checkpoint, separate from Phase 3 runner.

This API accepts a table after the caller has applied the correct training scope
and discretization. It is not a Census launcher, cache, resume or resource guard.
"""
from __future__ import annotations

import argparse
import base64
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import pickle
import platform
import subprocess
import sys
import tempfile
import time

import numpy as np
import pandas as pd

from phase3.fast.reduct import CompressedTable, PosOracle, ReductStats, select_minimum_reduct_fast

VERSION = "v5-prepared-table-checkpoint-2"
REQUIRED_CONTEXT = ("dataset_fingerprint", "training_scope", "row_identity", "discretization", "scientific_parameters")


def compute_checkpoint(frame: pd.DataFrame, features, target: str, path: Path, context: dict, resume=False):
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
    # Includes column order, values, indexes and pandas dtypes. It is an
    # integrity fingerprint, not a cross-version canonical cache key.
    input_hash = hashlib.sha256(pickle.dumps(frame[features + [target]], protocol=5)).hexdigest()
    context_json = json.dumps(context, sort_keys=True, allow_nan=False)
    code_hash = hashlib.sha256()
    for name in ("fast/reduct.py", "fast/wide_exact.py", "v5_reduct_checkpoint.py"):
        code_hash.update((Path(__file__).parent / name).read_bytes())
    code_hash.update((Path(__file__).parent.parent / "roughset" / "reduct.py").read_bytes())
    code_sha = code_hash.hexdigest()
    if path.exists():
        if not resume:
            raise FileExistsError(path)
        from roughset.reduct import ReductSelectionResult
        record = json.loads(path.read_text(encoding="utf-8"))
        checksum = record.pop("record_sha256", None)
        encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
        if (checksum != hashlib.sha256(encoded).hexdigest() or record.get("version") != VERSION
                or record.get("state") != "REDUCT_COMPLETE" or record.get("input_sha256") != input_hash
                or record.get("code_sha256") != code_sha or record.get("context") != json.loads(context_json)
                or record.get("features") != features or record.get("target") != target
                or record.get("pandas_version") != pd.__version__ or record.get("numpy_version") != np.__version__
                or record.get("python_version") != platform.python_version()):
            raise ValueError("checkpoint identity or integrity mismatch; resume refused")
        result = record["result"]
        result["candidate_reducts"] = tuple(tuple(x) for x in result["candidate_reducts"])
        result["selected_reduct"] = tuple(result["selected_reduct"])
        return ReductSelectionResult(**result)
    stats = ReductStats()
    result = select_minimum_reduct_fast(frame, features, target, stats=stats)
    table = CompressedTable(frame, features, target)
    oracle = PosOracle(table, ReductStats())
    full_pos = oracle.pos(tuple(range(len(features))))
    if features:
        positive = (frame.groupby(features, dropna=False, observed=True, sort=False)[target]
                    .transform("nunique", dropna=False).to_numpy() == 1)
    else:
        positive = np.full(len(frame), frame[target].nunique(dropna=False) == 1, dtype=bool)
    if int(np.count_nonzero(positive)) != full_pos:
        raise RuntimeError("full positive-region membership disagrees with POS oracle")
    packed = np.packbits(positive, bitorder="little").tobytes()
    index = {name: i for i, name in enumerate(features)}
    candidates = result.candidate_reducts
    if (not candidates or len(set(candidates)) != len(candidates)
            or len(candidates) != result.candidate_count
            or tuple(sorted(candidates)) != candidates
            or result.selected_reduct != candidates[0]
            or any(len(candidate) != result.minimum_reduct_size or
                   oracle.pos(tuple(index[a] for a in candidate)) != full_pos for candidate in candidates)):
        raise RuntimeError("reduct verification failed")
    solutions_bytes = json.dumps(candidates, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    record = {"state": "REDUCT_COMPLETE", "version": VERSION, "solver": "v4-dispatch",
              "input_sha256": input_hash, "code_sha256": code_sha, "context": json.loads(context_json),
              "pandas_version": pd.__version__, "numpy_version": np.__version__,
              "python_version": platform.python_version(), "features": features, "target": target,
              "row_count": len(frame), "full_positive_region_size": full_pos,
              "full_positive_region": {"encoding": "base64-packbits-little-row-position", "data": base64.b64encode(packed).decode("ascii"),
                                       "sha256": hashlib.sha256(packed).hexdigest(), "n_bits": len(frame)},
              "optimality_proven": True, "enumeration_complete": True,
              "solution_storage_manifest": {"format": "inline-json", "solution_count": len(candidates)},
              "solution_sha256": hashlib.sha256(solutions_bytes).hexdigest(),
              "result": asdict(result), "stats": stats.as_dict()}
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    record["record_sha256"] = hashlib.sha256(encoded).hexdigest()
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
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--memory-budget", type=float, default=2, help="GiB; sampled process RSS")
    parser.add_argument("--internal-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 0 < args.timeout <= 600 or not 0 < args.memory_budget <= 2:
        parser.error("local smoke limits: timeout <=600s and memory <=2 GiB")
    if not args.internal_worker:
        import psutil
        cmd = [sys.executable, "-m", "phase3.v5_reduct_checkpoint", *sys.argv[1:], "--internal-worker"]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
        proc = subprocess.Popen(cmd, env=env)
        start = time.monotonic()
        try:
            try:
                monitored = psutil.Process(proc.pid)
            except psutil.NoSuchProcess:
                raise SystemExit(proc.wait())
            while proc.poll() is None:
                if time.monotonic() - start > args.timeout:
                    proc.kill()
                    proc.wait()
                    raise SystemExit("REDUCT_TIMEOUT")
                try:
                    rss = monitored.memory_info().rss + sum(p.memory_info().rss for p in monitored.children(recursive=True))
                except psutil.Error:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                        raise SystemExit("REDUCT_RESOURCE_BLOCKED: memory unavailable")
                    break
                if rss > args.memory_budget * 1024**3:
                    proc.kill()
                    proc.wait()
                    raise SystemExit("REDUCT_RESOURCE_BLOCKED: memory budget")
                time.sleep(0.1)
            raise SystemExit(proc.wait())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    features = json.loads(args.features_json.read_text(encoding="utf-8"))
    if not isinstance(features, list):
        parser.error("features JSON must be an array")
    context = json.loads(args.context.read_text(encoding="utf-8"))
    from phase3.v5_io import read_local_parquet
    frame = read_local_parquet(args.table, features)
    result = compute_checkpoint(frame, features, args.target, args.out, context, resume=args.resume)
    print(json.dumps({"state": "REDUCT_COMPLETE", "minimum_size": result.minimum_reduct_size,
                      "candidate_count": result.candidate_count, "checkpoint": str(args.out)}))


if __name__ == "__main__":
    main()
