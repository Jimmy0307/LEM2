"""Exact policy resolution with one pattern deduplication per matrix and bitset support unions (Phase 3 V3, A5).

``resolve_policies(M, ctx, policies, sb, opts)`` returns, for each policy, exactly
``fedrs.predict.resolve_scalable(M, ctx, policy)``:

* deduplication: the frozen function packs M, takes ``np.unique(axis=0)`` and resolves the unique patterns in blocks
  of 1000. The dedup does not depend on the policy, so it is done once and every policy resolves the same blocks
  with the frozen per-block functions (``resolve`` / the support resolver below).
* support policies (GLOBAL_STRENGTH, POPULATION_STANDARD, POPULATION_GLOBAL): verbatim copy of the frozen
  ``_resolve_support_chunked`` except the union size U = |∪ Supp_G(r)| over the matched class-k rules, which the
  frozen code computes as ``((lhs @ support) > 0).sum()`` in int32 row blocks and this code computes as the popcount
  of the OR of packed support rows (the 805ade09 bitset method). A training row counts in both iff some matched
  class-k rule supports it; rows supported by no class-k rule contribute 0 to both, so the packed rows are restricted
  to class-k-covered rows. U is the same integer; every later float operation is the frozen one on the same arrays.
* memo: U depends only on (class k, set of matched class-k rules) of one RuleContext, which is the complete key
  (``SupportBitsets`` is created per context and never shared). The memo is bounded (memo_limit entries).
"""
from __future__ import annotations

import numpy as np

from fedrs.predict import POLICIES, RuleContext, _decision_masks, _resolve_support_chunked, resolve

SUPPORT_POLICIES = ("GLOBAL_STRENGTH", "POPULATION_STANDARD", "POPULATION_GLOBAL")


def _popcount(a: np.ndarray) -> int:
    if hasattr(np, "bitwise_count"):
        return int(np.bitwise_count(a).sum())
    return int(np.unpackbits(a.view(np.uint8)).sum())


class SupportBitsets:
    """Packed class-k support rows of one RuleContext plus a bounded union-size memo."""

    def __init__(self, ctx: RuleContext, memo_limit: int = 2_000_000):
        self.ctx = ctx
        self.memo_limit = int(memo_limit)
        self._bits = {}
        self.memo = {}
        self.hits = 0
        self.misses = 0
        self.packed_bytes = 0

    def bits(self, k: int) -> np.ndarray:
        if k not in self._bits:
            ctx = self.ctx
            cols = np.flatnonzero(ctx.rule_class == k)
            rows = np.flatnonzero(ctx.support[cols].any(axis=0)) if cols.size else np.zeros(0, np.int64)
            n_words = max(1, -(-len(rows) // 64))
            bits = np.zeros((len(cols), n_words * 8), dtype=np.uint8)
            for start in range(0, len(cols), 256):
                stop = min(start + 256, len(cols))
                packed = np.packbits(ctx.support[cols[start:stop]][:, rows], axis=1)
                bits[start:stop, :packed.shape[1]] = packed
            self._bits[k] = bits.view(np.uint64)
            self.packed_bytes += bits.nbytes
        return self._bits[k]

    def union_sizes(self, lhs: np.ndarray, k: int) -> np.ndarray:
        bits = self.bits(k)
        out = np.empty(lhs.shape[0], dtype=np.int64)
        keys = np.packbits(lhs, axis=1)
        for i in range(lhs.shape[0]):
            key = (k, keys[i].tobytes())
            value = self.memo.get(key)
            if value is None:
                self.misses += 1
                sel = np.flatnonzero(lhs[i])
                acc = np.bitwise_or.reduce(bits[sel], axis=0) if sel.size else np.zeros(bits.shape[1], np.uint64)
                value = _popcount(acc)
                if len(self.memo) < self.memo_limit:
                    self.memo[key] = value
            else:
                self.hits += 1
            out[i] = value
        return out

    def counters(self) -> dict:
        return {"bitset_memo_hits": self.hits, "bitset_memo_misses": self.misses,
                "bitset_packed_bytes": self.packed_bytes}


def resolve_support_bitset(M: np.ndarray, ctx: RuleContext, policy: str, sb: SupportBitsets) -> np.ndarray:
    """Frozen ``_resolve_support_chunked`` with the union size from ``SupportBitsets`` (identical integers)."""
    n = M.shape[0]
    pred = np.full(n, ctx.default_class, dtype=object)
    hit = M.any(axis=1)
    present = _decision_masks(M, ctx)
    scores = np.zeros((n, len(ctx.classes)), dtype=float)
    for k, cls in enumerate(ctx.classes):
        cols = np.flatnonzero(ctx.rule_class == k)
        active = np.flatnonzero(present[:, k])
        if cols.size == 0 or active.size == 0:
            continue
        total = sb.union_sizes(M[np.ix_(active, cols)], k)
        U = total.astype(float)
        N = float(ctx.class_sizes.get(cls, 0))
        if policy == "GLOBAL_STRENGTH":
            scores[active, k] = U / N if N > 0 else 0.0
        elif policy == "POPULATION_STANDARD":
            scores[active, k] = U
        elif policy == "POPULATION_GLOBAL":
            T = M[np.ix_(active, cols)].astype(float) @ ctx.weights[cols]
            gs = U / N if N > 0 else np.zeros(len(active))
            ratio = np.divide(U, T, out=np.zeros(len(active)), where=T > 0)
            scores[active, k] = gs * ratio
        else:
            raise ValueError(policy)
    masked = np.where(present, scores, -np.inf)
    best = masked.max(axis=1)
    tol = 1e-8 + 1e-5 * np.abs(np.where(np.isfinite(best), best, 0.0))
    winners = present & (np.abs(scores - best[:, None]) <= tol[:, None])
    classes = np.asarray(ctx.classes, dtype=object)
    default_idx = ctx.classes.index(ctx.default_class) if ctx.default_class in ctx.classes else -1
    out = classes[winners.argmax(axis=1)]
    if default_idx >= 0:
        out = np.where(winners[:, default_idx], ctx.default_class, out)
    pred[hit] = out[hit]
    return pred


def _block_resolver(policy: str, ctx: RuleContext, sb, use_bitset: bool):
    if policy in SUPPORT_POLICIES:
        if use_bitset:
            return lambda block: resolve_support_bitset(block, ctx, policy, sb)
        return lambda block: _resolve_support_chunked(block, ctx, policy)
    return lambda block: resolve(block, ctx, policy)


def resolve_policies(M: np.ndarray, ctx: RuleContext, policies, sb: SupportBitsets, opts, stats=None) -> dict:
    """{policy: predictions} with predictions == fedrs.predict.resolve_scalable(M, ctx, policy) for every policy."""
    policies = [str(p).strip().upper() for p in policies]
    for p in policies:
        if p not in POLICIES:
            raise ValueError(f"Unknown policy {p}")
    if M.shape[0] == 0 or ctx.n_rules == 0:
        return {p: resolve(M, ctx, p) for p in policies}
    groups = [policies] if opts.single_dedup else [[p] for p in policies]
    out = {}
    for group in groups:
        packed = np.packbits(M, axis=1)
        unique, inverse = np.unique(packed, axis=0, return_inverse=True)
        inverse = inverse.reshape(-1)
        if stats is not None:
            stats["dedup_calls"] = stats.get("dedup_calls", 0) + 1
            stats["eval_rows"] = stats.get("eval_rows", 0) + int(M.shape[0])
            stats["unique_match_patterns"] = stats.get("unique_match_patterns", 0) + int(len(unique))
        preds = {p: np.empty(len(unique), dtype=object) for p in group}
        resolvers = {p: _block_resolver(p, ctx, sb, opts.bitset_support) for p in group}
        for start in range(0, len(unique), 1000):
            end = min(start + 1000, len(unique))
            block = np.unpackbits(unique[start:end], axis=1, count=M.shape[1]).astype(bool)
            for p in group:
                preds[p][start:end] = resolvers[p](block)
        for p in group:
            out[p] = preds[p][inverse]
    return {p: out[p] for p in policies}
