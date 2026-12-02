"""GPU backends (CuPy): gpu_dense (one bool per row) and gpu_bitset (packed uint64 + __popcll).

Exactness rules: device code only produces integers / booleans (counts, masks, min/max ranks); every decision is
taken on the host by the engine code shared with the CPU backends.  No float reductions, no atomics on floats, no
TF32/FP16.  Workspace governance: the CuPy memory pool is capped (default 2 GiB); exceeding it raises
OutOfMemoryError, which callers must treat as a stop-and-record event (no retry).

Instrumentation (optional): host<->device transfer time and bytes are accumulated with explicit synchronisation
before and after each copy, so kernel time and transfer time are separable.
"""
from __future__ import annotations

import time

import numpy as np

try:
    import cupy as cp
except ImportError as exc:  # pragma: no cover - only in the GPU venv
    raise ImportError("gpu backends need cupy (GPU venv)") from exc

from . import _numpy_common as K

DEFAULT_WORKSPACE_BYTES = 2 * 1024 ** 3

_popcnt = cp.ElementwiseKernel("uint64 x", "int64 y", "y = __popcll(x)", "lem2_popcount64")
_bor = cp.ReductionKernel("uint64 x", "uint64 y", "x", "a | b", "y = a", "0", "lem2_bitwise_or_reduce")
_SHIFTS = None


def _shifts():
    global _SHIFTS
    if _SHIFTS is None:
        _SHIFTS = cp.arange(64, dtype=cp.uint64)
    return _SHIFTS


class _GpuBase:
    device = "gpu"
    xp = cp

    def __init__(self, block: int = 256, workspace_bytes: int = DEFAULT_WORKSPACE_BYTES, instrument: bool = False):
        self.block = int(block)
        self.pool = cp.get_default_memory_pool()
        self.pool.set_limit(size=int(workspace_bytes))
        self.workspace_bytes = int(workspace_bytes)
        self.instrument = instrument
        self.reset_counters()

    # ------------------------------------------------------------------ instrumentation
    def reset_counters(self):
        self.h2d_s = self.d2h_s = 0.0
        self.h2d_bytes = self.d2h_bytes = 0
        self.peak_pool_bytes = 0

    def _peak(self):
        self.peak_pool_bytes = max(self.peak_pool_bytes, int(self.pool.total_bytes()))

    def synchronize(self):
        cp.cuda.Device().synchronize()

    def asarray(self, a):
        if isinstance(a, cp.ndarray):
            return a
        if not self.instrument:
            out = cp.asarray(a)
            self._peak()
            return out
        self.synchronize()
        t = time.perf_counter()
        out = cp.asarray(a)
        self.synchronize()
        self.h2d_s += time.perf_counter() - t
        self.h2d_bytes += int(np.asarray(a).nbytes)
        self._peak()
        return out

    def to_host(self, a):
        if not isinstance(a, cp.ndarray):
            return np.asarray(a)
        if not self.instrument:
            return cp.asnumpy(a)
        self.synchronize()
        t = time.perf_counter()
        out = cp.asnumpy(a)
        self.d2h_s += time.perf_counter() - t
        self.d2h_bytes += int(out.nbytes)
        return out

    # ------------------------------------------------------------------ shared integer kernels
    def positive_region_size(self, codes, y) -> int:
        return K.positive_region_size(cp, self.asarray(codes), self.asarray(y))

    def compare_mask(self, values, op, thr):
        return self._from_dev_bool(K.compare(self.asarray(values), op, thr))

    def dominance_extrema(self, Xo, rank, block=None):
        out = K.dominance_extrema(cp, self.asarray(Xo), self.asarray(rank), int(block or self.block))
        self._peak()
        return out


class GpuDense(_GpuBase):
    name, representation = "gpu_dense", "dense_bool"

    def _from_dev_bool(self, m):
        return m

    def from_bool(self, mask):
        return cp.ascontiguousarray(self.asarray(mask).astype(cp.bool_, copy=False))

    def to_bool(self, s, n=None):
        return s

    def full(self, n):
        return cp.ones(n, dtype=cp.bool_)

    def empty(self, n):
        return cp.zeros(n, dtype=cp.bool_)

    def and_(self, a, b):
        return a & b

    def or_(self, a, b):
        return a | b

    def andnot(self, a, b):
        return a & ~b

    def popcount(self, a) -> int:
        return int(cp.count_nonzero(a))

    def any(self, a) -> bool:
        return bool(a.any())

    def is_subset(self, a, b) -> bool:
        return not bool((a & ~b).any())

    def equal(self, a, b) -> bool:
        return bool(cp.array_equal(a, b))

    def stack(self, sets):
        return cp.stack(list(sets)) if len(sets) else cp.zeros((0, 0), dtype=cp.bool_)

    def popcount_and_many(self, stack, s, t=None):
        if stack.shape[0] == 0:
            z = cp.zeros(0, dtype=cp.int64)
            return z if t is None else (z, z)
        a = cp.count_nonzero(stack & s, axis=1).astype(cp.int64)
        if t is None:
            return a
        return a, cp.count_nonzero(stack & (s & t), axis=1).astype(cp.int64)

    def or_reduce(self, stack, n):
        return stack.any(axis=0) if stack.shape[0] else cp.zeros(n, dtype=cp.bool_)

    def row(self, stack, i):
        return stack[i]

    def equality_match(self, codes, rules):
        codes = self.asarray(codes)
        n = codes.shape[0]
        out = cp.ones((len(rules), n), dtype=cp.bool_)
        for i, conds in enumerate(rules):
            for col, code in conds:
                if code >= 0:
                    out[i] &= codes[:, col] == code
                else:
                    out[i] = False
        self._peak()
        return out

    def class_lower_mask(self, codes, concept):
        return K.class_lower_mask(cp, self.asarray(codes), concept)

    def threshold_counts(self, values, thresholds, op, cover, target):
        return K.threshold_counts(cp, self.asarray(values), thresholds, op, cover, target)

    def dominance_layer(self, Xo, union, sense, block=None):
        return K.dominance_layer(cp, self.asarray(Xo), union, int(block or self.block), sense)


class GpuBitset(_GpuBase):
    name, representation = "gpu_bitset", "packed_uint64"

    # packing: little-endian bit i of word w = row 64*w + i (same layout as cpu_bitset)
    def _from_dev_bool(self, m):
        n = m.shape[-1]
        w = (n + 63) // 64
        pad = w * 64 - n
        if pad:
            m = cp.concatenate([m, cp.zeros(m.shape[:-1] + (pad,), dtype=cp.bool_)], axis=-1)
        bits = m.reshape(m.shape[:-1] + (w, 64)).astype(cp.uint64)
        return cp.ascontiguousarray((bits << _shifts()).sum(axis=-1, dtype=cp.uint64))

    def from_bool(self, mask):
        return self._from_dev_bool(self.asarray(mask).astype(cp.bool_, copy=False))

    def to_bool(self, s, n=None):
        b = ((s[..., None] >> _shifts()) & cp.uint64(1)).astype(cp.bool_)
        b = b.reshape(s.shape[:-1] + (s.shape[-1] * 64,))
        return b if n is None else b[..., :n]

    def full(self, n):
        return self._from_dev_bool(cp.ones(n, dtype=cp.bool_))

    def empty(self, n):
        return cp.zeros((n + 63) // 64, dtype=cp.uint64)

    def and_(self, a, b):
        return a & b

    def or_(self, a, b):
        return a | b

    def andnot(self, a, b):
        return a & ~b

    def popcount(self, a) -> int:
        return int(_popcnt(a).sum())

    def any(self, a) -> bool:
        return bool(a.any())

    def is_subset(self, a, b) -> bool:
        return not bool((a & ~b).any())

    def equal(self, a, b) -> bool:
        return bool(cp.array_equal(a, b))

    def stack(self, sets):
        return cp.stack(list(sets)) if len(sets) else cp.zeros((0, 0), dtype=cp.uint64)

    def popcount_and_many(self, stack, s, t=None):
        if stack.shape[0] == 0:
            z = cp.zeros(0, dtype=cp.int64)
            return z if t is None else (z, z)
        a = _popcnt(stack & s).sum(axis=1)
        if t is None:
            return a
        return a, _popcnt(stack & (s & t)).sum(axis=1)

    def or_reduce(self, stack, n):
        return _bor(stack, axis=0) if stack.shape[0] else self.empty(n)

    def row(self, stack, i):
        return stack[i]

    def equality_match(self, codes, rules):
        codes = self.asarray(codes)
        n = codes.shape[0]
        cache = {}
        full = self.full(n)
        out = cp.empty((len(rules), (n + 63) // 64), dtype=cp.uint64)
        for i, conds in enumerate(rules):
            acc = full.copy()
            for col, code in conds:
                key = (col, code)
                if key not in cache:
                    cache[key] = self._from_dev_bool(codes[:, col] == code) if code >= 0 else self.empty(n)
                acc &= cache[key]
            out[i] = acc
        self._peak()
        return out

    def class_lower_mask(self, codes, concept):
        codes = self.asarray(codes)
        n = codes.shape[0]
        return self._from_dev_bool(K.class_lower_mask(cp, codes, self.to_bool(concept, n)))

    def threshold_counts(self, values, thresholds, op, cover, target):
        values = self.asarray(values)
        n = values.shape[0]
        return K.threshold_counts(cp, values, thresholds, op, self.to_bool(cover, n), self.to_bool(target, n))

    def dominance_layer(self, Xo, union, sense, block=None):
        Xo = self.asarray(Xo)
        n = Xo.shape[0]
        lo, up = K.dominance_layer(cp, Xo, self.to_bool(union, n), int(block or self.block), sense)
        return self._from_dev_bool(lo), self._from_dev_bool(up)


def get(name: str, **options):
    if name == "gpu_dense":
        return GpuDense(**options)
    if name == "gpu_bitset":
        return GpuBitset(**options)
    raise ValueError(name)
