"""Default-class variants for the V1/V2 sensitivity study (2026-12-02). The frozen core is NOT modified.

V1   = frozen roughset.evaluation.majority_class_from_clients (56e293c): labels cast to str, Counter order,
       most_common -> ties resolved by first insertion (client order, then value_counts order).
V2a  = deterministic tie-break ONLY: str-cast counts, ties -> min by (type name, repr).
V2b  = label-type preservation ONLY: native-label counts, legacy Counter/most_common tie order.
V2   = Codex 272c94a (both changes): native-label counts, ties -> min by (type name, repr).
The V2 tie rule is copied from 272c94a:roughset/evaluation.py:_deterministic_majority_class.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

import pandas as pd

from roughset.evaluation import majority_class_from_clients as _v1_frozen


def _deterministic(counts: Mapping[Any, int]) -> Any:
    if not counts:
        raise ValueError("No class labels available for default class.")
    highest = max(int(c) for c in counts.values())
    winners = [label for label, c in counts.items() if int(c) == highest]
    return min(winners, key=lambda label: (type(label).__name__, repr(label)))


def _counts(clients: Mapping[str, pd.DataFrame], target: str, cast_str: bool) -> Counter:
    counts: Counter = Counter()
    for df in clients.values():
        col = df[target].astype(str) if cast_str else df[target]
        counts.update(col.value_counts().to_dict())
    return counts


def v1(clients, target):
    return _v1_frozen(clients, target)


def v2a(clients, target):
    return _deterministic(_counts(clients, target, True))


def v2b(clients, target):
    c = _counts(clients, target, False)
    if not c:
        raise ValueError("No client labels available for default class.")
    return c.most_common(1)[0][0]


def v2(clients, target):
    return _deterministic(_counts(clients, target, False))


def top_tie_size(clients, target) -> int:
    c = _counts(clients, target, True)
    hi = max(c.values())
    return sum(1 for v in c.values() if v == hi)


VARIANTS = {"V1": v1, "V2a_tiebreak_only": v2a, "V2b_type_only": v2b, "V2_both": v2}
