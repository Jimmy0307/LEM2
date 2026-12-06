"""F3 == C1 and F4 == C1 exact parity that survives arm-level checkpoints (Phase 3 V3, A5).

Each parity arm (C1, F3, F4) stores a digest of exactly the objects the V2 check ``runner.exact_parity`` compares:
rules (conditions, decision) in order, default class, discretization, the aggregate rows, and every per-row
evidence array except ``*__n_matched`` through its ``astype(str)`` view. Equal objects give equal digests; unequal
objects give equal digests only on a SHA-256 collision. Float rows are encoded with ``float.hex`` after mapping
-0.0 to 0.0 (V2 ``==`` treats them as equal); a NaN in a parity row fails the check (V2 ``==`` is False for NaN).
When C1, F3 and F4 are all in memory (no resume inside the budget) the V2 element-wise check runs as well and both
must pass; it is recorded under ``elementwise_check`` (volatile: absent after a mid-budget resume).
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
import pandas as pd

PARITY_ARMS = ("C1", "F3", "F4")


def _canon(o):
    if isinstance(o, dict):
        return {str(k): _canon(v) for k, v in sorted(o.items(), key=lambda kv: str(kv[0]))}
    if isinstance(o, (list, tuple)):
        return [_canon(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        if math.isnan(f):
            return {"__nan__": True}
        return {"__f__": (0.0 if f == 0.0 else f).hex()}
    return o


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(_canon(obj), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _has_nan(o) -> bool:
    if isinstance(o, dict):
        return any(_has_nan(v) for v in o.values())
    if isinstance(o, (list, tuple)):
        return any(_has_nan(v) for v in o)
    return isinstance(o, (float, np.floating)) and math.isnan(float(o))


def array_digest(values) -> str:
    s = pd.Series(values).astype(str).to_numpy()
    h = hashlib.sha256(str(len(s)).encode())
    for v in s:
        b = str(v).encode()
        h.update(len(b).to_bytes(8, "little"))
        h.update(b)
    return h.hexdigest()


def parity_digest(res) -> dict:
    per_row = {split: {k: array_digest(v) for k, v in sorted(ev.items()) if not k.endswith("__n_matched")}
               for split, ev in sorted(res.evidence.items())}
    return {"rules_sha256": _sha([(r["conditions"], r["decision"]) for r in res.rules]),
            "default_class": str(res.meta["default_class"]),
            "discretization": res.meta["discretization"],
            "rows_sha256": _sha(res.rows), "rows_have_nan": _has_nan(res.rows),
            "per_row": per_row}


def digest_parity(a: dict, b: dict) -> dict:
    checks = {"rules": a["rules_sha256"] == b["rules_sha256"],
              "default_class": a["default_class"] == b["default_class"],
              "discretization": a["discretization"] == b["discretization"],
              "rows": a["rows_sha256"] == b["rows_sha256"] and not a["rows_have_nan"] and not b["rows_have_nan"],
              "per_row_predictions": a["per_row"] == b["per_row"]}
    checks["pass"] = all(checks.values())
    return checks
