"""Exact minimum-cardinality reduct on the compressed decision table (Phase 3 V3, Amendment A5).

Definition, enumeration domain and selection are those of the frozen ``roughset.reduct.select_minimum_reduct``:

* POS_A = number of objects whose IND(A) class is decision-pure (``groupby(A, dropna=False)[d].nunique() == 1``);
  POS_() = |U| if U has one decision value, else 0;
* candidates = every A ⊆ C of the smallest size s* with POS_A == POS_C (A = () is legal);
* selected = ``sorted({tuple(sorted(A))})[0]`` (lexicographic-first by attribute name; enumeration order is irrelevant).

Two exact accelerations (proofs: docs/research/phase3_v3/EXACT_REDUCT_CORRECTNESS.md):

1. Compression. Objects with identical condition vectors (on C) are merged into one pattern carrying
   (count, ymin, ymax) of their integer-coded decisions. For any A ⊆ C, an IND(A) class is a union of patterns, it is
   pure iff min(ymin) == max(ymax) over its patterns, and its size is the sum of the counts. Hence POS_A computed on
   the patterns equals POS_A on the objects (same integer). Contradictory patterns (ymin < ymax) are never pure and
   make every class containing them impure, exactly as the contradictory objects do.
2. Core pruning. core = {a ∈ C : POS_{C-{a}} < POS_C}. POS is monotone (A ⊆ B ⇒ POS_A ⊆ POS_B), so any A missing a
   core attribute a satisfies A ⊆ C-{a} and POS_A <= POS_{C-{a}} < POS_C. Every candidate therefore contains the core,
   and enumerating only supersets of the core, by increasing size, yields exactly the same s* and candidate set.

The partition of a subset does not depend on attribute order, so the core attributes are placed first and prefix
group codes are reused between consecutive subsets (bounded stack, depth <= |A|).
"""
from __future__ import annotations

import hashlib
import itertools
from dataclasses import dataclass
from math import comb
from typing import List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from roughset.reduct import ReductSelectionResult

_RADIX_LIMIT = 1 << 62


@dataclass
class ReductStats:
    """Deterministic work counters of one exact search (ablation / benchmark evidence)."""
    n_rows: int = 0
    n_patterns: int = 0
    n_features: int = 0
    core_size: int = 0
    min_size: int = 0
    candidates: int = 0
    pos_queries: int = 0                 # POS evaluations on the pattern table (incl. core detection)
    subsets_evaluated: int = 0           # subsets tested in the enumeration phase
    frozen_subsets: int = 0              # subsets the frozen search tests: sum_{s<=s*} C(k, s)
    pruned_subsets: int = 0              # frozen_subsets - subsets_evaluated
    column_merges: int = 0               # incremental partition (group-code) operations
    prefix_reuses: int = 0
    frozen_groupby_ops: int = 0          # pandas groupby calls the frozen search would make (upper bound 2 per POS)

    def as_dict(self) -> dict:
        d = dict(self.__dict__)
        d["compression_ratio"] = (self.n_rows / self.n_patterns) if self.n_patterns else None
        return d


class CompressedTable:
    """Distinct condition patterns of a decision table with (count, ymin, ymax) per pattern."""

    def __init__(self, df: pd.DataFrame, features: Sequence[str], target: str):
        self.features = list(features)
        if len(set(self.features)) != len(self.features):
            raise ValueError("duplicate condition attributes")
        if target in self.features:
            raise ValueError("decision attribute listed as condition attribute")
        self.n = int(len(df))
        y_codes, y_uniques = pd.factorize(df[target], sort=False, use_na_sentinel=False)
        self.n_decisions = int(len(y_uniques))
        col_codes, self.radix = [], []
        for f in self.features:
            c, u = pd.factorize(df[f], sort=False, use_na_sentinel=False)
            col_codes.append(c.astype(np.int64))
            self.radix.append(max(1, int(len(u))))
        if self.n == 0:
            self.codes = [np.zeros(0, np.int64) for _ in self.features]
            self.count = np.zeros(0, np.int64)
            self.ymin = self.ymax = np.zeros(0, np.int64)
            return
        full = _combine(col_codes, self.radix, range(len(self.features)), np.zeros(self.n, np.int64))
        pid, first = _dense(full)
        u = int(len(first))
        y = y_codes.astype(np.int64)
        self.count = np.bincount(pid, minlength=u).astype(np.int64)
        self.ymin = np.full(u, np.iinfo(np.int64).max, np.int64)
        self.ymax = np.full(u, -1, np.int64)
        np.minimum.at(self.ymin, pid, y)
        np.maximum.at(self.ymax, pid, y)
        self.codes = [c[first] for c in col_codes]      # pattern table, one representative per pattern

    @property
    def n_patterns(self) -> int:
        return int(len(self.count))


def _dense(code: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Dense group ids in first-appearance order, and the first row of every group."""
    ids = pd.factorize(code, sort=False)[0].astype(np.int64)
    if not len(ids):
        return ids, np.zeros(0, np.int64)
    # factorize numbers groups by first appearance, so a new group starts exactly where the running max grows
    first = np.flatnonzero(np.diff(np.maximum.accumulate(ids), prepend=-1) > 0).astype(np.int64)
    return ids, first


def _combine(codes, radix, attrs, start: np.ndarray, mult: int = 1) -> np.ndarray:
    """Mixed-radix group code of `start` (with multiplier `mult`) refined by `attrs`; re-densified on overflow."""
    code, m = start, mult
    for a in attrs:
        r = radix[a]
        if m > _RADIX_LIMIT // r:
            code = pd.factorize(code, sort=False)[0].astype(np.int64)
            m = int(code.max()) + 1 if len(code) else 1
        code = code + codes[a] * m
        m *= r
    return code


class PosOracle:
    """Exact POS_A on a CompressedTable, with a bounded prefix stack of group codes."""

    def __init__(self, table: CompressedTable, stats: ReductStats):
        self.t = table
        self.stats = stats
        self._stack: List[Tuple[int, np.ndarray, int]] = []   # (attr, code, multiplier) for the current prefix
        self.single_decision = bool(table.n and table.ymin.min() == table.ymax.max())

    def pos(self, attrs: Sequence[int]) -> int:
        self.stats.pos_queries += 1
        t = self.t
        if t.n == 0:
            return 0
        if not attrs:
            return t.n if self.single_decision else 0
        common = 0
        while common < len(self._stack) and common < len(attrs) and self._stack[common][0] == attrs[common]:
            common += 1
        if common:
            self.stats.prefix_reuses += 1
        del self._stack[common:]
        code, m = (self._stack[-1][1], self._stack[-1][2]) if self._stack else (np.zeros(t.n_patterns, np.int64), 1)
        for a in attrs[common:]:
            r = t.radix[a]
            if m > _RADIX_LIMIT // r:
                code = pd.factorize(code, sort=False)[0].astype(np.int64)
                m = int(code.max()) + 1
            code = code + t.codes[a] * m
            m *= r
            self.stats.column_merges += 1
            self._stack.append((a, code, m))
        g, n_groups = self._groups(code, m)
        gmin = np.full(n_groups, np.iinfo(np.int64).max, np.int64)
        gmax = np.full(n_groups, -1, np.int64)
        np.minimum.at(gmin, g, t.ymin)
        np.maximum.at(gmax, g, t.ymax)
        return int(t.count[(gmin == gmax)[g]].sum())

    def _groups(self, code: np.ndarray, m: int):
        if m <= max(4 * len(code), 1 << 16):
            return code, int(m)
        g = pd.factorize(code, sort=False)[0]
        return g, int(g.max()) + 1


def frozen_subset_count(k: int, s_star: int) -> int:
    return sum(comb(k, s) for s in range(0, s_star + 1))


def _select_minimum_reduct_v3(df: pd.DataFrame, features: Sequence[str], target: str,
                               selection: str = "LEXICOGRAPHIC_FIRST", core_pruning: bool = True,
                               stats: Optional[ReductStats] = None) -> ReductSelectionResult:
    """Drop-in for ``roughset.reduct.select_minimum_reduct`` (identical ReductSelectionResult)."""
    if str(selection).strip().upper() != "LEXICOGRAPHIC_FIRST":
        raise ValueError("selection must be LEXICOGRAPHIC_FIRST.")
    stats = stats if stats is not None else ReductStats()
    feats = list(features)
    k = len(feats)
    table = CompressedTable(df, feats, target)
    stats.n_rows, stats.n_patterns, stats.n_features = table.n, table.n_patterns, k
    oracle = PosOracle(table, stats)
    full = oracle.pos(tuple(range(k)))
    if core_pruning and k:
        core = tuple(a for a in range(k) if oracle.pos(tuple(b for b in range(k) if b != a)) < full)
    else:
        core = ()
    rest = [a for a in range(k) if a not in core]
    found: List[Tuple[str, ...]] = []
    for size in range(len(core), k + 1):
        for extra in itertools.combinations(rest, size - len(core)):
            stats.subsets_evaluated += 1
            if oracle.pos(core + extra) == full:
                found.append(tuple(feats[a] for a in core + extra))
        if found:
            break
    if not found:                                     # unreachable: A = C always qualifies
        found = [tuple(feats)]
    candidates = tuple(sorted({tuple(sorted(c)) for c in found}))
    selected = candidates[0]
    s_star = len(selected)
    stats.core_size, stats.min_size, stats.candidates = len(core), s_star, len(candidates)
    stats.frozen_subsets = frozen_subset_count(k, s_star)
    stats.pruned_subsets = stats.frozen_subsets - stats.subsets_evaluated
    stats.frozen_groupby_ops = 2 * (stats.frozen_subsets + 1) + 4
    index = {f: i for i, f in enumerate(feats)}
    sel_pos = oracle.pos(tuple(index[f] for f in selected))
    n = table.n
    return ReductSelectionResult(
        full_feature_count=k,
        full_dependency=full / n if n else 0.0,
        minimum_reduct_size=s_star,
        candidate_reducts=candidates,
        candidate_count=len(candidates),
        selected_reduct=selected,
        selected_dependency=sel_pos / n if n else 0.0,
    )


def reduct_input_key(df: pd.DataFrame, features: Sequence[str], target: str) -> str:
    """Complete, row-order-free key of the reduct input: SHA-256 over the sorted multiset of
    (condition values, decision) rows, value spellings and dtypes, in sorted-attribute-name order.
    Two frames with the same key have the same POS for every subset, hence the same reduct result."""
    cols = sorted(features)
    h = hashlib.sha256()
    h.update(repr(("v3-reduct-key-1", cols, target, len(df))).encode())
    mats = []
    for c in cols + [target]:
        vals = df[c]
        h.update(repr((c, str(vals.dtype))).encode())
        codes, uniques = pd.factorize(vals, sort=False, use_na_sentinel=False)
        spell = np.asarray([repr(u) for u in uniques], dtype=object)
        order = np.argsort(spell, kind="stable")
        rank = np.empty(len(order), np.int64)
        rank[order] = np.arange(len(order))
        h.update("\x1f".join(spell[order].tolist()).encode())
        mats.append(rank[codes] if len(codes) else np.zeros(0, np.int64))
    if len(df):
        rows = np.stack(mats, axis=1)
        uniq, counts = np.unique(rows, axis=0, return_counts=True)
        h.update(uniq.astype(np.int64).tobytes())
        h.update(counts.astype(np.int64).tobytes())
    return h.hexdigest()


def verify_compression(df: pd.DataFrame, features: Sequence[str], target: str) -> dict:
    """Evidence that compression loses nothing POS depends on (used by tests and the ablation benchmark).

    Checks, against the uncompressed table: object count, global decision distribution, per-pattern decision
    multiset (count / purity), the set of contradictory IND(C) classes, and POS_C (frozen groupby definition)."""
    t = CompressedTable(df, features, target)
    out = {"n_rows": t.n, "n_patterns": t.n_patterns, "object_count": int(t.count.sum()) == t.n}
    if not t.n:
        out.update(decision_distribution=True, contradictory_classes=True, pos_full=True)
        return out
    feats = list(features)
    g = df.groupby(feats, dropna=False, sort=True)[target]
    frozen_sizes = g.size().sort_values(kind="stable").to_numpy()
    frozen_impure = int((g.nunique(dropna=False) > 1).sum())
    frozen_impure_rows = int(g.size()[g.nunique(dropna=False) > 1].sum())
    out["pattern_sizes"] = bool(np.array_equal(np.sort(t.count), np.sort(frozen_sizes)))
    out["contradictory_classes"] = (int((t.ymin != t.ymax).sum()) == frozen_impure
                                    and int(t.count[t.ymin != t.ymax].sum()) == frozen_impure_rows)
    yc = pd.factorize(df[target], sort=False, use_na_sentinel=False)[0]
    pure_y = np.bincount(t.ymin[t.ymin == t.ymax], weights=t.count[t.ymin == t.ymax], minlength=t.n_decisions)
    frozen_pure_y = np.bincount(yc, minlength=t.n_decisions) - np.bincount(
        yc[df.groupby(feats, dropna=False)[target].transform(lambda s: s.nunique(dropna=False)).to_numpy() > 1],
        minlength=t.n_decisions)
    out["decision_distribution"] = bool(np.array_equal(pure_y.astype(np.int64), frozen_pure_y.astype(np.int64))
                                        and int(t.count.sum()) == int(np.bincount(yc).sum()))
    from roughset.reduct import _positive_region_size
    out["pos_full"] = PosOracle(t, ReductStats()).pos(tuple(range(len(feats)))) == _positive_region_size(df, feats, target)
    out["ok"] = all(v for k, v in out.items() if isinstance(v, bool))
    return out


def select_minimum_reduct_fast(df, features, target, selection="LEXICOGRAPHIC_FIRST", core_pruning=True, stats=None):
    """Candidate dispatcher: keep V3 for <=16; exact lazy clauses for wider tables."""
    if len(features) <= 16:
        return _select_minimum_reduct_v3(df, features, target, selection, core_pruning, stats)
    from .wide_exact import select_minimum_reduct_wide
    return select_minimum_reduct_wide(df, features, target, selection, core_pruning, stats)
