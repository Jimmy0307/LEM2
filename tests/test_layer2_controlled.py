import json
from dataclasses import replace
import numpy as np
import pandas as pd
import pytest

from federated_decision_making.runner import Case
from federated_decision_making.layer2 import (
    FULL19, VARIANTS, run_controlled, induce_local, _union, _settings, export_results,
)


def toy():
    n = 180
    return pd.DataFrame({"a": np.arange(n)%3, "b": np.arange(n)%5,
                         "x": np.arange(n, dtype=float), "target": ["A","B","C"]*(n//3)})


def case(tmp_path, **kw):
    p = tmp_path/"toy.csv"
    toy().to_csv(p, index=False)
    args = dict(dataset_id="layer2_toy", csv=str(p), target="target",
                features=("a","b","x"), algorithm="lem2", seed=3, scenario="CENTRALIZED",
                options={"feature_mode":"REDUCT"})
    args.update(kw)
    return Case(**args)


@pytest.fixture
def engine():
    # Avoid expensive repeated hashing in unit tests; production always fingerprints.
    return {"code_sha256":"test-only", "prism_source_sha256":"test-only", "runtime":{}}


@pytest.mark.parametrize("scenario", ["CENTRALIZED", "FED_IID", "FED_A05", "FED_A01"])
@pytest.mark.parametrize("mode", ["ALL_FEATURES", "REDUCT"])
def test_lem2_prism_same_protocol(tmp_path, scenario, mode, engine):
    pytest.importorskip("fdm_prism")
    c = case(tmp_path, scenario=scenario, options={"feature_mode":mode})
    a = run_controlled(c, engine=engine)
    b = run_controlled(replace(c, algorithm="prism"), engine=engine)
    assert a["pair_contract"] == b["pair_contract"]
    assert a["pair_sha256"] == b["pair_sha256"] and a["run_id"] != b["run_id"]
    for r in (a,b):
        assert len(r["metrics"]) == 12
        assert set(r["model_diagnostics"]["coverage"]) == {"train","validation","test"}
        for row in r["metrics"]:
            assert set(row) == set(FULL19) | {"rule_variant"}
            assert row["covered_count"]+row["no_match_count"] == row["test_rows"]
        for variant in VARIANTS:
            rows = [x for x in r["metrics"] if x["rule_variant"]==variant]
            assert len(rows)==6
            assert max(x["accuracy_pct"] for x in rows)-min(x["accuracy_pct"] for x in rows) <= rows[0]["conflict_rate_pct"]+1e-8
    export_results([a,b],tmp_path)
    assert tuple(pd.read_csv(tmp_path/f"FULL19_lem2_{mode}_A_ALL_RULES.csv").columns)==FULL19


def test_lem2_reduct_native_parity(tmp_path, engine):
    from fedrs.experiment import fit_model
    from fedrs.predict import match_matrix, variant_matrix, resolve_scalable, POLICIES
    from federated_decision_making.layer2 import prepare
    from federated_decision_making.evaluation import scores
    from federated_decision_making.runner import _split
    from federated_decision_making.layer2 import _partition
    c=case(tmp_path,scenario="FED_IID")
    raw=toy()
    options=_settings(c)
    tables, _, _, prep, *_ = prepare(c,raw,options)
    train,val,test=_split(raw,c.target,c.seed,c.split)
    clients,*_=_partition(train,c)
    model=fit_model(c.features,prep["continuous"],prep["categorical"],c.target,
                    clients,train,val,test,"EQUAL_WIDTH_3","CLASSICAL",1.0)
    r=run_controlled(c,engine=engine)
    assert [tuple(tuple(t) for t in x["conditions"]) for x in r["model_diagnostics"]["rules"]] == [x.conditions for x in model.rules]
    assert [x["decision"] for x in r["model_diagnostics"]["rules"]] == [str(x.decision) for x in model.rules]
    M=match_matrix(model.frames["test"],model.rules)
    truth=model.frames["test"][c.target].astype(str).to_numpy()
    for row in r["metrics"]:
        pred=resolve_scalable(variant_matrix(M,model.ctx,row["rule_variant"]),model.ctx,row["selection_policy"])
        expected=scores(truth,pred)
        assert row["accuracy_pct"] == pytest.approx(100*expected["accuracy"])
        assert row["balanced_accuracy_pct"] == pytest.approx(100*expected["ba"])


def test_prism_rules_equal_upstream():
    pytest.importorskip("fdm_prism")
    from federated_prism.algorithms.custom_core import PRISM
    frame=pd.DataFrame({"a":["x","x","y","z"],"d":["A","A","B","B"]})
    native=PRISM().fit(frame[["a"]],frame.d)
    rules, meta=induce_local("prism",frame,["a"],"d","c",1)
    assert [(r.conditions,r.decision) for r in rules]==[(r.conditions,r.label) for r in native.rules]
    assert meta["native_local_support"]==[r.support for r in native.rules]


def test_ripper_prototype_never_injects_default(tmp_path, engine):
    c=case(tmp_path,algorithm="ripper_prototype",options={"feature_mode":"ALL_FEATURES"})
    result=run_controlled(c,engine=engine)
    assert len(result["metrics"])==12
    assert all(r["conditions"] for r in result["model_diagnostics"]["rules"])
    assert result["model_diagnostics"]["local"]["central"]["native"]["implementation"].endswith("NONCANONICAL_MDL")


def test_ripper_single_class_default_separate():
    frame=pd.DataFrame({"a":["x","x"],"d":["A","A"]})
    rules, meta=induce_local("ripper_prototype",frame,["a"],"d","c",1)
    assert not rules and meta["native_default"]=="A"


def test_invalid_options_and_memory_limits(tmp_path,engine):
    c=case(tmp_path,options={"feature_mode":"REDUCT","max_reduct_features":1})
    with pytest.raises(RuntimeError,match="EXACT_REDUCT_FEATURE_LIMIT"):
        run_controlled(c,engine=engine)
    with pytest.raises(ValueError,match="Unknown controlled options"):
        _settings(replace(c, options={"selection_policy":"FIRST_MATCH"}))


def test_checkpoint_json_roundtrip_and_strict_pairs(tmp_path, engine):
    from federated_decision_making.layer2 import load_verified, paired_rows
    from federated_decision_making.runner import write_checkpoint
    c=case(tmp_path)
    rec=run_controlled(c,engine=engine)
    path,created=write_checkpoint(rec,tmp_path)
    assert created
    assert load_verified(path,rec["request_contract"],rec["run_id"])==rec
    assert write_checkpoint(rec,tmp_path)[1] is False
    full=run_controlled(replace(c,options={"feature_mode":"ALL_FEATURES"}),engine=engine)
    pairs=paired_rows([rec,full])
    assert len(pairs)==12 and {x["comparison"] for x in pairs}=={"REDUCT_EFFECT"}
    with pytest.raises(ValueError,match="AMBIGUOUS_ARM"):
        paired_rows([rec,rec])
    bad=json.loads(path.read_text())
    bad["metrics"][0]["accuracy_pct"]=-1
    path.write_text(json.dumps(bad))
    with pytest.raises(RuntimeError,match="CHECKPOINT"):
        load_verified(path,rec["request_contract"],rec["run_id"])


def test_prism_empty_features_legal():
    pytest.importorskip("fdm_prism")
    frame=pd.DataFrame({"d":["A","A"]})
    rules,_=induce_local("prism",frame,[],"d","c",1)
    assert len(rules)==1 and not rules[0].conditions


def test_corrected_singleton_partition_no_leakage():
    from federated_decision_making.layer2_ripper_corrected import local_split
    y=np.array(["A","B","B","C","C","C","C"])
    g,p=local_split(y,np.random.default_rng(38))
    assert set(g)|set(p)==set(range(len(y)))
    assert not (set(g)&set(p))
    assert set(y[g])==set(y) and 0 in g and 0 not in p
    g2,p2=local_split(y,np.random.default_rng(38))
    assert np.array_equal(g,g2) and np.array_equal(p,p2)


def test_corrected_mdl_counts_and_model_cost():
    from federated_decision_making.layer2_ripper_corrected import data_dl,theory_dl,_choose_bits
    assert _choose_bits(5,2)==pytest.approx(np.log2(10))
    assert data_dl(100,100,10,10)>data_dl(100,100,0,0)
    assert theory_dl([(("a","x"),)],5)>theory_dl([],5)
    with pytest.raises(ValueError): data_dl(2,2,3,0)


def test_corrected_rare_class_and_residual():
    from federated_decision_making.layer2_ripper_corrected import fit_corrected
    df=pd.DataFrame({"x":["rare"]+["b"]*12+["c"]*18,
                     "d":["A"]+["B"]*12+["C"]*18})
    rules,meta=fit_corrected(df,["x"],"d",38)
    assert meta["implementation"].startswith("RIPPER_CONTROLLED_V2")
    assert meta["split_events"][0]["singleton_classes"]==["A"]
    assert all(e["grow_rows"]+e["prune_rows"]==e["active_rows"] for e in meta["split_events"])
    assert rules and all(terms for terms,_ in rules)
    for prev,cur in zip(meta["classes"],meta["classes"][1:]):
        assert cur["active_rows"]==prev["remaining_rows"]
    assert fit_corrected(df,["x"],"d",38)==(rules,meta)


def test_corrected_pure_client_default_not_vote():
    from federated_decision_making.layer2_ripper_corrected import fit_corrected
    rules,meta=fit_corrected(pd.DataFrame({"x":["a","b"],"d":["A","A"]}),["x"],"d",38)
    assert not rules and meta["native_default"]=="A"
    assert meta["status"]=="SINGLE_CLASS_DEFAULT_ONLY"


def test_corrected_two_classes_each_singleton():
    from federated_decision_making.layer2_ripper_corrected import fit_corrected
    rules,meta=fit_corrected(pd.DataFrame({"x":["a","b"],"d":["A","B"]}),["x"],"d",38)
    assert meta["split_events"] and not meta["split_events"][0]["pruning_available"]
    assert all(terms for terms,_ in rules)


def test_corrected_all_shared_outputs(tmp_path,engine):
    c=case(tmp_path,algorithm="ripper_corrected",options={"feature_mode":"ALL_FEATURES"})
    result=run_controlled(c,engine=engine)
    assert len(result["metrics"])==12
    assert result["model_diagnostics"]["local"]["central"]["native"]["implementation"].startswith("RIPPER_CONTROLLED_V2")
    assert all(r["conditions"] for r in result["model_diagnostics"]["rules"])


def test_layer2_exact_cache_parity_unsorted_attrs(tmp_path,engine):
    c=case(tmp_path,options={"feature_mode":"REDUCT"})
    a=run_controlled(c,engine=engine)
    b=run_controlled(replace(c,options={"feature_mode":"REDUCT","reduct_engine":"EXACT_CACHE"}),engine=engine)
    assert a["metrics"]==b["metrics"]
    assert a["model_diagnostics"]["rules"]==b["model_diagnostics"]["rules"]
    assert a["pair_sha256"]==b["pair_sha256"] and a["run_id"]!=b["run_id"]
    assert b["model_diagnostics"]["local"]["central"]["reduct"]["is_minimum_cardinality"]


def test_layer2_greedy_mode_preserves_pos(tmp_path,engine):
    c=case(tmp_path,options={"feature_mode":"GREEDY_POS"})
    b=run_controlled(c,engine=engine)
    red=b["model_diagnostics"]["local"]["central"]["reduct"]
    assert red["positive_region"]==red["full_positive_region"]
    assert not red["is_minimum_cardinality"]


# --- 2026-11-30: RIPPER native default class as an explicit, opt-in arm ---------------------

def test_default_class_option_validation(tmp_path, engine):
    with pytest.raises(ValueError):
        _settings(case(tmp_path, options={"feature_mode": "REDUCT",
                                          "default_class": "NATIVE_RIPPER_DEFAULT"}))
    with pytest.raises(ValueError):
        _settings(case(tmp_path, algorithm="ripper_corrected",
                       options={"feature_mode": "REDUCT", "default_class": "BOGUS"}))
    with pytest.raises(ValueError):
        _settings(case(tmp_path, algorithm="ripper_prototype",
                       options={"feature_mode": "REDUCT", "default_class": "NATIVE_RIPPER_DEFAULT"}))
    ok = _settings(case(tmp_path, algorithm="ripper_corrected",
                        options={"feature_mode": "REDUCT", "default_class": "NATIVE_RIPPER_DEFAULT"}))
    assert ok["default_class"] == "NATIVE_RIPPER_DEFAULT"


def test_explicit_shared_majority_keeps_historical_identity(tmp_path, engine):
    # Old checkpoints carry no default_class key; spelling the default must not fork run_id.
    a = _settings(case(tmp_path, algorithm="ripper_corrected", options={"feature_mode": "REDUCT"}))
    b = _settings(case(tmp_path, algorithm="ripper_corrected",
                       options={"feature_mode": "REDUCT", "default_class": "SHARED_MAJORITY"}))
    assert a == b and "default_class" not in b


def test_native_default_class_vote():
    from federated_decision_making.layer2 import native_default_class
    clients = {"c1": pd.DataFrame({"d": ["A"] * 10}), "c2": pd.DataFrame({"d": ["B"] * 5}),
               "c3": pd.DataFrame({"d": ["B"] * 8})}
    diag = {"c1": {"native": {"native_default": "A"}}, "c2": {"native": {"native_default": "B"}},
            "c3": {"native": {"native_default": "B"}}}
    assert native_default_class(diag, clients, "d") == "B"          # 13 rows vs 10
    tie = {"c1": pd.DataFrame({"d": ["A"] * 4 + ["B"]}), "c2": pd.DataFrame({"d": ["B"] * 3 + ["A"] * 2})}
    tdiag = {"c1": {"native": {"native_default": "A"}}, "c2": {"native": {"native_default": "B"}}}
    assert native_default_class(tdiag, tie, "d") == "A"             # 5 vs 5 rows; pooled A=6 > B=4
    even = {"c1": pd.DataFrame({"d": ["A", "B"]}), "c2": pd.DataFrame({"d": ["B", "A"]})}
    assert native_default_class(tdiag, even, "d") == "B"            # full tie: RIPPER order (last name)
    with pytest.raises(ValueError):
        native_default_class({"c1": {"native": {}}}, {"c1": pd.DataFrame({"d": ["A"]})}, "d")


@pytest.mark.parametrize("scenario", ["CENTRALIZED", "FED_IID"])
def test_native_default_arm_pairs_with_shared_arm(tmp_path, engine, scenario):
    shared = case(tmp_path, algorithm="ripper_corrected", scenario=scenario,
                  options={"feature_mode": "ALL_FEATURES"})
    native = replace(shared, options={"feature_mode": "ALL_FEATURES",
                                      "default_class": "NATIVE_RIPPER_DEFAULT"})
    a, b = run_controlled(shared, engine=engine), run_controlled(native, engine=engine)
    assert a["pair_sha256"] == b["pair_sha256"] and a["run_id"] != b["run_id"]
    assert a["model_diagnostics"]["rules"] == b["model_diagnostics"]["rules"]
    assert a["model_diagnostics"]["default_class_source"] == "SHARED_POOLED_MAJORITY"
    assert b["model_diagnostics"]["default_class_source"] == "NATIVE_RIPPER_DEFAULT"
    local = b["model_diagnostics"]["local"]
    if scenario == "CENTRALIZED":
        assert b["model_diagnostics"]["default_class"] == local["central"]["native"]["native_default"]
    assert all(r["conditions"] for r in b["model_diagnostics"]["rules"])   # default never a rule
    for x, y in zip(a["metrics"], b["metrics"]):
        assert (x["covered_count"], x["conflict_rate_pct"]) == (y["covered_count"], y["conflict_rate_pct"])


def test_native_default_changes_only_uncovered_rows():
    # Ordered RIPPER learns rules for minority classes; the default is "everything else".
    from fedrs.predict import build_context, match_matrix, resolve_scalable, POLICIES
    from roughset.core import Rule
    pooled = pd.DataFrame({"a": ["x", "y", "z", "z"], "d": ["A", "B", "C", "C"]})
    rules = (Rule((("a", "x"),), "A", "c"), Rule((("a", "y"),), "B", "c"))
    test = pd.DataFrame({"a": ["x", "y", "z"], "d": ["A", "B", "C"]})
    M = match_matrix(test, rules)
    for p in POLICIES:
        shared = resolve_scalable(M, build_context(rules, pooled, "d", "A"), p)
        native = resolve_scalable(M, build_context(rules, pooled, "d", "C"), p)
        assert list(shared[:2]) == list(native[:2]) == ["A", "B"]
        assert shared[2] == "A" and native[2] == "C"


def test_export_keeps_two_ripper_default_arms_separate(tmp_path, engine):
    base = case(tmp_path, algorithm="lem2", options={"feature_mode": "ALL_FEATURES"})
    shared = replace(base, algorithm="ripper_corrected")
    native = replace(shared, options={"feature_mode": "ALL_FEATURES", "default_class": "NATIVE_RIPPER_DEFAULT"})
    recs = [run_controlled(c, engine=engine) for c in (base, shared, native)]
    export_results(recs, tmp_path / "out")
    assert (tmp_path / "out" / "FULL19_ripper_corrected_ALL_FEATURES_A_ALL_RULES.csv").exists()
    assert (tmp_path / "out" / "FULL19_ripper_corrected-NATIVE_RIPPER_DEFAULT_ALL_FEATURES_A_ALL_RULES.csv").exists()
    paired = pd.read_csv(tmp_path / "out" / "PAIRED_EFFECTS.csv")
    kinds = paired.groupby(["comparison", "default_class"]).size().to_dict()
    assert kinds[("ALGORITHM_EFFECT", "SHARED_MAJORITY")] == 12
    assert kinds[("ALGORITHM_EFFECT", "NATIVE_RIPPER_DEFAULT")] == 12      # vs LEM2 (shared)
    assert kinds[("NATIVE_DEFAULT_EFFECT", "NATIVE_RIPPER_DEFAULT")] == 12  # vs same RIPPER, shared
    full = pd.read_csv(tmp_path / "out" / "CONTROLLED_RESULTS.csv")
    assert set(full.default_class) == {"SHARED_MAJORITY", "NATIVE_RIPPER_DEFAULT"}
    with pytest.raises(ValueError):
        export_results(recs + [recs[2]], tmp_path / "dup")
