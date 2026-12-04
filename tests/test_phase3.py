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


def test_parity_failure_is_fail_closed_on_resume(tmp_path):
    import json
    from phase3.runner import ParityStop, check_stop, resume_skip, stop_marker, write_stop
    meta = {"params_sha256": C.params_sha256(), "evidence_mode": "core", "prereg_version": C.PREREG_VERSION}
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"complete": True, **meta}))
    assert resume_skip(ok, meta, tmp_path, "PMLB:ecoli") is True
    assert resume_skip(tmp_path / "missing.json", meta, tmp_path, "PMLB:ecoli") is False
    stale = tmp_path / "stale.json"
    stale.write_text(json.dumps({"complete": True, **meta, "params_sha256": "0" * 64}))
    with pytest.raises(RuntimeError, match="resume refused"):
        resume_skip(stale, meta, tmp_path, "PMLB:ecoli")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"complete": True, **meta, "parity_failed": True}))
    with pytest.raises(ParityStop):
        resume_skip(bad, meta, tmp_path, "PMLB:ecoli")
    assert stop_marker(tmp_path, "PMLB:ecoli").exists()
    with pytest.raises(ParityStop):                       # every later task/budget of the dataset is refused
        check_stop(tmp_path, "PMLB:ecoli")
    check_stop(tmp_path, "PMLB:saheart")                  # other datasets continue
    write_stop(tmp_path, "PMLB:ecoli", "second reason")   # first reason is kept
    assert "parity failure" in json.loads(stop_marker(tmp_path, "PMLB:ecoli").read_text())["reason"]


def test_cache_pickle_is_hashed_before_unpickling(tmp_path):
    import json
    from phase3.loader import SourceMismatch, load_cached
    prep = tmp_path / "prepared"
    prep.mkdir()
    (prep / "PMLB__ecoli.pkl").write_bytes(b"not a pickle")
    (prep / "PMLB__ecoli.json").write_text(json.dumps({"pickle_sha256": "0" * 64, "full_prepared_sha256": "x"}))
    with pytest.raises(SourceMismatch, match="not unpickled"):
        load_cached("PMLB:ecoli", str(tmp_path))


def test_assemble_excludes_stopped_datasets_and_reports_ba_selection(tmp_path):
    import json
    from phase3 import assemble
    run = tmp_path / "run"
    (run / "STOP").mkdir(parents=True)
    (run / "STOP" / "PMLB__ecoli.json").write_text(json.dumps({"dataset": "PMLB:ecoli", "reason": "test"}))
    (run / "checkpoints" / "PMLB__ecoli").mkdir(parents=True)
    (run / "checkpoints" / "PMLB__ecoli" / "x.json").write_text(json.dumps({"complete": True, "dataset": "PMLB:ecoli"}))
    assemble.main(str(run), str(tmp_path / "out"))
    st = pd.read_csv(tmp_path / "out" / "STOPPED_DATASETS.csv")
    assert list(st.dataset) == ["PMLB:ecoli"]
    rows = [{"split": "val", "rule_variant": "A", "selection_policy": "STANDARD_VOTING", "accuracy_pct": 80, "balanced_accuracy_pct": 50},
            {"split": "val", "rule_variant": "A", "selection_policy": "FIRST_MATCH", "accuracy_pct": 70, "balanced_accuracy_pct": 60}]
    assert assemble.select_policy(rows, "A") == "STANDARD_VOTING"
    assert assemble.select_policy(rows, "A", "balanced_accuracy_pct") == "FIRST_MATCH"


def test_parity_record_skips_unscheduled_and_fails_asymmetric_blocks():
    from phase3.runner import parity_record
    ok = {"status": "OK"}
    blocked = {"status": "RESOURCE_BLOCKED: exact reduct > 16"}
    # F3/F4 are not scheduled under RANDOM/NOISE: nothing to check, never a failure
    assert parity_record({"C1": object()}, {"C1": ok}, C.CONTROLS_BY_ORDERING["RANDOM"]) == {}
    assert parity_record({"C1": object()}, {"C1": ok}, C.CONTROLS_BY_ORDERING["NOISE"]) == {}
    # scheduled on both sides, one ran and one was blocked -> failure
    r = parity_record({"C1": object()}, {"C1": ok, "F3": blocked, "F4": blocked}, C.CONTROLS_BY_ORDERING["SOURCE"])
    assert r["F3==C1"]["pass"] is False and r["F3==C1"]["reason"].startswith("ASYMMETRIC_BLOCK")
    # both blocked -> not evaluated (not a failure)
    r = parity_record({}, {"C1": blocked, "F3": blocked, "F4": blocked}, C.CONTROLS_BY_ORDERING["MI_TRAIN"])
    assert all(v["pass"] is None for v in r.values()) and len(r) == 2


def test_aggregate_decomposition_equals_row_level():
    """Amendment A4: per-state counts in aggregate rows reproduce the row-level decomposition exactly."""
    from phase3.evidence import aggregate_candidate_recall, aggregate_decomposition, correct_by_state, state_counts
    t = ["a", "b", "a", "b", "a", "b"]
    ea = _ev(["a", "b", "b", "b", "a", "a"], ["SINGLE", "CONFLICT", "CONFLICT", "SINGLE", "NO_RULE", "CONFLICT"], t)
    eb = _ev(["a", "a", "a", "a", "b", "b"], ["SINGLE", "SINGLE", "CONFLICT", "NO_RULE", "NO_RULE", "SINGLE"], t)

    def agg(ev):
        st, pred = ev["A_ALL_RULES__state"], ev["A_ALL_RULES__STANDARD_VOTING"]
        hit = ev["A_ALL_RULES__truth_in_candidates"]
        return {"eval_rows": len(t), "candidate_coverage_pct": 100.0 * hit.mean(),
                **state_counts(st, hit), **correct_by_state(st, pred == ev["truth"])}
    row = decomposition(ea, eb, "A_ALL_RULES", "STANDARD_VOTING")
    ag = aggregate_decomposition(agg(ea), agg(eb))
    for c in ag:
        assert ag[c] == pytest.approx(row[c], nan_ok=True), c
    cr, ar = candidate_recall(ea, "A_ALL_RULES"), aggregate_candidate_recall(agg(ea))
    for c in ar:
        assert ar[c] == pytest.approx(cr[c], nan_ok=True), c


@needs_cache
def test_formal_stages_write_no_row_evidence_but_keep_counts(tmp_path):
    from phase3.config import ROW_EVIDENCE_BY_STAGE
    assert ROW_EVIDENCE_BY_STAGE == {"acceptance": "all", "pilot": "none", "full": "none"}
    h = _handle("PMLB:ecoli")
    lay = make_layout(h.frame[list(h.features) + [h.target]], h.target, 1, "80_20")
    cont, cat = _types(h, lay.train)
    res = fit_control("C1", lay, list(h.features), cont, cat, h.target)
    r = next(x for x in res.rows if x["split"] == "test")
    assert r["n_single"] + r["n_conflict"] + r["n_no_rule"] == r["eval_rows"]
    assert 100.0 * (r["correct_single"] + r["correct_conflict"] + r["correct_no_rule"]) / r["eval_rows"] ==         pytest.approx(r["accuracy_pct"])
