"""V4 EXPERIMENT (not used by any Phase 3 run): exact LEM2 on integer bitsets.

A step-for-step transcription of the frozen ``roughset.core.induce_lem2`` (V6.1) in which every object set is a
Python int bitmap (bit i = row i after ``reset_index``). Only the set representation changes; every decision that can
influence the output is kept identical:

* blocks: same dict, same insertion order (condition columns in order; values in ``pd.unique`` order), block of
  (a, v) = rows with ``data[a] == v`` (pandas equality, so a NaN value has an empty block, as in the frozen code);
* concepts in ``pd.unique(decision)`` order; lower approximation by the frozen ``lower_approximation``;
* ``choose_best_pair``: candidates in block order, skipped if ``pair in used`` (same list membership semantics),
  overlap = |[t] & G| > 0, ``list.sort`` (stable) on (-overlap, |[t]|, str(pair)) -> first; same RuntimeError;
* the complex block is the AND of its blocks (associative, so it is kept incrementally while T grows; the frozen
  code recomputes the same intersection from U every step);
* ``minimize_complex`` and ``remove_redundant_complexes``: same loops, same removal order, same early ``break``.
Equivalence is established by tests (tests/test_v4_lem2_bitset.py) and by shadow runs, never assumed.
"""
from __future__ import annotations

from typing import Any, List, Sequence

import numpy as np
import pandas as pd

from roughset.core import Rule, lower_approximation


def _bits(mask) -> int:
    """Boolean vector -> int bitmap (bit i = position i)."""
    arr = np.asarray(mask, dtype=bool)
    if not arr.any():
        return 0
    return int.from_bytes(np.packbits(arr, bitorder="little").tobytes(), "little")


def _from_indices(idx, n: int) -> int:
    m = np.zeros(n, dtype=bool)
    m[list(idx)] = True
    return _bits(m)


def build_blocks(data: pd.DataFrame, condition_cols):
    blocks = {}
    for attr in condition_cols:
        col = data[attr]
        for value in pd.unique(col):
            blocks[(attr, value)] = _bits((col == value).to_numpy())
    return blocks


def complex_block(conditions, blocks, universe: int) -> int:
    result = universe
    for pair in conditions:
        result &= blocks[pair]
    return result


def choose_best_pair(blocks, sizes, G: int, used_pairs):
    candidates = []
    for pair, block in blocks.items():
        if pair in used_pairs:
            continue
        overlap = (block & G).bit_count()
        if overlap:
            candidates.append((pair, overlap, sizes[pair]))
    if not candidates:
        raise RuntimeError("No candidate pair can cover the remaining target objects.")
    candidates.sort(key=lambda x: (-x[1], x[2], str(x[0])))
    return candidates[0][0]


def minimize_complex(conditions, B: int, blocks, universe: int):
    conditions = list(conditions)
    changed = True
    while changed and len(conditions) > 1:
        changed = False
        for condition in list(conditions):
            trial = [x for x in conditions if x != condition]
            trial_block = complex_block(trial, blocks, universe)
            if trial_block and not (trial_block & ~B):
                conditions = trial
                changed = True
                break
    return conditions


def build_one_complex(B: int, uncovered: int, blocks, sizes, universe: int):
    G = uncovered
    T: List[Any] = []
    current = universe
    while True:
        if T and current and not (current & ~B):
            break
        best = choose_best_pair(blocks, sizes, G, T)
        T.append(best)
        G &= blocks[best]
        current &= blocks[best]
    T = minimize_complex(T, B, blocks, universe)
    return tuple(T), complex_block(T, blocks, universe)


def remove_redundant_complexes(complexes, B: int):
    complexes = list(complexes)
    changed = True
    while changed and len(complexes) > 1:
        changed = False
        for i in range(len(complexes)):
            covered_by_others = 0
            for j, (_, block) in enumerate(complexes):
                if i != j:
                    covered_by_others |= (block & B)
            if not (B & ~covered_by_others):
                complexes.pop(i)
                changed = True
                break
    return complexes


def induce_lem2(df: pd.DataFrame, condition_cols: Sequence[str], decision_col: str, source: str = "") -> List[Rule]:
    data = df.reset_index(drop=True).copy()
    n = len(data)
    universe = (1 << n) - 1
    blocks = build_blocks(data, condition_cols)
    sizes = {p: b.bit_count() for p, b in blocks.items()}
    rules: List[Rule] = []
    for decision_value in pd.unique(data[decision_col]):
        B = _from_indices(lower_approximation(data, condition_cols, decision_col, decision_value), n)
        if not B:
            continue
        complexes = []
        covered = 0
        while covered != B:
            uncovered = B & ~covered
            T, T_block = build_one_complex(B, uncovered, blocks, sizes, universe)
            complexes.append((T, T_block))
            covered |= (T_block & B)
        complexes = remove_redundant_complexes(complexes, B)
        for T, _ in complexes:
            rules.append(Rule(conditions=T, decision=decision_value, source=source))
    return rules


def induce_lem2_on_reduct(df: pd.DataFrame, reduct: Sequence[str], target: str, source: str = "") -> list[Rule]:
    """Mirror of the frozen ``roughset.pipeline.induce_lem2_on_reduct`` (empty reduct handled identically)."""
    if reduct:
        return induce_lem2(df, list(reduct), target, source=source)
    decisions = pd.unique(df[target])
    if len(df) and len(decisions) == 1:
        return [Rule(conditions=(), decision=decisions[0], source=source)]
    return []
