"""Partition-invariance / resume check: two run directories must hold identical model content.

Ignored fields (machine-dependent): seconds, wall_seconds, peak_rss_mb, reduct_seconds, evidence-file names.
Evidence parquet files are compared by content SHA-256 of their row data.
usage: python -m phase3.compare_runs RUN_A RUN_B OUT_JSON
"""
from __future__ import annotations

import glob
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

VOLATILE = {"seconds", "wall_seconds", "peak_rss_mb", "reduct_seconds", "lem2_seconds", "evidence_files",
            "contract_sha256", "execution",
            # V3 (A5): machine / history dependent records; the scientific content and the deterministic
            # work counters (perf) and reuse keys stay compared
            "resources", "attempts", "elementwise_check"}


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in sorted(o.items()) if k not in VOLATILE}
    if isinstance(o, list):
        return [strip(v) for v in o]
    return o


def digest(run):
    out = {}
    for p in sorted(glob.glob(f"{run}/checkpoints/*/*.json")):
        out[str(Path(p).relative_to(run))] = hashlib.sha256(json.dumps(strip(json.loads(Path(p).read_text())),
                                                                       sort_keys=True).encode()).hexdigest()
    for p in sorted(glob.glob(f"{run}/checkpoints/*/*.parquet")):
        df = pd.read_parquet(p)
        out[str(Path(p).relative_to(run))] = hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()
    return out


def main(a, b, out):
    da, db = digest(a), digest(b)
    diff = sorted(k for k in set(da) | set(db) if da.get(k) != db.get(k))
    rec = {"run_a": a, "run_b": b, "files_a": len(da), "files_b": len(db), "differences": diff[:50],
           "n_differences": len(diff), "status": "IDENTICAL" if not diff and da else "DIFFERENT"}
    Path(out).write_text(json.dumps(rec, indent=1))
    print(json.dumps({k: rec[k] for k in ("files_a", "files_b", "n_differences", "status")}))
    return int(rec["status"] != "IDENTICAL")


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
