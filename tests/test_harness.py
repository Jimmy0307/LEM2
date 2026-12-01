"""Common harness: contract tests + LEM2 regression against the existing 188x42 / #4 / 60/20/20 checkpoints."""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from harness.components import (ADAPTERS, BlockedSourceRequired, DatasetRegistry, FailClosedMissing, SplitManager,
                                ZhengYuanMissingPending)
from harness.contracts import PROTOCOLS, REPRESENTATIONS, DatasetHandle
from harness.pipeline import ResultWriter, run_one

RUNS = Path("/home/user/lem2_runs")
HAVE_RUNS = (RUNS / "expanded_188_42seeds" / "checkpoints" / "PMLB__bupa").exists()
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="run directories not present")


def toy(n=300, seed=0):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({"f0": rng.integers(0, 3, n).astype(str), "f1": rng.normal(size=n),
                       "class": rng.choice(["a", "b", "c"], n, p=[.5, .3, .2])})
    return DatasetHandle("TOY:toy", df, ("f0", "f1"), "class", True, (), (), {}, "toy")


# ------------------------------------------------------------------------------------------ contracts
@pytest.mark.parametrize("seed", [1, 7])
def test_splits_share_outer_test_and_are_disjoint(seed):
    d, sm = toy(), SplitManager()
    res = {p: sm.split(d, seed, p) for p in PROTOCOLS}
    tests = {p: sorted(r.test["__row_id__"]) for p, r in res.items()}
    assert tests["80_20"] == tests["64_16_20"] == tests["60_20_20"]
    n = len(d.frame)
    assert abs(len(res["60_20_20"].train) / n - .60) < .03 and abs(len(res["60_20_20"].val) / n - .20) < .03
    assert abs(len(res["64_16_20"].train) / n - .64) < .03 and abs(len(res["64_16_20"].val) / n - .16) < .03
    assert len(res["80_20"].val) == 0 and abs(len(res["80_20"].train) / n - .80) < .03


def test_unknown_protocol_rejected():
    with pytest.raises(ValueError):
        SplitManager().split(toy(), 1, "70_10_20")


def test_adapter_contract_fields():
    for name, cls in ADAPTERS.items():
        a = cls()
        assert a.name == name and a.representation in REPRESENTATIONS
        assert isinstance(a.canonical, bool) and a.label
    assert ADAPTERS["lem2"]().canonical
    assert not ADAPTERS["ripper_style"]().canonical and "NOT standard" in ADAPTERS["ripper_style"]().label
    assert "WORKING_ASSUMPTION" in ADAPTERS["prism"]().label


def test_drsa_refused_by_equality_pipeline():
    with pytest.raises(NotImplementedError):
        run_one(toy(), 1, "CENTRALIZED", "64_16_20", "drsa")


def test_missing_strategies():
    d = toy()
    FailClosedMissing().check(d)
    bad = DatasetHandle(d.dataset_id, d.frame.assign(f1=np.where(np.arange(len(d.frame)) == 0, np.nan, d.frame.f1)),
                        d.features, d.target, True, (), (), {}, "x")
    with pytest.raises(ValueError):
        FailClosedMissing().check(bad)
    with pytest.raises(BlockedSourceRequired):
        ZhengYuanMissingPending().check(d)


def test_toy_lem2_rows_and_writer_resume(tmp_path):
    rec = run_one(toy(), 3, "FED_IID", "64_16_20", "lem2")
    assert len(rec["rows"]) == 2 * 2 * 6
    for v in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
        t = [r for r in rec["rows"] if r["split"] == "test" and r["rule_variant"] == v]
        assert max(r["accuracy_pct"] for r in t) - min(r["accuracy_pct"] for r in t) <= t[0]["conflict_rate_pct"] + 1e-6
    w = ResultWriter(tmp_path, {"m": 1})
    key = ("TOY:toy", 3, "FED_IID", "64_16_20", "lem2")
    assert not w.done(*key)
    w.write(rec, *key)
    assert w.done(*key)
    with pytest.raises(ValueError):
        ResultWriter(tmp_path, {"m": 2})


# ------------------------------------------------------------------------------------------ LEM2 regression
FIELDS = ("accuracy_pct", "balanced_accuracy_pct", "conflict_rate_pct", "candidate_coverage_pct", "rule_count")
CASES = [(d, s, sc) for d in ("PMLB:bupa", "PMLB:backache") for s in (1, 2) for sc in
         ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")]


def _close(a, b):
    return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-9)


@needs_runs
@pytest.mark.parametrize("dataset,seed,scenario", CASES)
def test_lem2_regression_vs_main_and_protocol(dataset, seed, scenario):
    data = DatasetRegistry().load(dataset)
    d = dataset.replace(":", "__", 1)
    nested = run_one(data, seed, scenario, "64_16_20", "lem2")
    main = json.loads((RUNS / "expanded_188_42seeds/checkpoints" / d / f"seed{seed:02d}__{scenario}.json").read_text())
    got = {(r["rule_variant"], r["selection_policy"]): r for r in nested["rows"] if r["split"] == "test"}
    for r in main["rows"]:
        g = got[(r["rule_variant"], r["selection_policy"])]
        assert g["eval_rows"] == r["test_rows"] and g["train_rows"] == r["train_rows"]
        assert _close(g["coverage_pct"], r["test_coverage_pct"])
        for f in FIELDS:
            assert _close(g[f], r[f]), (f, g[f], r[f])
    prot = json.loads((RUNS / "protocol_compare_20261128/checkpoints" / d / f"seed{seed:02d}__{scenario}.json").read_text())
    hold = run_one(data, seed, scenario, "80_20", "lem2")
    want = {("NESTED_64_16_20", r["split"], r["rule_variant"], r["selection_policy"]): r for r in prot["rows"]}
    for rec, proto in ((nested, "NESTED_64_16_20"), (hold, "HOLDOUT_80_20")):
        for g in rec["rows"]:
            w = [x for x in prot["rows"] if x["protocol"] == proto and x["split"] == g["split"]
                 and x["rule_variant"] == g["rule_variant"] and x["selection_policy"] == g["selection_policy"]]
            assert len(w) == 1
            for f in FIELDS:
                assert _close(g[f], w[0][f]), (proto, f)


@needs_runs
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_lem2_regression_vs_602020(seed):
    root = None
    for r in ("protocol_602020_20261130", "protocol_602020_smoke_20261130"):
        if (RUNS / r / "checkpoints/PMLB__bupa" / f"seed{seed:02d}__FED_A01.json").exists():
            root = RUNS / r
            break
    if root is None:
        pytest.skip("no 60/20/20 checkpoint for bupa yet")
    data = DatasetRegistry().load("PMLB:bupa")
    for sc in ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01"):
        ref = json.loads((root / "checkpoints/PMLB__bupa" / f"seed{seed:02d}__{sc}.json").read_text())
        got = run_one(data, seed, sc, "60_20_20", "lem2")["rows"]
        for g in got:
            w = [x for x in ref["rows"] if x["split"] == g["split"] and x["rule_variant"] == g["rule_variant"]
                 and x["selection_policy"] == g["selection_policy"]]
            assert len(w) == 1
            for f in FIELDS:
                assert _close(g[f], w[0][f]), (sc, f)


@needs_runs
def test_csv_cache_reproduces_pickle_source(tmp_path):
    reg = DatasetRegistry()
    reg.export_csv_cache(["PMLB:bupa"], tmp_path)
    a, b = reg.load("PMLB:bupa"), DatasetRegistry(csv_cache=tmp_path).load("PMLB:bupa")
    assert a.prepared_sha256 == b.prepared_sha256
    ra = run_one(a, 1, "FED_A05", "60_20_20", "lem2")["rows"]
    rb = run_one(b, 1, "FED_A05", "60_20_20", "lem2")["rows"]
    assert [(r["accuracy_pct"], r["rule_count"]) for r in ra] == [(r["accuracy_pct"], r["rule_count"]) for r in rb]


def test_excluded_datasets_are_refused():
    from harness.components import DatasetExcluded, load_exclusions
    assert load_exclusions() == {"OML51:openml_1169", "OML51:openml_42732"}
    for ds in ("OML51:openml_1169", "OML51:openml_42732"):
        with pytest.raises(DatasetExcluded):
            DatasetRegistry().load(ds)
