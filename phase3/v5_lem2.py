"""Experimental V4 bitset LEM2 with reused equivalence classes.

Not wired into Phase 3 execution or acceptance. Rule semantics follow V4.
"""
from __future__ import annotations

import pandas as pd

from roughset.core import Rule, equivalence_classes
from v4.lem2_bitset import _from_indices, build_blocks, build_one_complex, remove_redundant_complexes


def lower_masks(data, condition_cols, decision_col):
    """Use frozen pandas equivalence classes once, preserving decision order and NA equality."""
    groups = None
    n = len(data)
    for value in pd.unique(data[decision_col]):
        concept = set(data.index[data[decision_col] == value])
        if groups is None:
            groups = equivalence_classes(data, condition_cols)
        lower = set()
        for group in groups:
            if group <= concept:
                lower |= group
        yield value, _from_indices(lower, n)


def induce_lem2(df, condition_cols, decision_col, source=""):
    data = df.reset_index(drop=True).copy()
    universe = (1 << len(data)) - 1
    blocks = build_blocks(data, condition_cols)
    sizes = {p: b.bit_count() for p, b in blocks.items()}
    rules = []
    for value, lower in lower_masks(data, condition_cols, decision_col):
        if not lower:
            continue
        complexes, covered = [], 0
        while covered != lower:
            conditions, block = build_one_complex(lower, lower & ~covered, blocks, sizes, universe)
            complexes.append((conditions, block))
            covered |= block & lower
        for conditions, _ in remove_redundant_complexes(complexes, lower):
            rules.append(Rule(conditions=conditions, decision=value, source=source))
    return rules


def induce_lem2_on_reduct(df, reduct, target, source=""):
    if reduct:
        return induce_lem2(df, list(reduct), target, source)
    decisions = pd.unique(df[target])
    if len(df) and len(decisions) == 1:
        return [Rule(conditions=(), decision=decisions[0], source=source)]
    return []
