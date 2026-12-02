"""Equality-rule support counts on Spark (pooled training rows; same string semantics as fedrs.build_context).

support(r) = |{x in pooled : antecedent(r)(x) and str(y(x)) == str(decision(r))}|, with the attribute test
`frame[a].astype(str) == str(v)` exactly as `engines.equality_eval` / `fedrs.predict` encode it.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import equality_eval as EV


def spark_support_counts(sbe, rules, pooled: pd.DataFrame, target: str):
    rules = tuple(rules)
    attrs, vocab, (codes,) = EV._encode([pooled], rules)
    rule_codes = EV._rule_codes(rules, attrs, vocab)
    y = pooled[target].astype(str).to_numpy()
    yv = {}
    for s in y:
        yv.setdefault(s, len(yv))
    y_codes = np.fromiter((yv[s] for s in y), dtype=np.int64, count=len(y))
    dec = [yv.get(str(r.decision), -1) for r in rules]   # unseen decision -> -1 never equals a y code
    return [int(c) for c in sbe.support_counts(codes, rule_codes, y_codes, dec)]


def pooled_training(data, scenario):
    """Pooled discretized training clients exactly as engines.trace.equality_run builds them."""
    from ..trace import _prepare
    sp, raw, cond, clients, test = _prepare(data, scenario)
    return pd.concat(list(clients.values()), ignore_index=True), clients, cond
