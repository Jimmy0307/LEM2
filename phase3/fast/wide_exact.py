"""Experimental exact minimum-cardinality POS reduct by lazy discernibility clauses.

A full-condition pattern is positive iff ymin == ymax. To keep such a
pattern positive, it must be separated from each full pattern containing
another decision. The difference-mask for each such pair is a necessary
hitting-set clause. POS monotonicity makes this also sufficient.
Only violated clauses are materialized, not an n*n matrix. All minimum
hitting sets of the current relaxation are considered; when all satisfy
POS, the lower bound is attained and all minimum reducts are known.
Worst case is exponential. No approximate result is returned on timeout.
"""
from __future__ import annotations
import numpy as np
import pandas as pd


def indices(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def minimize_clauses(clauses):
    kept = []
    for c in sorted(set(clauses), key=lambda v: (v.bit_count(), v)):
        if not c:
            raise ValueError('empty discernibility clause')
        if not any(c & p == p for p in kept):
            kept.append(c)
    return tuple(kept)


def minimum_hits(clauses, width):
    """Enumerate ALL minimum hitting sets, with disjoint branch partitions."""
    clauses = minimize_clauses(clauses)
    if any(c >> width for c in clauses):
        raise ValueError('clause outside universe')
    best = width + 1
    answers = set()

    def visit(chosen, forbidden, pending):
        nonlocal best, answers
        # Propagate unit clauses, removing already satisfied clauses.
        while True:
            need = [c & ~forbidden for c in pending if not c & chosen]
            if any(c == 0 for c in need):
                return
            forced = 0
            for c in need:
                if c.bit_count() == 1:
                    forced |= c
            if not forced:
                break
            chosen |= forced
            if chosen.bit_count() > best:
                return
            pending = need
        size = chosen.bit_count()
        if size > best:
            return
        if not need:
            if size < best:
                best, answers = size, set()
            answers.add(chosen)
            return
        # Pairwise disjoint clauses need distinct selected attributes.
        union = 0
        lower = 0
        for c in sorted(need, key=lambda v: (v.bit_count(), v)):
            if not c & union:
                union |= c
                lower += 1
        if size + lower > best:
            return
        pivot = min(need, key=lambda v: (v.bit_count(), v))
        bits = [1 << i for i in indices(pivot)]
        bits.sort(key=lambda b: (-sum(bool(c & b) for c in need), b))
        excluded = forbidden
        for b in bits:
            visit(chosen | b, excluded, need)
            excluded |= b

    visit(0, 0, clauses)
    if not answers:
        raise RuntimeError('no hitting set for nonempty clauses')
    return tuple(sorted(answers))


def group_ids(table, mask):
    """Dense partition codes; re-factorize before integer overflow."""
    n = len(table.count)
    code = np.zeros(n, dtype=np.int64)
    radix_product = 1
    for a in indices(mask):
        r = int(table.radix[a])
        if radix_product > (1 << 62) // r:
            code = pd.factorize(code, sort=False)[0].astype(np.int64)
            radix_product = int(code.max()) + 1 if n else 1
        code = code + table.codes[a] * radix_product
        radix_product *= r
    if not n:
        return code, 0
    ids = pd.factorize(code, sort=False)[0].astype(np.int64)
    return ids, int(ids.max()) + 1


def violated_clauses(table, mask, limit=64):
    """Return nonempty necessary clauses iff a selected subset loses POS.

    Each witness is one full-positive pattern and one incompatible pattern
    in the same current equivalence class. Sampling witnesses only affects
    speed: if POS is violated, at least one clause is always returned.
    """
    n = len(table.count)
    if not n:
        return ()
    ids, groups = group_ids(table, mask)
    lo = np.full(groups, np.iinfo(np.int64).max, dtype=np.int64)
    hi = np.full(groups, -1, dtype=np.int64)
    np.minimum.at(lo, ids, table.ymin)
    np.maximum.at(hi, ids, table.ymax)
    bad = np.flatnonzero((table.ymin == table.ymax) & (lo[ids] != hi[ids]))
    if not len(bad):
        return ()
    ix = np.arange(n, dtype=np.int64)
    lo_w = np.full(groups, n, dtype=np.int64)
    hi_w = np.full(groups, n, dtype=np.int64)
    np.minimum.at(lo_w, ids, np.where(table.ymin == lo[ids], ix, n))
    np.minimum.at(hi_w, ids, np.where(table.ymax == hi[ids], ix, n))
    # Deterministic spread over lost positive patterns, at most 8*limit witnesses.
    if len(bad) > 8 * limit:
        bad = bad[np.linspace(0, len(bad) - 1, 8 * limit, dtype=np.int64)]
    result = set()
    for i in bad:
        g = ids[i]
        j = hi_w[g] if table.ymin[i] == lo[g] else lo_w[g]
        if j == n:
            raise RuntimeError('missing conflict witness')
        c = sum(1 << a for a, col in enumerate(table.codes) if col[i] != col[j])
        if not c or c & mask:
            raise RuntimeError('invalid discernibility witness')
        result.add(c)
        if len(result) >= limit:
            break
    return tuple(sorted(result))


def solve_table(table, core=(), counters=None):
    """Exact search on the V3 compressed pattern table; all minima retained."""
    width = len(table.codes)
    counters = counters if counters is not None else {}
    clauses = tuple(1 << a for a in core)
    verified = set()
    while True:
        candidates = minimum_hits(clauses, width)
        counters['relaxations'] = counters.get('relaxations', 0) + 1
        added = set()
        for mask in candidates:
            if mask in verified:
                continue
            bad = violated_clauses(table, mask)
            counters['witness_queries'] = counters.get('witness_queries', 0) + 1
            if bad:
                added.update(bad)
                # Restart once enough violated clauses are available; no need
                # to inspect every infeasible candidate in this relaxation.
                if len(added) >= 64:
                    break
            else:
                verified.add(mask)
        if not added:
            if not all(m in verified for m in candidates):
                raise RuntimeError('unverified hitting set')
            counters['clauses'] = len(clauses)
            return candidates
        new = minimize_clauses((*clauses, *added))
        if new == clauses:
            raise RuntimeError('non-progressing relaxation')
        clauses = new


def select_minimum_reduct_wide(df, features, target, selection='LEXICOGRAPHIC_FIRST',
                               core_pruning=True, stats=None):
    """Drop-in result type, identical minimum-cardinality + lex tie policy."""
    from .reduct import CompressedTable, PosOracle, ReductStats, frozen_subset_count
    from roughset.reduct import ReductSelectionResult
    if str(selection).strip().upper() != 'LEXICOGRAPHIC_FIRST':
        raise ValueError('selection must be LEXICOGRAPHIC_FIRST.')
    stats = stats if stats is not None else ReductStats()
    feats = list(features)
    k = len(feats)
    t = CompressedTable(df, feats, target)
    oracle = PosOracle(t, stats)
    stats.n_rows, stats.n_patterns, stats.n_features = t.n, t.n_patterns, k
    full = oracle.pos(tuple(range(k)))
    # Core is a necessary condition, not a heuristic elimination.
    core = tuple(a for a in range(k) if oracle.pos(tuple(b for b in range(k) if b != a)) < full) if core_pruning else ()
    counts = {}
    masks = solve_table(t, core, counts)
    candidates = tuple(sorted(tuple(sorted(feats[a] for a in indices(m))) for m in masks))
    # Independent V3 POS oracle on every returned minimum, not just selected.
    for mask in masks:
        if oracle.pos(tuple(indices(mask))) != full:
            raise RuntimeError('wide solver returned a non-reduct')
    stats.core_size = len(core)
    stats.min_size = len(candidates[0])
    stats.candidates = len(candidates)
    stats.subsets_evaluated = counts.get('witness_queries', 0)
    stats.frozen_subsets = frozen_subset_count(k, stats.min_size)
    # Not the same accounting model as V3 enumeration; do not fake a prune count.
    stats.pruned_subsets = None
    stats.frozen_groupby_ops = 2 * (stats.frozen_subsets + 1) + 4
    stats.wide_solver = counts
    return ReductSelectionResult(full_feature_count=k,
        full_dependency=full / t.n if t.n else 0.0,
        minimum_reduct_size=len(candidates[0]), candidate_reducts=candidates,
        candidate_count=len(candidates), selected_reduct=candidates[0],
        selected_dependency=full / t.n if t.n else 0.0)
