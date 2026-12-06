"""Phase 3 V3 exact-algorithm oracle tests (gate 2 Exact Reduct Oracle, gate 11 Greedy high-dimensional,
gate 12 Cache consistency, bitset / dedup policy equivalence). Every V3 replacement is compared with the frozen
function it replaces on generated tables that cover the edge cases listed in Amendment A5."""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
import pytest

from fedrs.predict import POLICIES, build_context, match_matrix, resolve_scalable, variant_matrix
from roughset.core import Rule
from roughset.reduct import select_minimum_reduct
from roughset.reduct_fast import greedy_pos

from phase3.exec_config import Opts
from phase3.fast.greedy import IterativePartitionCache, cache_entries_for, greedy_pos_iter
from phase3.fast.predict import SupportBitsets, resolve_policies
from phase3.fast.reduct import (CompressedTable, PosOracle, ReductStats, reduct_input_key,
                                select_minimum_reduct_fast, verify_compression)


def _table(rng, n, k, card, n_dec=2, dup=0.0, noise=0.0, dtype="str", nan=0.0, perm=True):
    X = rng.integers(0, card, size=(n, k))
    w = rng.integers(-2, 3, size=k)
    y = ((X * w).sum(axis=1) % n_dec)
    flip = rng.random(n) < noise
    y = np.where(flip, rng.integers(0, n_dec, n), y)
    cols = [f"a{j:02d}" for j in range(k)]
    if perm:
        cols = list(rng.permutation(cols))
    df = pd.DataFrame(X, columns=cols)
    if dtype == "str":
        df = df.astype(str).radd("v")
    elif dtype == "float":
        df = df.astype(float)
        if nan:
            df = df.mask(rng.random(df.shape) < nan)
    df["y"] = np.asarray([f"c{v}" for v in y], dtype=object)
    if dup:
        extra = df.sample(frac=dup, replace=True, random_state=int(rng.integers(1 << 30)))
        df = pd.concat([df, extra], ignore_index=True)
    return df, cols


CASES = []
_r = np.random.default_rng(20261207)
for i in range(120):
    k = int(_r.integers(1, 8))
    CASES.append(dict(seed=i, n=int(_r.integers(3, 160)), k=k, card=int(_r.integers(1, 5)),
                      n_dec=int(_r.integers(1, 4)), dup=float(_r.choice([0, 0.3])), noise=float(_r.choice([0, 0.15])),
                      dtype=str(_r.choice(["str", "int", "float"])), nan=float(_r.choice([0, 0.1]))))


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"s{c['seed']}")
@pytest.mark.parametrize("core", [True, False])
def test_fast_reduct_equals_frozen_oracle(case, core):
    rng = np.random.default_rng(case["seed"])
    df, cols = _table(rng, case["n"], case["k"], case["card"], case["n_dec"], case["dup"], case["noise"],
                      case["dtype"], case["nan"])
    frozen = select_minimum_reduct(df, cols, "y")
    stats = ReductStats()
    fast = select_minimum_reduct_fast(df, cols, "y", core_pruning=core, stats=stats)
    assert fast == frozen                                 # every field incl. full candidate list and floats
    assert stats.subsets_evaluated + stats.pruned_subsets == stats.frozen_subsets
    assert stats.pruned_subsets >= 0


@pytest.mark.parametrize("name,builder", [
    ("inconsistent_all", lambda: (pd.DataFrame({"a": ["x"] * 6, "b": ["p", "q"] * 3, "y": list("010101")}), ["a", "b"])),
    ("single_decision_empty_reduct", lambda: (pd.DataFrame({"a": list("xyzxyz"), "b": list("pqpqpq"), "y": ["k"] * 6}), ["a", "b"])),
    ("one_row", lambda: (pd.DataFrame({"a": ["x"], "y": ["k"]}), ["a"])),
    ("empty_table", lambda: (pd.DataFrame({"a": pd.Series([], dtype=object), "y": pd.Series([], dtype=object)}), ["a"])),
    ("no_core_two_equivalent", lambda: (pd.DataFrame({"a": list("xxyy"), "b": list("ppqq"), "y": list("0011")}), ["a", "b"])),
    ("xor_needs_both", lambda: (pd.DataFrame({"a": list("0011"), "b": list("0101"), "y": list("0110")}), ["b", "a"])),
    ("high_cardinality", lambda: (pd.DataFrame({"id": [f"r{i}" for i in range(50)], "c": ["z"] * 50,
                                                 "y": [str(i % 3) for i in range(50)]}), ["c", "id"])),
    ("all_duplicates", lambda: (pd.DataFrame({"a": ["x"] * 9, "b": ["p"] * 9, "y": ["0"] * 9}), ["a", "b"])),
    ("no_condition_attributes", lambda: (pd.DataFrame({"y": list("001")}), [])),
])
def test_fast_reduct_edge_cases(name, builder):
    df, cols = builder()
    assert select_minimum_reduct_fast(df, cols, "y") == select_minimum_reduct(df, cols, "y")
    assert select_minimum_reduct_fast(df, cols, "y", core_pruning=False) == select_minimum_reduct(df, cols, "y")


def test_many_equivalent_minimum_reducts_keep_full_candidate_list():
    rng = np.random.default_rng(5)
    base = rng.integers(0, 3, 80)
    df = pd.DataFrame({f"c{j}": base.astype(str) for j in range(6)})        # six identical copies of one attribute
    df["y"] = (base % 2).astype(str)
    fast, frozen = select_minimum_reduct_fast(df, list(df.columns[:-1]), "y"), select_minimum_reduct(df, list(df.columns[:-1]), "y")
    assert fast == frozen and fast.candidate_count == 6


def test_worst_case_every_attribute_needed_k12():
    rng = np.random.default_rng(9)
    X = rng.integers(0, 2, size=(300, 12))
    df = pd.DataFrame(X.astype(str), columns=[f"b{j}" for j in range(12)])
    df["y"] = (X.sum(axis=1) % 2).astype(str)                                # parity of all bits: reduct = C
    st = ReductStats()
    fast = select_minimum_reduct_fast(df, list(df.columns[:-1]), "y", stats=st)
    assert fast.minimum_reduct_size == 12 and fast.candidate_count == 1
    assert st.core_size == 12 and st.subsets_evaluated == 1 and st.frozen_subsets == 2 ** 12
    small = df.iloc[:, list(range(8)) + [12]].copy()
    small["y"] = (X[:, :8].sum(axis=1) % 2).astype(str)
    assert select_minimum_reduct_fast(small, list(small.columns[:-1]), "y") == \
        select_minimum_reduct(small, list(small.columns[:-1]), "y")


@pytest.mark.parametrize("seed", range(25))
def test_compression_preserves_objects_decisions_contradictions_pos(seed):
    rng = np.random.default_rng(100 + seed)
    df, cols = _table(rng, int(rng.integers(5, 300)), int(rng.integers(1, 7)), int(rng.integers(1, 4)),
                      int(rng.integers(1, 4)), dup=0.4, noise=0.2)
    v = verify_compression(df, cols, "y")
    assert v["ok"], v


@pytest.mark.parametrize("seed", range(20))
def test_core_contains_in_every_candidate_and_pos_monotone(seed):
    rng = np.random.default_rng(300 + seed)
    df, cols = _table(rng, 120, 6, 3, 3, noise=0.1)
    t = CompressedTable(df, cols, "y")
    o = PosOracle(t, ReductStats())
    full = o.pos(tuple(range(6)))
    core = {cols[a] for a in range(6) if o.pos(tuple(b for b in range(6) if b != a)) < full}
    res = select_minimum_reduct(df, cols, "y")
    assert all(core <= set(c) for c in res.candidate_reducts)
    for a, b in itertools.combinations(range(6), 2):          # POS monotone along one chain per pair
        assert o.pos((a,)) <= o.pos((a, b)) <= full


def test_reduct_input_key_is_row_order_free_and_complete():
    rng = np.random.default_rng(1)
    df, cols = _table(rng, 200, 5, 3, 2, noise=0.1)
    shuffled = df.sample(frac=1.0, random_state=3).reset_index(drop=True)
    assert reduct_input_key(df, cols, "y") == reduct_input_key(shuffled, list(reversed(cols)), "y")
    changed = df.copy()
    changed.loc[0, "y"] = "zz"
    assert reduct_input_key(df, cols, "y") != reduct_input_key(changed, cols, "y")
    dropped = df.iloc[1:]
    assert reduct_input_key(df, cols, "y") != reduct_input_key(dropped, cols, "y")
    assert reduct_input_key(df, cols, "y") != reduct_input_key(df, cols[:-1], "y")


# ------------------------------------------------------------------ greedy --

@pytest.mark.parametrize("seed", range(30))
def test_greedy_iterative_equals_frozen_and_cache_size_is_irrelevant(seed):
    rng = np.random.default_rng(500 + seed)
    df, cols = _table(rng, int(rng.integers(5, 200)), int(rng.integers(1, 9)), int(rng.integers(1, 4)),
                      int(rng.integers(1, 4)), noise=0.1)
    ref = greedy_pos(df, cols, "y")
    for cap in (4096, 7, 1):
        got = greedy_pos_iter(df, cols, "y", max_cache_entries=cap)
        assert (got.selected, got.positive_region, got.full_positive_region, got.positive_region_queries) == \
            (ref.selected, ref.positive_region, ref.full_positive_region, ref.positive_region_queries)
        if cap == 4096:                                     # same cap as frozen: same cache contents
            assert got.cache_entries == ref.cache_entries


def test_iterative_partitions_equal_recursive_partitions():
    from roughset.reduct_fast import PartitionCache
    rng = np.random.default_rng(8)
    df, cols = _table(rng, 150, 7, 3, 2, perm=False)
    a, b = PartitionCache(df, cols, "y", 64), IterativePartitionCache(df, cols, "y", 64)
    for s in [(0, 1, 2), (0, 1), (3,), (0, 1, 2, 5, 6), (2, 4, 6)]:
        assert np.array_equal(a.partition(s), b.partition(s))
    assert list(a.cache) == list(b.cache)


@pytest.mark.parametrize("n_attrs", [900, 1200, 2000])
def test_greedy_high_dimensional_no_recursion_error(n_attrs):
    rng = np.random.default_rng(n_attrs)
    X = rng.integers(0, 2, size=(30, n_attrs))
    df = pd.DataFrame(X.astype(str), columns=[f"f{j}" for j in range(n_attrs)])
    df["y"] = X[:, 3].astype(str)
    got = greedy_pos_iter(df, list(df.columns[:-1]), "y")
    assert got.positive_region == got.full_positive_region
    if n_attrs <= 900:
        ref = greedy_pos(df, list(df.columns[:-1]), "y")
        assert got.selected == ref.selected
    else:
        with pytest.raises(RecursionError):
            greedy_pos(df, list(df.columns[:-1]), "y")


def test_cache_entries_for_bounds_memory():
    assert cache_entries_for(465_000, 1 << 30) == 288
    assert cache_entries_for(100, 1 << 30) == 4096
    assert cache_entries_for(10 ** 12, 1 << 30) == 1


# ------------------------------------------------------- policies / bitset --

def _rules_and_frames(seed):
    rng = np.random.default_rng(seed)
    train, cols = _table(rng, 160, 4, 3, 3, noise=0.15, perm=False)
    test, _ = _table(np.random.default_rng(seed + 1), 90, 4, 3, 3, noise=0.15, perm=False)
    rules = []
    for _ in range(int(rng.integers(1, 25))):
        attrs = rng.choice(cols, size=int(rng.integers(0, 3)), replace=False)
        conds = tuple((a, f"v{int(rng.integers(0, 3))}") for a in sorted(attrs))
        rules.append(Rule(conditions=conds, decision=f"c{int(rng.integers(0, 3))}", source="x"))
    uniq = list({r.key: r for r in rules}.values())
    ctx = build_context(uniq, train, "y", "c0")
    return uniq, ctx, test


@pytest.mark.parametrize("seed", range(30))
@pytest.mark.parametrize("dedup,bitset", [(True, True), (True, False), (False, True)])
def test_policy_resolution_equals_frozen_resolve_scalable(seed, dedup, bitset):
    rules, ctx, test = _rules_and_frames(seed)
    M = match_matrix(test, rules)
    opts = Opts(single_dedup=dedup, bitset_support=bitset)
    for variant in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
        mv = variant_matrix(M, ctx, variant)
        sb = SupportBitsets(ctx, memo_limit=5 if seed % 2 else 10 ** 6)
        got = resolve_policies(mv, ctx, POLICIES, sb, opts)
        for p in POLICIES:
            ref = resolve_scalable(mv, ctx, p)
            assert list(got[p]) == list(ref), (variant, p)


def test_bitset_union_sizes_equal_dense_product():
    rules, ctx, test = _rules_and_frames(77)
    M = match_matrix(test, rules)
    sb = SupportBitsets(ctx)
    for k in range(len(ctx.classes)):
        cols = np.flatnonzero(ctx.rule_class == k)
        if not cols.size:
            continue
        lhs = M[:, cols]
        dense = ((lhs.astype(np.int64) @ ctx.support[cols].astype(np.int64)) > 0).sum(axis=1)
        assert np.array_equal(sb.union_sizes(lhs, k), dense)
    assert sb.hits + sb.misses > 0
