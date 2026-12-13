"""Independent exhaustive oracle; also actual V3 adapter tests in repository."""
import itertools
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest

try:
    from phase3.fast.wide_exact import minimum_hits, solve_table, select_minimum_reduct_wide
except ModuleNotFoundError as exc:
    if exc.name not in ('phase3', 'phase3.fast.wide_exact'):
        raise
    spec = importlib.util.spec_from_file_location('wide_exact', Path(__file__).with_name('wide_exact.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    minimum_hits, solve_table = mod.minimum_hits, mod.solve_table


def brute_hits(clauses, width):
    matches = [m for m in range(1 << width) if all(m & c for c in clauses)]
    best = min(m.bit_count() for m in matches)
    return tuple(m for m in matches if m.bit_count() == best)


@pytest.mark.parametrize('seed', range(80))
def test_hitting_set_all_minima(seed):
    r = np.random.default_rng(seed)
    w = seed % 9 + 1
    clauses = list(map(int, r.integers(1, 1 << w, size=seed % 25)))
    assert minimum_hits(clauses, w) == brute_hits(clauses, w)


def table_from_raw(x, y):
    n, w = x.shape
    pat, inverse = np.unique(x, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    lo = np.full(len(pat), 1000000, dtype=np.int64)
    hi = np.full(len(pat), -1, dtype=np.int64)
    np.minimum.at(lo, inverse, y)
    np.maximum.at(hi, inverse, y)
    return SimpleNamespace(codes=[pat[:, a] for a in range(w)],
        count=np.bincount(inverse, minlength=len(pat)), ymin=lo, ymax=hi,
        radix=[max(1, int(x[:, a].max()) + 1) if n else 1 for a in range(w)])


def raw_pos(x, y, m):
    groups = {}
    cols = [a for a in range(x.shape[1]) if (m >> a) & 1]
    for row, label in zip(x, y):
        groups.setdefault(tuple(row[cols]), []).append(label)
    return sum(len(g) for g in groups.values() if len(set(g)) == 1)


@pytest.mark.parametrize('seed', range(120))
def test_pos_reduct_against_uncompressed_exhaustive(seed):
    r = np.random.default_rng(seed)
    w = seed % 8 + 1
    n = seed % 25
    x = r.integers(0, 2 + seed % 3, (n, w), dtype=np.int64)
    y = r.integers(0, 1 + seed % 4, n, dtype=np.int64)
    if seed % 3 == 0:
        y = x[:, 0].copy()
    t = table_from_raw(x, y)
    full = raw_pos(x, y, (1 << w)-1)
    candidates = [m for m in range(1 << w) if raw_pos(x, y, m) == full]
    best = min(m.bit_count() for m in candidates)
    want = tuple(m for m in candidates if m.bit_count() == best)
    assert solve_table(t) == want
    core = [a for a in range(w) if raw_pos(x, y, ((1 << w)-1) ^ (1 << a)) < full]
    assert solve_table(t, core) == want


def test_wide_ties_and_overflow():
    # 54 ternary columns, first and last are interchangeable exact minima.
    # Many irrelevant columns, integer code overflow path exercised.
    r = np.random.default_rng(20261213)
    x = r.integers(0, 3, (300, 54), dtype=np.int64)
    y = x[:, 0].copy()
    x[:, -1] = y
    t = table_from_raw(x, y)
    got = solve_table(t)
    assert got == (1, 1 << 53)


def test_multi_feature_minimum_wide():
    x = np.array(list(itertools.product([0,1], repeat=6)), dtype=np.int64)
    y = (x[:,0] ^ x[:,1]).astype(np.int64)
    x = np.column_stack([x, np.tile(x[:,2:3], (1,46)), x[:,0], x[:,1]])
    assert x.shape[1] == 54
    assert solve_table(table_from_raw(x,y)) == (3, 2 | (1<<52), 1 | (1<<53), (1<<52)|(1<<53))

try:
    from phase3.fast.greedy_compressed import greedy_indices
except ModuleNotFoundError as exc:
    if exc.name not in ('phase3', 'phase3.fast.greedy_compressed'):
        raise
    spec = importlib.util.spec_from_file_location('greedy_compressed', Path(__file__).with_name('greedy_compressed.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    greedy_indices = mod.greedy_indices


@pytest.mark.parametrize('seed', range(40))
def test_greedy_tie_and_reverse_removal(seed):
    rng = np.random.default_rng(seed)
    w = 1 + seed % 8
    x = rng.integers(0, 3, (30,w), dtype=np.int64)
    y = rng.integers(0, 3, 30, dtype=np.int64)
    def pos(seq):
        return raw_pos(x, y, sum(1 << i for i in seq))
    goal = pos(tuple(range(w)))
    chosen = ()
    remaining = list(range(w))
    while pos(chosen) < goal:
        scored = [(pos(tuple(sorted(chosen+(j,)))),j) for j in remaining]
        best = max(scored,key=lambda p:(p[0],-p[1]))[1]
        chosen = tuple(sorted(chosen+(best,)))
        remaining.remove(best)
    for j in reversed(tuple(chosen)):
        smaller = tuple(a for a in chosen if a != j)
        if pos(smaller) == goal:
            chosen = smaller
    assert greedy_indices(pos,w) == (chosen,goal)
