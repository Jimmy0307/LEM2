"""Executor-side kernels of the Spark backend (pure NumPy, integer results only).

Written independently of `engines.primitives._numpy_common` (parity against cpu_dense is then a real check).
Every kernel works on ONE chunk / tile and returns partial integer counts or integer extrema; the Spark job
combines partials only with integer sum / min / max, which are associative and commutative, so the result does
not depend on partition count, partition assignment or row order.
"""
from __future__ import annotations

import numpy as np

INT32_MAX = int(np.iinfo(np.int32).max)


# ------------------------------------------------------------------------------------------ combiners
def add_arrays(a, b):
    """Element-wise integer sum of equal-length tuples of int64 arrays."""
    return tuple(x + y for x, y in zip(a, b))


def min_max(a, b):
    return np.minimum(a[0], b[0]), np.maximum(a[1], b[1])


# ------------------------------------------------------------------------------------------ rows -> DataFrame
def expand_rows(chunk):
    """(row_ids, extra int64[n], codes int64[n, k]) -> (rid, extra, c0, ..., c{k-1}) Python-int tuples."""
    ids, extra, codes = chunk
    for i in range(len(ids)):
        yield (int(ids[i]), int(extra[i]), *(int(x) for x in codes[i]))


# ------------------------------------------------------------------------------------------ threshold counts
def ordered_compare(v, t, op):
    """`v op t` in NumPy sort order (the order the reference's sort + searchsorted uses): NaN sorts after every
    number and NaN == NaN.  Identical to plain comparison on NaN-free input."""
    if op not in (">=", "<="):
        raise ValueError(op)
    if not np.issubdtype(np.asarray(v).dtype, np.floating):
        return (v >= t) if op == ">=" else (v <= t)
    vn, tn = np.isnan(v), np.isnan(t)
    with np.errstate(invalid="ignore"):
        if op == ">=":
            return np.where(tn, vn, vn | (v >= t))
        return np.where(tn, True, ~vn & (v <= t))


def threshold_chunk(chunk, thr, op):
    """(|cover & [v op thr]|, |cover & target & [v op thr]|) for every thr, on one chunk of rows."""
    values, cover, target = chunk
    v = values[cover]
    g = target[cover]
    m = ordered_compare(v[:, None], thr[None, :], op)
    total = m.sum(axis=0, dtype=np.int64)
    hits = (m & g[:, None]).sum(axis=0, dtype=np.int64)
    return total, hits


# ------------------------------------------------------------------------------------------ equality support
def support_chunk(chunk, rules, decision_codes):
    """|antecedent(r) & [y == decision(r)]| per rule r on one chunk (code < 0 never matches)."""
    codes, y = chunk
    out = np.zeros(len(rules), dtype=np.int64)
    for j, conds in enumerate(rules):
        hit = y == decision_codes[j]
        for col, code in conds:
            if code < 0:
                hit = np.zeros_like(hit)
                break
            hit = hit & (codes[:, col] == code)
        out[j] = int(np.count_nonzero(hit))
    return (out,)


def overlap_chunk(chunk):
    """Greedy-step overlap counts on one column chunk: (|block & s|, |block & s & t|) per block row."""
    stack, s, t = chunk
    a = (stack & s[None, :]).sum(axis=1, dtype=np.int64)
    if t is None:
        return (a,)
    return a, (stack & (s & t)[None, :]).sum(axis=1, dtype=np.int64)


# ------------------------------------------------------------------------------------------ dominance tiles
def _relations(Xo, a, c, block):
    ta = Xo[a:a + block]
    sc = Xo[c:c + block]
    # plus[i, j]: source j dominates target i (every criterion, larger is better); minus[i, j]: i dominates j.
    # One criterion at a time: workspace stays 2 x block x block booleans (no block x block x m temporary).
    plus = np.ones((ta.shape[0], sc.shape[0]), dtype=bool)
    minus = np.ones((ta.shape[0], sc.shape[0]), dtype=bool)
    for q in range(Xo.shape[1]):
        tq, sq = ta[:, q][:, None], sc[:, q][None, :]
        plus &= sq >= tq
        minus &= tq >= sq
    return plus, minus


def extrema_tile(Xo, rank, a, c, block):
    """(a, (min rank over dominators in source block c, max rank over dominated in c)) for target block a."""
    plus, minus = _relations(Xo, a, c, block)
    rc = rank[c:c + block].astype(np.int32)[None, :]
    mn = np.where(plus, rc, INT32_MAX).min(axis=1).astype(np.int32)
    mx = np.where(minus, rc, -1).max(axis=1).astype(np.int32)
    return a, (mn, mx)


def layer_tile(Xo, union, a, c, block):
    """(a, integer counts per target row against source block c):
    (|D+ & ~U|, |D+ & U|, |D- & ~U|, |D- & U|)."""
    plus, minus = _relations(Xo, a, c, block)
    u = union[c:c + block][None, :]
    return a, ((plus & ~u).sum(axis=1, dtype=np.int64), (plus & u).sum(axis=1, dtype=np.int64),
               (minus & ~u).sum(axis=1, dtype=np.int64), (minus & u).sum(axis=1, dtype=np.int64))
