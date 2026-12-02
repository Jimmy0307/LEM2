"""Exact LEM2 engine (classical minimum reduct + LEM2) on interchangeable compute primitives.

Mirrors, step for step, the frozen reference used by `harness.components.Lem2Adapter`:
  roughset.reduct.select_minimum_reduct   (exact minimum-cardinality POS reduct, lexicographic first)
  roughset.pipeline.induce_lem2_on_reduct (empty reduct -> TRUE -> d)
  roughset.core.induce_lem2 / build_one_complex / choose_best_pair / minimize_complex / remove_redundant_complexes

The backend computes POS sizes, lower approximations, block intersections and popcounts; the host replays every
decision with the reference's own keys: candidate sort (-|[t] & G|, |[t]|, str(pair)), first-found deletions,
decision order = pd.unique, block order = (reduct attribute order, pd.unique value order).
"""
from __future__ import annotations

import itertools
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

from roughset.core import Rule


def _codes(df: pd.DataFrame, cols: Sequence[str]) -> Tuple[np.ndarray, List[np.ndarray]]:
    """Integer codes per column in pd.unique order (NaN is its own value, as in groupby(dropna=False))."""
    codes, uniques = [], []
    for c in cols:
        k, u = pd.factorize(df[c], use_na_sentinel=False)
        codes.append(k.astype(np.int32))
        uniques.append(np.asarray(u, dtype=object))
    mat = np.stack(codes, axis=1) if codes else np.zeros((len(df), 0), dtype=np.int32)
    return mat, uniques


def _y_codes(series: pd.Series) -> np.ndarray:
    return pd.factorize(series, use_na_sentinel=False)[0].astype(np.int32)


# ------------------------------------------------------------------------------------------------ reduct
def select_minimum_reduct(df: pd.DataFrame, features: Sequence[str], target: str, be) -> Tuple[Tuple[str, ...], int]:
    feats = list(features)
    codes, _ = _codes(df, feats)
    y = _y_codes(df[target])
    dc, dy = be.asarray(codes), be.asarray(y)
    col = {f: i for i, f in enumerate(feats)}

    def pos(attrs):
        return be.positive_region_size(dc[:, [col[a] for a in attrs]], dy)

    full = pos(feats)
    for size in range(0, len(feats) + 1):
        found = [tuple(c) for c in itertools.combinations(feats, size) if pos(c) == full]
        if found:
            cands = tuple(sorted({tuple(sorted(c)) for c in found}))
            return cands[0], len(cands)
    return tuple(feats), 1


# ------------------------------------------------------------------------------------------------ LEM2
class _Blocks:
    """Attribute-value blocks [(a, v)] in reference dict order, as backend row sets."""

    def __init__(self, data: pd.DataFrame, attrs: Sequence[str], be):
        self.be, self.n = be, len(data)
        codes, uniques = _codes(data, attrs)
        self.pairs, masks = [], []
        for j, a in enumerate(attrs):
            for k, v in enumerate(uniques[j]):
                self.pairs.append((a, v))
                # reference: df[attr] == value; NaN == NaN is False -> empty block
                masks.append(np.zeros(self.n, dtype=bool) if pd.isna(v) else codes[:, j] == k)
        self.index = {p: i for i, p in enumerate(self.pairs)}
        self.sets = [be.from_bool(be.asarray(m)) for m in masks]
        self.stack = be.stack(self.sets)
        self.sizes = [be.popcount(s) for s in self.sets]
        self.keys = [str(p) for p in self.pairs]

    def complex_block(self, conds):
        acc = self.be.full(self.n)
        for p in conds:
            acc = self.be.and_(acc, self.sets[self.index[p]])
        return acc


def _choose_best_pair(blocks: _Blocks, G, used) -> tuple:
    overlap = blocks.be.to_host(blocks.be.popcount_and_many(blocks.stack, G))
    best, best_key = None, None
    used_idx = {blocks.index[p] for p in used}
    for i in range(len(blocks.pairs)):
        if i in used_idx or int(overlap[i]) == 0:
            continue
        key = (-int(overlap[i]), blocks.sizes[i], blocks.keys[i])
        if best_key is None or key < best_key:
            best, best_key = i, key
    if best is None:
        raise RuntimeError("No candidate pair can cover the remaining target objects.")
    return blocks.pairs[best]


def _minimize_complex(conds, B, blocks: _Blocks):
    be = blocks.be
    conds = list(conds)
    changed = True
    while changed and len(conds) > 1:
        changed = False
        for c in list(conds):
            trial = [x for x in conds if x != c]
            tb = blocks.complex_block(trial)
            if be.any(tb) and be.is_subset(tb, B):
                conds, changed = trial, True
                break
    return conds


def _build_one_complex(B, uncovered, blocks: _Blocks):
    be = blocks.be
    G, T = uncovered, []
    while True:
        cur = blocks.complex_block(T)
        if T and be.any(cur) and be.is_subset(cur, B):
            break
        best = _choose_best_pair(blocks, G, T)
        T.append(best)
        G = be.and_(G, blocks.sets[blocks.index[best]])
    T = _minimize_complex(T, B, blocks)
    return tuple(T), blocks.complex_block(T)


def _remove_redundant(complexes, B, be, n):
    complexes = list(complexes)
    changed = True
    while changed and len(complexes) > 1:
        changed = False
        for i in range(len(complexes)):
            others = be.empty(n)
            for j, (_, blk) in enumerate(complexes):
                if i != j:
                    others = be.or_(others, be.and_(blk, B))
            if be.is_subset(B, others):
                complexes.pop(i)
                changed = True
                break
    return complexes


def induce_lem2(df: pd.DataFrame, attrs: Sequence[str], target: str, be, source: str = "") -> List[Rule]:
    data = df.reset_index(drop=True)
    n = len(data)
    blocks = _Blocks(data, list(attrs), be)
    codes, _ = _codes(data, list(attrs))
    dcodes = be.asarray(codes)
    rules: List[Rule] = []
    labels = data[target]
    for d in pd.unique(labels):
        concept = np.zeros(n, dtype=bool) if pd.isna(d) else (labels == d).to_numpy()
        B = be.class_lower_mask(dcodes, be.from_bool(be.asarray(concept)))
        if not be.any(B):
            continue
        complexes, covered = [], be.empty(n)
        while not be.equal(covered, B):
            T, blk = _build_one_complex(B, be.andnot(B, covered), blocks)
            complexes.append((T, blk))
            covered = be.or_(covered, be.and_(blk, B))
        for T, _ in _remove_redundant(complexes, B, be, n):
            rules.append(Rule(conditions=T, decision=d, source=source))
    return rules


def induce_client(name: str, df: pd.DataFrame, cond_cols: Sequence[str], target: str, be):
    reduct, n_cand = select_minimum_reduct(df, cond_cols, target, be)
    if reduct:
        rules = induce_lem2(df, list(reduct), target, be, source=name)
    else:
        ds = pd.unique(df[target])
        rules = [Rule(conditions=(), decision=ds[0], source=name)] if len(df) and len(ds) == 1 else []
    return tuple(rules), reduct, n_cand


class EngineLem2Adapter:
    """AlgorithmAdapter with the same identity as harness Lem2Adapter, backed by a compute backend."""
    name, representation, semantics, canonical = "lem2", "EQUALITY_RULES", "UNORDERED_RULE_SET", True
    label = "LEM2 (frozen fedrs 56e293c)"

    def __init__(self, backend):
        self.be = backend

    def induce(self, clients, cond_cols, target, seed) -> Dict[str, object]:
        from harness.contracts import LocalRules
        out = {}
        for k, df in clients.items():
            rules, reduct, _ = induce_client(k, df, cond_cols, target, self.be)
            out[k] = LocalRules(k, rules, {"reduct": list(reduct)})
        return out
