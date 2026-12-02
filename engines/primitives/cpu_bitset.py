"""CPU packed-bitset backend: rows packed little-endian into uint64 words; AND/OR/ANDNOT + popcount.

Padding bits (beyond n) are always zero: every constructor masks the tail word, and AND/OR/ANDNOT of zero-padded
operands stay zero-padded.  The only complement-like operation is `andnot`, so no operation can set a padding bit.
"""
from __future__ import annotations

import numpy as np

from . import _numpy_common as K

if not hasattr(np, "bitwise_count"):  # numpy < 2.0
    raise ImportError("cpu_bitset needs numpy >= 2.0 (np.bitwise_count)")


def _words(n: int) -> int:
    return (n + 63) // 64


class CpuBitset:
    name, device, representation = "cpu_bitset", "cpu", "packed_uint64"
    xp = np

    def __init__(self, block: int = 256):
        self.block = int(block)

    # ------------------------------------------------------------------ row sets
    def from_bool(self, mask):
        m = np.asarray(mask, dtype=bool)
        n = m.shape[-1]
        pad = _words(n) * 64 - n
        if pad:
            m = np.concatenate([m, np.zeros(m.shape[:-1] + (pad,), dtype=bool)], axis=-1)
        packed = np.packbits(m, axis=-1, bitorder="little")
        return np.ascontiguousarray(packed).view(np.uint64)

    def to_bool(self, s, n=None):
        b = np.unpackbits(np.ascontiguousarray(s).view(np.uint8), axis=-1, bitorder="little").astype(bool)
        return b if n is None else b[..., :n]

    def full(self, n):
        return self.from_bool(np.ones(n, dtype=bool))

    def empty(self, n):
        return np.zeros(_words(n), dtype=np.uint64)

    def and_(self, a, b):
        return a & b

    def or_(self, a, b):
        return a | b

    def andnot(self, a, b):
        return a & ~b

    def popcount(self, a) -> int:
        return int(np.bitwise_count(a).sum(dtype=np.int64))

    def any(self, a) -> bool:
        return bool(a.any())

    def is_subset(self, a, b) -> bool:
        return not bool((a & ~b).any())

    def equal(self, a, b) -> bool:
        return bool(np.array_equal(a, b))

    # ------------------------------------------------------------------ batched
    def stack(self, sets):
        return np.stack(list(sets)) if len(sets) else np.zeros((0, 0), dtype=np.uint64)

    def popcount_and_many(self, stack, s, t=None):
        if stack.shape[0] == 0:
            z = np.zeros(0, dtype=np.int64)
            return z if t is None else (z, z)
        a = np.bitwise_count(stack & s).sum(axis=1, dtype=np.int64)
        if t is None:
            return a
        return a, np.bitwise_count(stack & (s & t)).sum(axis=1, dtype=np.int64)

    def or_reduce(self, stack, n):
        return np.bitwise_or.reduce(stack, axis=0) if stack.shape[0] else self.empty(n)

    def row(self, stack, i):
        return stack[i]

    # ------------------------------------------------------------------ boolean matching
    def equality_match(self, codes, rules):
        n = codes.shape[0]
        cache = {}
        out = np.empty((len(rules), _words(n)), dtype=np.uint64)
        full = self.full(n)
        for i, conds in enumerate(rules):
            acc = full.copy()
            for col, code in conds:
                key = (col, code)
                if key not in cache:
                    cache[key] = self.from_bool(codes[:, col] == code) if code >= 0 else self.empty(n)
                acc &= cache[key]
            out[i] = acc
        return out

    # ------------------------------------------------------------------ integer support
    def positive_region_size(self, codes, y) -> int:
        return K.positive_region_size(np, np.asarray(codes), np.asarray(y))

    def class_lower_mask(self, codes, concept):
        n = codes.shape[0]
        return self.from_bool(K.class_lower_mask(np, np.asarray(codes), self.to_bool(concept, n)))

    def threshold_counts(self, values, thresholds, op, cover, target):
        n = values.shape[0]
        return K.threshold_counts(np, values, thresholds, op, self.to_bool(cover, n), self.to_bool(target, n))

    def compare_mask(self, values, op, thr):
        return self.from_bool(K.compare(values, op, thr))

    # ------------------------------------------------------------------ dominance (dense tiles; packed result)
    def dominance_extrema(self, Xo, rank, block=None):
        return K.dominance_extrema(np, Xo, rank, int(block or self.block))

    def dominance_layer(self, Xo, union, sense, block=None):
        n = Xo.shape[0]
        lo, up = K.dominance_layer(np, Xo, self.to_bool(union, n), int(block or self.block), sense)
        return self.from_bool(lo), self.from_bool(up)

    def asarray(self, a):
        return np.asarray(a)

    def to_host(self, a):
        return np.asarray(a)

    def synchronize(self):
        return None
