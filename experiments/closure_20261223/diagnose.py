"""Row-level NoRule attribution by exact counterfactuals.

ORACLE(x, U): does ANY certain rule learnable from U with support >= 1 match x? A certain rule matching x and
supported by u uses only attributes on which x and u agree; adding agreeing attributes only shrinks its block, so such
a rule exists iff the full agreement pattern A(x,u) = {a : x_a = u_a} is non-empty and every training row that also
agrees with x on A(x,u) has u's decision. Checking the distinct agreement patterns is therefore exact, not a sample.

Consequences used as invariants (tested):
  T1  UNION coverage = union of the clients' coverages, so aggregation alone never creates a NoRule row.
  T2  pooled oracle coverage <= union of client oracle coverages: a rule certain on pooled data stays certain at the
      client that holds a supporting row. Fragmentation never removes POTENTIAL certain coverage. Premise: every
      training row is owned by a client (false for the OVERLAP_BOOT control, which leaves rows unassigned).
  T3  a row whose profile occurs in a client with one consistent decision is always matched there.

Exclusive cause of a NoRule row = first true flag in ORDER; the flags themselves are kept (multi-label).
"""
from __future__ import annotations

from typing import Dict, Sequence

import numpy as np
import pandas as pd

ORDER = ("SCHEMA_MISMATCH", "AGGREGATION_LOSS", "PRUNING_LOSS", "SELECTION_LOSS", "CERTAINTY_LIMIT")


def encode(train: pd.DataFrame, test: pd.DataFrame, cols: Sequence[str]):
    """Shared integer codes; -1 = value never seen in the pooled training data."""
    tr, te = np.empty((len(train), len(cols)), np.int32), np.empty((len(test), len(cols)), np.int32)
    for j, c in enumerate(cols):
        code, uniq = pd.factorize(train[c].astype(str))
        tr[:, j] = code
        te[:, j] = pd.Index(uniq).get_indexer(test[c].astype(str))
    return tr, te


def oracle(x: np.ndarray, U: np.ndarray, y: np.ndarray) -> dict:
    """x: (d,), U: (n,d), y: integer decisions. Exact test described in the module docstring (d <= 63)."""
    bit = np.left_shift(np.int64(1), np.arange(U.shape[1], dtype=np.int64))
    key = ((U == x) @ bit).astype(np.int64)
    order = np.lexsort((y, key))
    k, d = key[order], y[order]
    first = np.r_[True, (k[1:] != k[:-1]) | (d[1:] != d[:-1])]
    pat, dec, cnt = k[first], d[first], np.diff(np.r_[np.flatnonzero(first), len(k)])
    cand = pat != 0
    sup = (pat[None, :] & pat[cand][:, None]) == pat[cand][:, None]
    bad = (sup & (dec[None, :] != dec[cand][:, None])).any(axis=1)
    support = (sup * cnt[None, :]).sum(axis=1)
    good = np.flatnonzero(~bad)
    full = pat == (np.int64(1) << U.shape[1]) - 1
    if not len(good):
        return {"exists": False, "support": 0, "decision": -1, "n_decisions": 0, "profile_seen": bool(full.any())}
    best = good[int(np.lexsort((dec[cand][good], -support[good]))[0])]
    return {"exists": True, "support": int(support[best]), "decision": int(dec[cand][best]),
            "n_decisions": int(len(set(dec[cand][good].tolist()))), "profile_seen": bool(full.any())}


def attribute(te: np.ndarray, tr: np.ndarray, ytr: np.ndarray, parts: Dict[str, np.ndarray], rows: np.ndarray,
              M_raw: np.ndarray, M_local_any: np.ndarray, M_central_any: np.ndarray, schema_ok: bool) -> list:
    """One dict per NoRule row. M_*: any-match vectors over ALL test rows."""
    out = []
    for i in rows:
        o = [oracle(te[i], tr[p], ytr[p]) for p in parts.values()]
        pooled = oracle(te[i], tr, ytr)
        best = max(o, key=lambda r: r["support"])
        flags = {"SCHEMA_MISMATCH": not schema_ok, "AGGREGATION_LOSS": bool(M_local_any[i]),
                 "PRUNING_LOSS": bool(M_raw[i]), "SELECTION_LOSS": any(r["exists"] for r in o)}
        flags["CERTAINTY_LIMIT"] = not flags["SELECTION_LOSS"]
        out.append({**flags, "cause": next(c for c in ORDER if flags[c]),
                    "unseen_value": bool((te[i] == -1).any()), "profile_in_train": pooled["profile_seen"],
                    "central_rule_matches": bool(M_central_any[i]), "pooled_certain_rule_exists": pooled["exists"],
                    "best_support": best["support"], "best_decision": best["decision"],
                    "missed_rule_decisions": len({r["decision"] for r in o if r["exists"]})})
    return out
