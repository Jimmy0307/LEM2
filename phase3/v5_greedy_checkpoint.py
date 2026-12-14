"""Separately labelled greedy-control persistence; no exactness claim."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import pickle
import platform
import tempfile

import numpy as np
import pandas as pd

from phase3.fast.greedy import cache_entries_for, greedy_pos_iter


def compute_greedy(frame, features, target, path, context, resume=False):
    path = Path(path)
    features = list(features)
    identity = {"input_sha256": hashlib.sha256(pickle.dumps(frame[features + [target]], protocol=5)).hexdigest(),
                "context": context, "features": features, "target": target,
                "python_version": platform.python_version(), "numpy_version": np.__version__,
                "pandas_version": pd.__version__,
                "algorithm_sha256": hashlib.sha256((Path(__file__).parent / "fast/greedy.py").read_bytes()).hexdigest()}
    if path.exists():
        if not resume:
            raise FileExistsError(path)
        rec = json.loads(path.read_text(encoding="utf-8"))
        check = rec.pop("record_sha256", None)
        encoded = json.dumps(rec, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
        if (check != hashlib.sha256(encoded).hexdigest() or rec.get("identity") != identity
                or rec.get("state") != "GREEDY_COMPLETE"):
            raise ValueError("greedy checkpoint identity or integrity mismatch; resume refused")
        return rec
    result = greedy_pos_iter(frame, features, target, cache_entries_for(len(frame), 64 * 1024 * 1024))
    if result.positive_region != result.full_positive_region:
        raise RuntimeError("greedy result did not preserve POS")
    rec = {"state": "GREEDY_COMPLETE", "kind": "GREEDY", "identity": identity,
           "selected_reduct": list(result.selected), "full_positive_region_size": result.full_positive_region,
           "selected_positive_region_size": result.positive_region, "is_minimum_cardinality": False}
    encoded = json.dumps(rec, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    rec["record_sha256"] = hashlib.sha256(encoded).hexdigest()
    encoded = json.dumps(rec, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        os.link(name, path)
    finally:
        os.unlink(name)
    return rec
