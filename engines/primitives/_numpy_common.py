"""Shared integer kernels for the NumPy backends (grouping, threshold counts, blockwise dominance).

These are representation-independent: they take/return boolean masks.  The dense and the bitset backends wrap
them with their own set representation.  `xp` is numpy here; the GPU backends reuse the same code with cupy.
"""
from __future__ import annotations

import numpy as np


def group_ids(xp, codes):
    """Dense group id per row for the rows of an integer code matrix (exact; mixed radix or unique rows)."""
    n = int(codes.shape[0])
    if codes.shape[1] == 0:
        return xp.zeros(n, dtype=xp.int64)
    radix = (codes.max(axis=0) + 1).astype(xp.int64)
    if float(np.prod([float(r) for r in radix.tolist()])) < 2.0 ** 62:
        gid = xp.zeros(n, dtype=xp.int64)
        for j in range(codes.shape[1]):
            gid = gid * radix[j] + codes[:, j].astype(xp.int64)
        _, inv = xp.unique(gid, return_inverse=True)
    else:
        _, inv = xp.unique(codes, axis=0, return_inverse=True)
    return inv.reshape(-1).astype(xp.int64)


def class_lower_mask(xp, codes, concept):
    """Classical lower approximation: union of B-elementary sets fully inside `concept` (bool mask)."""
    inv = group_ids(xp, codes)
    ng = int(inv.max()) + 1 if inv.shape[0] else 0
    tot = xp.bincount(inv, minlength=ng)
    inside = xp.bincount(inv[concept], minlength=ng)
    return (tot == inside)[inv]


def positive_region_size(xp, codes, y) -> int:
    """|POS_B(d)|: rows whose B-elementary set has exactly one decision value (pandas groupby nunique semantics,
    every code including the NaN code is an ordinary value)."""
    n = int(y.shape[0])
    if n == 0:
        return 0
    if codes.shape[1] == 0:
        return n if int(xp.unique(y).shape[0]) == 1 else 0
    inv = group_ids(xp, codes)
    n_groups = int(inv.max()) + 1
    yi = y.astype(xp.int64)
    lo = xp.full(n_groups, np.iinfo(np.int64).max, dtype=xp.int64)
    hi = xp.full(n_groups, -1, dtype=xp.int64)
    _scatter_min(xp, lo, inv, yi)
    _scatter_max(xp, hi, inv, yi)
    size = xp.bincount(inv, minlength=n_groups)
    return int(size[lo == hi].sum())


def _scatter_min(xp, out, idx, val):
    if xp is np:
        np.minimum.at(out, idx, val)
    else:  # cupy: integer atomics, order-independent
        import cupyx
        cupyx.scatter_min(out, idx, val)


def _scatter_max(xp, out, idx, val):
    if xp is np:
        np.maximum.at(out, idx, val)
    else:
        import cupyx
        cupyx.scatter_max(out, idx, val)


def threshold_counts(xp, values, thresholds, op, cover, target):
    """For each threshold thr: (|cover & [v op thr]|, |cover & target & [v op thr]|), exact integers."""
    v = values[cover]
    g = target[cover]
    thr = xp.asarray(thresholds, dtype=values.dtype)
    order = xp.argsort(v, kind="stable")
    vs = v[order]
    gs = g[order].astype(xp.int64)
    cum = xp.concatenate([xp.zeros(1, dtype=xp.int64), xp.cumsum(gs)])
    m = int(vs.shape[0])
    if op == ">=":
        pos = xp.searchsorted(vs, thr, side="left")          # first index with vs >= thr
        total = m - pos
        hits = cum[m] - cum[pos]
    elif op == "<=":
        pos = xp.searchsorted(vs, thr, side="right")         # count of vs <= thr
        total = pos
        hits = cum[pos]
    else:
        raise ValueError(op)
    return total.astype(xp.int64), hits.astype(xp.int64)


def compare(values, op, thr):
    if op == ">=":
        return values >= thr
    if op == "<=":
        return values <= thr
    raise ValueError(op)


def dominance_extrema(xp, Xo, rank, block: int):
    """min rank over D+(x) (objects dominating x) and max rank over D-(x) (objects x dominates).

    Tiled target-block x source-block passes; workspace = 2 * block * block booleans (Fused-Exact pattern, re-implemented
    and re-verified here; reflexivity holds because every x dominates itself)."""
    n, m = Xo.shape
    big = np.iinfo(np.int32).max
    mn = xp.full(n, big, dtype=xp.int32)
    mx = xp.full(n, -1, dtype=xp.int32)
    r = rank.astype(xp.int32)
    for a in range(0, n, block):
        ta = Xo[a:a + block]
        for c in range(0, n, block):
            sc = Xo[c:c + block]
            plus = xp.ones((ta.shape[0], sc.shape[0]), dtype=bool)    # source j dominates target i
            minus = xp.ones((ta.shape[0], sc.shape[0]), dtype=bool)   # target i dominates source j
            for q in range(m):
                tq = ta[:, q][:, None]
                sq = sc[:, q][None, :]
                plus &= sq >= tq
                minus &= tq >= sq
            rc = r[c:c + block][None, :]
            mn[a:a + block] = xp.minimum(mn[a:a + block], xp.where(plus, rc, big).min(axis=1))
            mx[a:a + block] = xp.maximum(mx[a:a + block], xp.where(minus, rc, -1).max(axis=1))
    if bool((mn == big).any()) or bool((mx < 0).any()):
        raise AssertionError("reflexivity violated: every object must dominate itself")
    return mn, mx


def dominance_layer(xp, Xo, union, block: int, sense: str):
    """Strict layer pass (one threshold): lower/upper of one union by row blocks against all N objects.

    upward  : lower = D+(x) subset union ; upper = D-(x) meets union
    downward: lower = D-(x) subset union ; upper = D+(x) meets union.   Workspace = block * N booleans."""
    n, m = Xo.shape
    lower = xp.zeros(n, dtype=bool)
    upper = xp.zeros(n, dtype=bool)
    for a in range(0, n, block):
        ta = Xo[a:a + block]
        plus = xp.ones((ta.shape[0], n), dtype=bool)
        minus = xp.ones((ta.shape[0], n), dtype=bool)
        for q in range(m):
            tq = ta[:, q][:, None]
            sq = Xo[:, q][None, :]
            plus &= sq >= tq
            minus &= tq >= sq
        u = union[None, :]
        inside_plus = ~(plus & ~u).any(axis=1)
        inside_minus = ~(minus & ~u).any(axis=1)
        meets_plus = (plus & u).any(axis=1)
        meets_minus = (minus & u).any(axis=1)
        if sense == "upward":
            lower[a:a + block], upper[a:a + block] = inside_plus, meets_minus
        elif sense == "downward":
            lower[a:a + block], upper[a:a + block] = inside_minus, meets_plus
        else:
            raise ValueError(sense)
    return lower, upper
