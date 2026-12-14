"""V4 EXPERIMENT: run the bitset LEM2 next to the frozen LEM2 inside real Phase 3 runs.

install(record_path, mode):
  shadow   every LEM2 call runs the bitset implementation AND the frozen one on the same input, records whether the
           rule lists are identical (order, conditions, decisions, sources) and both times, and RETURNS THE FROZEN
           RULES, so the run output is the V3 output by construction;
  replace  only the bitset rules are computed and returned (used to compare whole checkpoints with a plain V3 run).
Records: JSONL, one line per call {match, t_frozen, t_bitset, rows, attrs, rules}; a mismatch also stores both rule
lists (repr) for diagnosis.
"""
from __future__ import annotations

import json
import os
import time

from roughset.pipeline import induce_lem2_on_reduct as frozen

from .lem2_bitset import induce_lem2_on_reduct as bitset


def canonical(rules):
    return [(tuple((a, repr(v)) for a, v in r.conditions), repr(r.decision), r.source) for r in rules]


def install(record_path: str, mode: str = "shadow"):
    import phase3.controls as K
    import phase3.fast.induce as FI
    if mode not in ("shadow", "replace"):
        raise ValueError(mode)
    fh = open(record_path, "a", buffering=1)

    def lem2(df, reduct, target, source=""):
        t0 = time.perf_counter()
        b = bitset(df, reduct, target, source=source)
        t1 = time.perf_counter()
        rec = {"pid": os.getpid(), "rows": len(df), "attrs": len(reduct), "rules": len(b),
               "t_bitset": round(t1 - t0, 6)}
        if mode == "replace":
            fh.write(json.dumps(rec) + "\n")
            return b
        f = frozen(df, reduct, target, source=source)
        t2 = time.perf_counter()
        rec.update(t_frozen=round(t2 - t1, 6), match=canonical(f) == canonical(b))
        if not rec["match"]:
            rec.update(frozen=repr(canonical(f))[:20000], bitset=repr(canonical(b))[:20000])
        fh.write(json.dumps(rec) + "\n")
        return f

    K.induce_lem2_on_reduct = lem2
    FI.induce_lem2_on_reduct = lem2
    return lem2
