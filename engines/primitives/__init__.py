"""Compute-primitive backends (exact, integer-valued).

Contract (every backend, identical results bit for bit):

  row sets            from_bool / to_bool / full / empty / and_ / or_ / andnot / popcount / any / is_subset / equal
  batched sets        stack(list) -> SetStack; popcount_and_many(stack, s[, t]) -> int64 counts per member;
                      or_reduce(stack)
  boolean matching    equality_match(codes[N, M] int32, rules[[ (col, code), ... ], ...]) -> SetStack (one row set
                      per rule; empty antecedent = all rows; code < 0 never matches)
  integer support     positive_region_size(codes[N, k], y[N]) -> int   (rough-set POS size, NaN codes are values)
                      threshold_counts(values[N], thresholds[T], op, cover, target) -> (|cover & [v op thr]|,
                      |cover & target & [v op thr]|) as int64[T]
                      compare_mask(values[N], op, thr) -> row set
  dominance           dominance_extrema(Xo[N, M], rank[N], block) -> (min_dominator_rank[N], max_dominated_rank[N])
                      dominance_layer(Xo, union_mask, block, sense) -> (lower, upper)   (strict per-threshold pass)

`Xo` is the criteria matrix already oriented so that "larger is better" (cost columns negated; negation is exact
for IEEE floats).  All counts are Python ints / int64; no floating point is used in any decision path.
"""
from __future__ import annotations

BACKENDS = ("cpu_dense", "cpu_bitset", "gpu_dense", "gpu_bitset")


def get_backend(name: str, **options):
    if name == "cpu_dense":
        from .cpu_dense import CpuDense
        return CpuDense(**options)
    if name == "cpu_bitset":
        from .cpu_bitset import CpuBitset
        return CpuBitset(**options)
    if name in ("gpu_dense", "gpu_bitset"):
        try:
            from . import gpu  # noqa: F401  (only present on the GPU branch / GPU venv)
        except ImportError as exc:
            raise RuntimeError(f"{name}: GPU backend not available in this environment ({exc})") from exc
        return gpu.get(name, **options)
    raise ValueError(f"unknown backend {name!r}; expected one of {BACKENDS}")
