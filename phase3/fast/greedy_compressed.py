"""Experimental acceleration of frozen GREEDY_POS, not an exact reduct.

POS via V3 compressed table, preserving the original scoring, first-index
 tie break, and reverse deletion sequence. No altered model definition.
"""
from __future__ import annotations
from time import perf_counter


def greedy_indices(pos, width):
    goal = pos(tuple(range(width)))
    chosen = ()
    remaining = list(range(width))
    while pos(chosen) < goal:
        if not remaining:
            raise AssertionError('Greedy did not reach full POS')
        # Prefix order does not affect partitions; preserves all original POS scores.
        best = max(remaining, key=lambda j: (pos(chosen + (j,)), -j))
        chosen = tuple(sorted(chosen + (best,)))
        remaining.remove(best)
    for ix in reversed(tuple(chosen)):
        smaller = tuple(j for j in chosen if j != ix)
        if pos(smaller) == goal:
            chosen = smaller
    if pos(chosen) != goal:
        raise RuntimeError('greedy POS invariant violated')
    return chosen, goal


def greedy_pos_compressed(df, features, target, max_cache_entries=4096, stats=None):
    from .reduct import CompressedTable, PosOracle, ReductStats
    from roughset.reduct_fast import FastReductResult
    if not len(df):
        raise ValueError('Empty training table')
    start = perf_counter()
    f = tuple(features)
    table = CompressedTable(df, f, target)
    rs = ReductStats()
    oracle = PosOracle(table, rs)
    chosen, goal = greedy_indices(oracle.pos, len(f))
    selected_pos = oracle.pos(chosen)
    if stats is not None:
        stats.update(greedy_pos_requests=stats.get('greedy_pos_requests', 0)+rs.pos_queries,
                     greedy_partition_hits=stats.get('greedy_partition_hits', 0)+rs.prefix_reuses,
                     greedy_partition_misses=stats.get('greedy_partition_misses', 0)+rs.column_merges,
                     greedy_cache_limit=None,
                     greedy_compressed_patterns=table.n_patterns,
                     greedy_engine='COMPRESSED_POS_PREFIX')
    return FastReductResult(selected=tuple(f[i] for i in chosen),
        positive_region=selected_pos, full_positive_region=goal,
        reduct_size=len(chosen), is_minimum_cardinality=False, candidate_count=-1,
        feature_count=len(f), n_rows=len(df), positive_region_queries=rs.pos_queries,
        cache_entries=len(oracle._stack), selection_seconds=perf_counter()-start,
        algorithm='GREEDY_POS_EXPERIMENTAL')
