"""Traced / relaxed LEM2 on integer bitsets. tau = 1 is the frozen classical LEM2, rule for rule.

Classical LEM2 stops growing a complex T when [T] is a subset of the lower approximation B. For a certain rule
[T] <= concept K implies [T] <= B (every elementary set inside [T] lies in K), so "purity of [T] w.r.t. K = 1" is the
same test. RELAXED LEM2 replaces 1 by tau in (0.5, 1]:

  goal set   B_tau = objects whose elementary set E has P(K | E) >= tau      (Ziarko's beta-lower approximation)
  stop rule  |[T] & K| / |[T]| >= tau                                         (instead of [T] <= B)

Everything else (pair choice, minimisation order, redundancy removal, concept order) is the frozen procedure. Relaxed
LEM2 is a NEW variant for this study, not classical LEM2; it terminates because the full description of any object in
B_tau already satisfies the stop rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence

import numpy as np
import pandas as pd

from roughset.core import Rule
from v4.lem2_bitset import _bits, build_blocks, choose_best_pair, complex_block, remove_redundant_complexes

EPS = 1e-12


@dataclass
class Induction:
    raw: List[Rule]        # complexes in generation order, before redundancy removal
    rules: List[Rule]      # final local covering = canonical LEM2 output when tau == 1


def _pure(block: int, concept: int, tau: float) -> bool:
    size = block.bit_count()
    return size > 0 and (block & concept).bit_count() >= tau * size - EPS * size


def _goal_masks(data: pd.DataFrame, cols: Sequence[str], y: np.ndarray, tau: float):
    g = data.groupby(list(cols), sort=False, dropna=False).ngroup().to_numpy()
    size = np.bincount(g)
    for d in pd.unique(y):
        hit = np.bincount(g, weights=(y == d).astype(float))
        yield d, (hit >= tau * size - EPS * size)[g]


def _grow(goal_left: int, concept: int, tau: float, blocks, sizes, universe: int):
    T: list = []
    G, cur = goal_left, universe
    while not (T and _pure(cur, concept, tau)):
        best = choose_best_pair(blocks, sizes, G, T)
        T.append(best)
        G &= blocks[best]
        cur &= blocks[best]
    changed = True
    while changed and len(T) > 1:                      # frozen minimise loop with the relaxed test
        changed = False
        for cond in list(T):
            trial = [x for x in T if x != cond]
            if _pure(complex_block(trial, blocks, universe), concept, tau):
                T, changed = trial, True
                break
    return tuple(T), complex_block(T, blocks, universe)


def induce(df: pd.DataFrame, cols: Sequence[str], target: str, tau: float = 1.0, source: str = "") -> Induction:
    if not 0.5 < tau <= 1.0:
        raise ValueError("tau must be in (0.5, 1]")
    data = df.reset_index(drop=True)
    universe = (1 << len(data)) - 1
    blocks = build_blocks(data, cols)
    sizes = {p: b.bit_count() for p, b in blocks.items()}
    y = data[target].to_numpy()
    raw, rules = [], []
    for d, goal in _goal_masks(data, cols, y, tau):
        B, K = _bits(goal), _bits(y == d)
        complexes, covered = [], 0
        while B & ~covered:
            T, block = _grow(B & ~covered, K, tau, blocks, sizes, universe)
            complexes.append((T, block))
            covered |= block & B
        raw += [Rule(T, d, source) for T, _ in complexes]
        rules += [Rule(T, d, source) for T, _ in remove_redundant_complexes(complexes, B)] if complexes else []
    return Induction(raw, rules)


def dedup(rules: Sequence[Rule]) -> List[Rule]:
    """UNION semantics of roughset.federated.union_rules: first copy of every (antecedent, decision) key."""
    seen, out = set(), []
    for r in rules:
        if r.key not in seen:
            seen.add(r.key)
            out.append(r)
    return out


def bootstrap_rules(df: pd.DataFrame, cols, target: str, m: int, seed: int, source: str = "") -> List[List[Rule]]:
    """LEM2 on m bootstrap resamples drawn INSIDE one client (E6). Never mixes rows of different clients."""
    rng = np.random.default_rng(seed)
    data = df.reset_index(drop=True)
    return [induce(data.iloc[rng.integers(0, len(data), len(data))], cols, target, 1.0, source).rules for _ in range(m)]


def k_cover(base: Sequence[Rule], pool: Sequence[Rule], M_base: np.ndarray, M_pool: np.ndarray, y: np.ndarray,
            k: int) -> List[Rule]:
    """Coverage-aware selection: add locally certain pool rules until each training object that can be is covered k times.

    M_* are (rows, rules) match matrices on the client's own training rows. Greedy: largest number of still
    under-covered objects first, ties by larger support then pool order. base rules are always kept.
    """
    dec = np.array([str(r.decision) for r in pool], dtype=object)
    ok = np.array([bool(M_pool[:, j].any()) and bool((y[M_pool[:, j]] == dec[j]).all()) for j in range(len(pool))],
                  dtype=bool)
    have = {r.key for r in base}
    ok &= np.array([r.key not in have for r in pool], dtype=bool)
    need = np.maximum(k - M_base.sum(axis=1), 0)
    cand, chosen = np.flatnonzero(ok), []
    P = M_pool[:, cand].astype(np.int32)
    size = P.sum(axis=0)
    alive = np.ones(len(cand), dtype=bool)
    while alive.any():
        gain = np.where(alive, (need > 0).astype(np.int32) @ P, -1)
        best = int(np.lexsort((np.arange(len(cand)), -size, -gain))[0])
        if gain[best] <= 0:
            break
        chosen.append(pool[cand[best]])
        need = np.maximum(need - P[:, best], 0)
        alive[best] = False
    return [*base, *chosen]
