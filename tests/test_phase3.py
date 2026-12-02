"""Phase 3 tests: V1 parity of C1/F2, exact parity of F3/F4, orderings, decomposition, guards."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from phase3 import config as C
from phase3.controls import ResourceBlocked, fit_control, induce_arm, make_layout
from phase3.evidence import candidate_recall, decomposition, transitions
from phase3.orderings import add_noise, budget_features, budgets_for, mutual_information, n_noise, order_features
from phase3.runner import exact_parity, guard_local

CACHE = Path("/home/user/lem2_runs/protocol_compare_20261128/checkpoints")
needs_cache = pytest.mark.skipif(not CACHE.exists(), reason="frozen source cache not available")


def _handle(ds):
    from harness.components import DatasetRegistry
    return DatasetRegistry().load(ds)


def _types(h, train):
    from harness.components import feature_types
    return feature_types(h, train)


@needs_cache
@pytest.mark.parametrize("ds", ["PMLB:ecoli", "UCI20:iris", "OML51:openml_1480"])
@pytest.mark.parametrize("protocol", ["80_20", "60_20_20", "64_16_20"])
@pytest.mark.parametrize("seed", [1, 2])
def test_c1_f2_reproduce_frozen_harness(ds, protocol, seed):
    from harness.pipeline import run_one
    h = _handle(ds)
    lay = make_layout(h.frame[list(h.features) + [h.target]], h.target, seed, protocol)
    cont, cat = _types(h, lay.train)
    for control, scen in (("C1", "CENTRALIZED"), ("F2", "FED_IID")):
        ref = run_one(h, seed, scen, protocol, "lem2")["rows"]
        mine = fit_control(control, lay, list(h.features), cont, cat, h.target).rows
        keys = ("split", "eval_rows", "rule_variant", "selection_policy", "no_match_count", "coverage_pct",
                "candidate_coverage_pct", "conflict_rate_pct", "accuracy_pct", "balanced_accuracy_pct", "rule_count")
        assert [{k: r[k] for k in keys} for r in ref] == [{k: r[k] for k in keys} for r in mine], (ds, control)


@needs_cache
@pytest.mark.parametrize("ds", ["PMLB:ecoli", "PMLB:saheart", "EXT7:voting_records"])
@pytest.mark.parametrize("protocol", ["80_20", "60_20_20"])
def test_f3_f4_exactly_equal_c1(ds, protocol):
    h = _handle(ds)
    for seed in (1, 2, 3):
        lay = make_layout(h.frame[list(h.features) + [h.target]], h.target, seed, protocol)
        cont, cat = _types(h, lay.train)
        c1 = fit_control("C1", lay, list(h.features), cont, cat, h.target)
        for arm in ("F3", "F4"):
            res = fit_control(arm, lay, list(h.features), cont, cat, h.target)
            assert exact_parity(res, c1)["pass"], (ds, protocol, seed, arm)


@needs_cache
def test_layout_is_budget_invariant():
    h = _handle("PMLB:ecoli")
    a = make_layout(h.frame[list(h.features) + [h.target]], h.target, 5, "80_20")
    b = make_layout(h.frame[list(h.features[:2]) + [h.target]], h.target, 5, "80_20")
    assert a.hashes == b.hashes


def test_exact_reduct_beyond_cap_is_blocked_greedy_is_not():
    rng = np.random.default_rng(0)
    cols = [f"a{i}" for i in range(C.MAX_EXACT_FEATURES + 1)]
    df = pd.DataFrame(rng.integers(0, 2, size=(60, len(cols))).astype(str), columns=cols)
    df["y"] = rng.integers(0, 2, size=60).astype(str)
    with pytest.raises(ResourceBlocked):
        induce_arm({"c": df}, cols, "y", "EXACT_LOCAL")
    out = induce_arm({"c": df}, cols, "y", "GREEDY_LOCAL")
    assert out["c"].reduct_candidates == -1                     # labelled: not a minimum-cardinality proof


def test_budgets_never_duplicate_full():
    b = {label: status for label, _, status in budgets_for(6)}
    assert b["F2"] == b["F4"] == "APPLICABLE"
    assert b["F6"] == "NOT_APPLICABLE_DUPLICATES_FULL" and b["F8"] == "NOT_APPLICABLE_TOO_FEW_FEATURES"
    assert b["FULL"] == "APPLICABLE"


def test_noise_is_label_free_and_count_matched():
    assert [n_noise(k) for k in (2, 4, 6, 8, 12, 16)] == [1, 1, 2, 2, 3, 4]
    feats = budget_features("NOISE", ["x1", "x2", "x3", "x4", "x5", "x6", "x7"], 6)
    assert len(feats) == 6 and sum(f.startswith("__noise_") for f in feats) == 2
    f = pd.DataFrame({"__row_id__": [3, 1, 2], "y": ["a", "b", "a"]})
    g = f.assign(y=["b", "b", "b"])
    assert add_noise(f, 2, 7, 10).drop(columns="y").equals(add_noise(g, 2, 7, 10).drop(columns="y"))


def test_mi_ordering_reads_training_rows_only():
    train = pd.DataFrame({"a": list("xxyy") * 5, "b": list("xyxy") * 5, "y": list("ppqq") * 5})
    order, mi = order_features("MI_TRAIN", ["b", "a"], 1, train, [], ["a", "b"], "y")
    assert order == ["a", "b"] and mi["a"] > mi["b"]
    assert mutual_information(np.array(list("xxyy")), np.array(list("ppqq"))) == pytest.approx(np.log(2))


def _ev(pred, state, truth):
    return {"row_id": np.arange(len(truth)), "truth": np.array(truth, dtype=object),
            "A_ALL_RULES__STANDARD_VOTING": np.array(pred, dtype=object), "A_ALL_RULES__state": np.array(state),
            "A_ALL_RULES__truth_in_candidates": np.array([p == t for p, t in zip(pred, truth)])}


def test_decomposition_is_exact_and_transitions_partition():
    t = ["a", "b", "a", "b", "a"]
    ea = _ev(["a", "b", "b", "b", "a"], ["SINGLE", "CONFLICT", "CONFLICT", "SINGLE", "NO_RULE"], t)
    eb = _ev(["a", "a", "a", "a", "b"], ["SINGLE", "SINGLE", "CONFLICT", "NO_RULE", "NO_RULE"], t)
    d = decomposition(ea, eb, "A_ALL_RULES", "STANDARD_VOTING")
    assert d["gap_pp"] == pytest.approx(40.0)
    assert sum(d[f"contrib_{s}_pp"] for s in ("single", "conflict", "no_rule")) == pytest.approx(d["gap_pp"])
    tr = transitions(ea, eb, "A_ALL_RULES", "STANDARD_VOTING")
    assert sum(v for k, v in tr.items() if k != "n") == 5
    assert candidate_recall(ea, "A_ALL_RULES")["covered_rows"] == 4


def test_local_guard_refuses_large_data(monkeypatch):
    monkeypatch.delenv("LEM2_PHASE3_REMOTE", raising=False)
    with pytest.raises(SystemExit):
        guard_local(["UCI20:covertype"], 1)
    with pytest.raises(SystemExit):
        guard_local(["PMLB:ecoli"], C.LOCAL_SMOKE_MAX_MODELS + 1)
    guard_local(["PMLB:ecoli"], 1)


def test_permanent_exclusions_cannot_load():
    from phase3.loader import Excluded, load_full
    for ds in C.PERMANENTLY_EXCLUDED:
        with pytest.raises(Excluded):
            load_full(ds)
