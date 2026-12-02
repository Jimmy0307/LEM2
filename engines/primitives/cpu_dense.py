"""CPU dense backend: one numpy bool per row (primitive-level reference for every other backend)."""
from __future__ import annotations

import numpy as np

from . import _numpy_common as K


class CpuDense:
    name, device, representation = "cpu_dense", "cpu", "dense_bool"
    xp = np

    def __init__(self, block: int = 256):
        self.block = int(block)

    # ------------------------------------------------------------------ row sets
    def from_bool(self, mask):
        return np.ascontiguousarray(np.asarray(mask, dtype=bool))

    def to_bool(self, s, n=None):
        return np.asarray(s, dtype=bool)

    def full(self, n):
        return np.ones(n, dtype=bool)

    def empty(self, n):
        return np.zeros(n, dtype=bool)

    def and_(self, a, b):
        return a & b

    def or_(self, a, b):
        return a | b

    def andnot(self, a, b):
        return a & ~b

    def popcount(self, a) -> int:
        return int(np.count_nonzero(a))

    def any(self, a) -> bool:
        return bool(a.any())

    def is_subset(self, a, b) -> bool:
        return not bool((a & ~b).any())

    def equal(self, a, b) -> bool:
        return bool(np.array_equal(a, b))

    # ------------------------------------------------------------------ batched
    def stack(self, sets):
        return np.stack(list(sets)) if len(sets) else np.zeros((0, 0), dtype=bool)

    def popcount_and_many(self, stack, s, t=None):
        if stack.shape[0] == 0:
            z = np.zeros(0, dtype=np.int64)
            return z if t is None else (z, z)
        a = np.count_nonzero(stack & s, axis=1).astype(np.int64)
        if t is None:
            return a
        return a, np.count_nonzero(stack & (s & t), axis=1).astype(np.int64)

    def or_reduce(self, stack, n):
        return stack.any(axis=0) if stack.shape[0] else np.zeros(n, dtype=bool)

    def row(self, stack, i):
        return stack[i]

    # ------------------------------------------------------------------ boolean matching
    def equality_match(self, codes, rules):
        n = codes.shape[0]
        out = np.ones((len(rules), n), dtype=bool)
        for i, conds in enumerate(rules):
            for col, code in conds:
                out[i] &= (codes[:, col] == code) if code >= 0 else False
        return out

    # ------------------------------------------------------------------ integer support
    def positive_region_size(self, codes, y) -> int:
        return K.positive_region_size(np, np.asarray(codes), np.asarray(y))

    def class_lower_mask(self, codes, concept):
        return K.class_lower_mask(np, np.asarray(codes), self.to_bool(concept))

    def threshold_counts(self, values, thresholds, op, cover, target):
        return K.threshold_counts(np, values, thresholds, op, cover, target)

    def compare_mask(self, values, op, thr):
        return K.compare(values, op, thr)

    # ------------------------------------------------------------------ dominance
    def dominance_extrema(self, Xo, rank, block=None):
        return K.dominance_extrema(np, Xo, rank, int(block or self.block))

    def dominance_layer(self, Xo, union, sense, block=None):
        return K.dominance_layer(np, Xo, union, int(block or self.block), sense)

    # ------------------------------------------------------------------ host transfer (no-op on CPU)
    def asarray(self, a):
        return np.asarray(a)

    def to_host(self, a):
        return np.asarray(a)

    def synchronize(self):
        return None
