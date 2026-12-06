"""Greedy POS reduct (C1G / F2G) without recursion and with a memory-bounded partition cache (Phase 3 V3, A5).

Verbatim copy of frozen ``roughset.reduct_fast.PartitionCache`` / ``greedy_pos`` except ``partition``:
the frozen version recurses once per attribute of the requested prefix (RecursionError at >= ~1000 attributes,
e.g. OML51:openml_4134 with 1,776 features at FULL). Here the longest cached prefix is located and the remaining
attributes are applied in a loop. The sequence of ``np.unique`` calls, their inputs and the order in which prefixes
are inserted into the cache are exactly those of the recursion, so every partition, every POS value, every cache
state and the selected reduct are identical (tested against the frozen function up to 900 attributes).

The cache size only bounds memory (a miss recomputes the identical array); ``cache_entries_for`` derives it from a
byte budget instead of the frozen default 4096 x n x 8 B (~15 GB at n = 465k).
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from roughset.reduct_fast import FastReductResult


def cache_entries_for(n_rows: int, budget_bytes: int, default: int = 4096) -> int:
    """Largest cache size (<= frozen default) whose int64 partitions fit in budget_bytes; at least 1."""
    if n_rows <= 0:
        return default
    return int(max(1, min(default, budget_bytes // (8 * n_rows))))


class IterativePartitionCache:
    def __init__(self, df, features, target, max_cache_entries=2048):
        if not len(df):
            raise ValueError("Empty training table")
        self.features = tuple(features)
        if len(set(self.features)) != len(self.features):
            raise ValueError("Duplicate features")
        if target in self.features:
            raise ValueError("Target leakage")
        self.n = len(df)
        self.codes = [pd.factorize(df[k], sort=False, use_na_sentinel=False)[0].astype(np.int64) for k in self.features]
        self.y = pd.factorize(df[target], sort=False, use_na_sentinel=False)[0].astype(np.int64)
        self.cache = {(): np.zeros(self.n, dtype=np.int64)}
        self.cache_limit = max(int(max_cache_entries), 1)
        self.positive_cache = {}
        self.requests = 0
        self.partition_hits = 0
        self.partition_misses = 0          # np.unique refinements performed

    def partition(self, subset):
        k = tuple(subset)
        hit = self.cache.get(k)
        if hit is not None:
            self.partition_hits += 1
            return hit
        j = len(k) - 1
        while j > 0 and k[:j] not in self.cache:
            j -= 1
        prev = self.cache[k[:j]] if j > 0 else self.cache[()]
        for i in range(j, len(k)):
            arr = np.stack((prev, self.codes[k[i]]), axis=1)
            _, codes = np.unique(arr, axis=0, return_inverse=True)
            self.partition_misses += 1
            if len(self.cache) < self.cache_limit:
                self.cache[k[:i + 1]] = codes
            prev = codes
        return prev

    def pos(self, subset):
        subset = tuple(subset)
        self.requests += 1
        if subset in self.positive_cache:
            return self.positive_cache[subset]
        group = self.partition(subset)
        mx = int(group.max()) + 1
        smallest = np.full(mx, np.iinfo(np.int64).max, dtype=np.int64)
        largest = np.full(mx, -1, dtype=np.int64)
        np.minimum.at(smallest, group, self.y)
        np.maximum.at(largest, group, self.y)
        counts = np.bincount(group, minlength=mx)
        count = int(counts[smallest == largest].sum())
        if len(self.positive_cache) < self.cache_limit:
            self.positive_cache[subset] = count
        return count

    def full(self):
        return self.pos(tuple(range(len(self.features))))


def greedy_pos_iter(df, features, target, max_cache_entries=4096, stats=None):
    """Identical result to frozen ``roughset.reduct_fast.greedy_pos`` (same algorithm, iterative partitions)."""
    start = time.perf_counter()
    f = tuple(features)
    c = IterativePartitionCache(df, f, target, max_cache_entries=max_cache_entries)
    goal = c.full()
    chosen = ()
    remaining = list(range(len(f)))
    while c.pos(chosen) < goal:
        if not remaining:
            raise AssertionError("Greedy did not reach full POS")
        scored = [(c.pos(tuple(sorted(chosen + (j,)))), j) for j in remaining]
        best = max(scored, key=lambda item: (item[0], -item[1]))[1]
        chosen = tuple(sorted(chosen + (best,)))
        remaining.remove(best)
    for ix in reversed(tuple(chosen)):
        smaller = tuple(j for j in chosen if j != ix)
        if c.pos(smaller) == goal:
            chosen = smaller
    assert c.pos(chosen) == goal
    if stats is not None:
        stats.update(greedy_pos_requests=stats.get("greedy_pos_requests", 0) + c.requests,
                     greedy_partition_hits=stats.get("greedy_partition_hits", 0) + c.partition_hits,
                     greedy_partition_misses=stats.get("greedy_partition_misses", 0) + c.partition_misses,
                     greedy_cache_limit=c.cache_limit)
    return FastReductResult(selected=tuple(f[i] for i in chosen),
                            positive_region=c.pos(chosen), full_positive_region=goal,
                            reduct_size=len(chosen), is_minimum_cardinality=False,
                            candidate_count=-1, feature_count=len(f), n_rows=len(df),
                            positive_region_queries=c.requests, cache_entries=len(c.cache),
                            selection_seconds=time.perf_counter() - start, algorithm="GREEDY_POS_EXPERIMENTAL")
