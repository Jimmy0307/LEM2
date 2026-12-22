"""Acceptance tests of the 2026-12-23 closure study (partition, tracing, diagnosis, strategies, resume)."""
import gzip
import itertools
import json

import numpy as np
import pandas as pd
import pytest

from experiments.closure_20261223 import config as C
from experiments.closure_20261223 import diagnose, partition, run, study
from experiments.closure_20261223.data import Table
from experiments.closure_20261223.lem2x import bootstrap_rules, dedup, induce, k_cover
from experiments.closure_20261223.predict import ABSTAIN, Matcher, case_types, fit, predict, scores
from fedrs.predict import build_context, match_matrix, resolve
from roughset.core import Rule, induce_lem2
from roughset.evaluation import audit_conflict_cases
from roughset.federated import union_rules

COLS = ["a", "b", "c", "d"]


def table(seed, n=90, k=3, classes=3, noise=0.3):
    rng = np.random.default_rng(seed)
    X = rng.integers(0, k, (n, len(COLS)))
    y = np.where(rng.random(n) < noise, rng.integers(0, classes, n), (X[:, 0] + X[:, 1]) % classes)
    df = pd.DataFrame(X.astype(str), columns=COLS)
    return df.assign(y=[f"k{v}" for v in y])


def grouped(n_groups=20):
    df = table(0, 100)
    return df.assign(__subject__=[f"S{i % n_groups:02d}" for i in range(len(df))])


# ------------------------------------------------------------ partition --
@pytest.mark.parametrize("n", [3, 10, 100, 101, 10368])
def test_random_permutation_is_a_partition(n):
    p = partition.random_permutation(n, 3, 5)
    flat = np.concatenate(list(p.values()))
    sizes = [len(v) for v in p.values()]
    assert sorted(flat.tolist()) == list(range(n)) and sum(sizes) == n and max(sizes) - min(sizes) <= 1
    assert all(not set(a) & set(b) for a, b in itertools.combinations(p.values(), 2))


@pytest.mark.parametrize("kind", ["RANDOM_PERM", "STRATIFIED", "DIRICHLET_0.5", "DIRICHLET_0.1", "UNEQUAL"])
def test_all_ownership_regimes_are_disjoint_and_deterministic(kind):
    df = table(1, 150)
    a, b = partition.make(kind, df, "y", 9), partition.make(kind, df, "y", 9)
    assert all(np.array_equal(a[k], b[k]) for k in a)
    r = partition.audit(a, df, COLS, "y")
    assert r["row_status"] == "ROW_DISJOINT_VERIFIED" and r["rows_never_assigned"] == 0
    assert r["subject_status"] == "SUBJECT_DISJOINT_UNVERIFIABLE"


def test_seed_changes_the_partition():
    assert not np.array_equal(partition.random_permutation(50, 3, 1)["Client_1"],
                              partition.random_permutation(50, 3, 2)["Client_1"])


def test_overlap_control_is_detected_as_invalid_ownership():
    df = table(1, 150)
    r = partition.audit(partition.make("OVERLAP_BOOT", df, "y", 1), df, COLS, "y")
    assert r["row_status"] == "ROW_OVERLAP_PRESENT" and r["rows_shared_by_clients"] > 0 and r["rows_never_assigned"] > 0


def test_group_partition_and_audit():
    df = grouped()
    assert partition.audit(partition.make("GROUP", df, "y", 1), df, COLS, "y")["subject_status"] == \
        "SUBJECT_DISJOINT_VERIFIED"
    assert partition.audit(partition.make("RANDOM_PERM", df, "y", 1), df, COLS, "y")["subject_status"] == \
        "SUBJECT_OVERLAP_PRESENT"
    with pytest.raises(ValueError):
        partition.group_aware(["x", "y"], 3, 0)


def _tab(df, cont=()):
    f = df.assign(__row_id__=np.arange(len(df)))
    return Table("t", f, tuple(COLS), tuple(cont), "y", "", "", "__subject__" in df)


def test_outer_split_has_no_row_or_subject_leakage():
    t = _tab(grouped())
    tr, te = study.outer_split(t, 3)
    assert not set(tr["__row_id__"]) & set(te["__row_id__"]) and len(tr) + len(te) == len(t.frame)
    tr, te = study.outer_split(t, 3, group=True)
    assert not set(tr["__subject__"]) & set(te["__subject__"]) and len(tr) + len(te) == len(t.frame)


def test_preprocessing_never_reads_test_values_or_labels():
    df = table(2, 80).assign(a=np.linspace(0, 1, 80))
    t = _tab(df, cont=("a",))
    tr, te = study.outer_split(t, 1)
    base, _, _ = study.discretise(t, tr, te)
    changed, _, _ = study.discretise(t, tr, te.assign(a=te["a"] * 1000 - 5, y="zzz"))
    pd.testing.assert_frame_equal(base, changed)


# ------------------------------------------------- LEM2 mathematical regression --
@pytest.mark.parametrize("seed", range(25))
def test_tau_one_is_canonical_lem2_rule_for_rule(seed):
    df = table(seed, n=40 + 5 * seed, noise=0.1 * (seed % 6))
    got = induce(df, COLS, "y", 1.0, "s")
    assert got.rules == induce_lem2(df, COLS, "y", source="s")
    assert {r.key for r in got.rules} <= {r.key for r in got.raw}


@pytest.mark.parametrize("tau", C.TAUS)
def test_relaxed_rules_meet_tau_and_cover_the_relaxed_lower_approximation(tau):
    for seed in range(6):
        df = table(seed)
        rules, y = induce(df, COLS, "y", tau).rules, df["y"].to_numpy()
        M = Matcher(rules).match(df)
        for j, r in enumerate(rules):
            assert (y[M[:, j]] == r.decision).mean() >= tau - 1e-9
        g = df.groupby(COLS)["y"]
        share = g.transform(lambda s: s.value_counts(normalize=True).max())
        assert M[(share >= tau).to_numpy()].any(axis=1).all()
    with pytest.raises(ValueError):
        induce(df, COLS, "y", 0.5)


def test_bootstrap_stays_inside_the_client():
    df = table(3).assign(a=lambda d: "only_here_" + d["a"])
    boots = bootstrap_rules(df, COLS, "y", 3, 1)
    seen = {(c, v) for c in COLS for v in df[c]}
    assert len(boots) == 3 and all(cond in seen for b in boots for r in b for cond in r.conditions)
    assert boots == bootstrap_rules(df, COLS, "y", 3, 1)


def test_k_cover_keeps_base_adds_only_certain_rules_and_never_lowers_coverage():
    df = table(4)
    y = df["y"].to_numpy()
    base = induce(df, COLS, "y").rules
    pool = dedup([r for b in bootstrap_rules(df, COLS, "y", 6, 2) for r in b])
    out = k_cover(base, pool, Matcher(base).match(df), Matcher(pool).match(df), y, 3)
    assert out[: len(base)] == base and len({r.key for r in out}) == len(out)
    M = Matcher(out).match(df)
    assert all((y[M[:, j]] == r.decision).all() for j, r in enumerate(out))


# ------------------------------------------------ matching, case types, policy --
R = [Rule((("a", "0"),), "k0"), Rule((("b", "0"),), "k0"), Rule((("c", "0"),), "k1")]


def test_case_types_and_coverage_by_hand():
    df = pd.DataFrame([["9", "9", "9", "9"], ["0", "9", "9", "9"], ["0", "0", "9", "9"], ["0", "9", "0", "9"]],
                      columns=COLS)
    M = Matcher(R).match(df)
    assert case_types(M, np.array(["k0", "k0", "k1"], dtype=object)).tolist() == ["NoRule", "Single", "Consensus",
                                                                                 "Conflict"]
    train = df.assign(y=["k1", "k0", "k0", "k1"])
    f = fit(R, train, "y")
    r = predict(f, f.matcher.counts(df))
    s = scores(np.array(["k0", "k0", "k0", "k1"], dtype=object), r, f.default)
    assert r["pred"][0] == ABSTAIN and s["match_coverage_pct"] == 75 and s["norule_pct"] == 25
    assert s["correct_pct"] <= s["answered_pct"] and s["selective_acc_pct"] >= s["correct_pct"]


@pytest.mark.parametrize("seed", range(8))
def test_matching_and_standard_voting_equal_the_frozen_engine(seed):
    df, new = table(seed, 120), table(seed + 100, 80)
    rules = union_rules({c: induce_lem2(df.iloc[i::3], COLS, "y", source=c) for i, c in enumerate("ABC")})
    f = fit(rules, df, "y")
    M = f.matcher.match(new)
    assert np.array_equal(M, match_matrix(new, rules))
    r = predict(f, f.matcher.counts(new))
    want = resolve(M, build_context(rules, df, "y", f.default), "STANDARD_VOTING")
    hit = M.any(axis=1)
    assert (r["pred"][hit] == want[hit]).all() and (r["pred"][~hit] == ABSTAIN).all()
    old = audit_conflict_cases(new, rules, want, "y")["conflict_case_flags"]
    assert ((r["kind"] == "Conflict") == np.array(old)).all()


def test_tie_is_not_norule():
    train = pd.DataFrame([["0", "9", "9", "9", "k0"], ["9", "9", "0", "9", "k1"]], columns=[*COLS, "y"])
    f = fit([R[0], R[2]], train, "y")
    r = predict(f, f.matcher.counts(pd.DataFrame([["0", "9", "0", "9"]], columns=COLS)))
    assert r["tie"][0] and r["kind"][0] == "Conflict" and r["pred"][0] != ABSTAIN


def test_partial_matching_only_touches_norule_rows():
    df, new = table(5, 60), table(77, 60)
    f = fit(induce_lem2(df, COLS, "y"), df, "y")
    c = f.matcher.counts(new)
    a, b = predict(f, c), predict(f, c, partial=0.01)
    hit = a["kind"] != "NoRule"
    assert (a["pred"][hit] == b["pred"][hit]).all() and (a["kind"] == b["kind"]).all()
    assert not b["rescued"][hit].any() and (b["pred"] != ABSTAIN).mean() >= (a["pred"] != ABSTAIN).mean()


def test_global_confidence_filter_is_monotone():
    df, new = table(6, 200), table(61, 100)
    rules = dedup([r for i in range(3) for r in induce(df.iloc[i::3], COLS, "y").rules])
    grid = study.evaluate_grid({"LEM2": rules}, df, new, "y")
    v = [grid[("LEM2", c, None)] for c in C.CONF_GLOBAL]
    assert all(a["rules"] >= b["rules"] and a["norule_pct"] <= b["norule_pct"] for a, b in zip(v, v[1:]))


# ------------------------------------------------------------- diagnosis --
@pytest.mark.parametrize("seed", range(6))
def test_oracle_equals_brute_force_over_all_certain_rules(seed):
    tr, te = table(seed, 40, k=4), table(seed + 50, 30, k=5)
    a, b = diagnose.encode(tr, te, COLS)
    y = pd.factorize(tr["y"])[0]
    for i in range(len(te)):
        brute = 0
        for r in range(1, 5):
            for s in itertools.combinations(range(4), r):
                m = (a[:, s] == b[i, s]).all(axis=1)
                if m.any() and len(set(y[m])) == 1:
                    brute = max(brute, int(m.sum()))
        got = diagnose.oracle(b[i], a, y)
        assert got["exists"] == (brute > 0) and got["support"] <= brute


@pytest.mark.parametrize("kind", ["RANDOM_PERM", "DIRICHLET_0.5"])
def test_merge_integrity_and_attribution_invariants(kind):
    for seed in range(5):
        tr, te = table(seed, 90, k=4, noise=0.5), table(seed + 9, 80, k=5)
        te = te.assign(__row_id__=range(len(te)))
        parts = partition.make(kind, tr, "y", seed)
        local, rules, _, f, res = study.baseline(tr, te, COLS, "y", parts)
        assert [r.key for r in rules] == [r.key for r in union_rules({n: i.rules for n, i in local.items()})]
        rec, fun = study.diagnose_cell(tr, te, COLS, "y", parts, local, f, res, np.zeros(len(te), bool))  # raises on T1/T2
        assert len(rec) == int((res["kind"] == "NoRule").sum())
        assert not any(r["AGGREGATION_LOSS"] for r in rec) and all(r["cause"] in diagnose.ORDER for r in rec)
        assert fun["oracle_certain_pct"] >= fun["raw_pct"] >= fun["local_union_pct"] == fun["union_pct"]


# ------------------------------------------------------ selection, checkpoint --
def test_choice_uses_validation_scores_only():
    val = {s: {"correct_pct": 50.0, "conflict_pct": 10.0, "rules": 5} for s in study.settings()}
    target = ("RELAX_0.8", 0.7, 0.5)
    val[target] = {"correct_pct": 60.0, "conflict_pct": 30.0, "rules": 9}
    val[("LEM2", 0.9, None)] = {"correct_pct": 59.5, "conflict_pct": 1.0, "rules": 3}
    arms = study.choose(val)
    assert arms["E1_MAX_CORRECT"] == target and arms["E2_LOW_CONFLICT"] == ("LEM2", 0.9, None)
    assert arms["A_BASELINE"] == ("LEM2", None, None)


def test_checkpoint_resume_and_failure_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "main_cell", lambda n, s: {"x": np.float64(s)} if s != 2 else 1 / 0)
    ok, bad = tmp_path / "a.json.gz", tmp_path / "b.json.gz"
    assert run.work("main", "d", 1, str(ok), "K") is None
    assert "ZeroDivisionError" in run.work("main", "d", 2, str(bad), "K")["error"]
    assert json.loads(gzip.decompress(ok.read_bytes()))["result"] == {"x": 1.0}
    assert not bad.exists() and not list(tmp_path.glob("*.tmp"))


def test_whole_cells_are_deterministic_and_internally_consistent(monkeypatch):
    df = grouped().assign(a=np.linspace(0, 1, 100))
    monkeypatch.setattr(study, "load", lambda name: _tab(df, cont=("a",)))
    monkeypatch.setattr(C, "BOOT_M", 3)
    first, second = study.main_cell("t", 1), study.main_cell("t", 1)
    drop = {"seconds", "induction_s"}
    strip = lambda r: [{k: v for k, v in x.items() if k not in drop} for rows in r.values() for x in rows]
    assert json.dumps(strip(first), default=run._json) == json.dumps(strip(second), default=run._json)
    base = {(m["regime"], m["model"]): m for m in first["models"]}
    fed = base[("RANDOM_PERM", "FEDERATED")]
    arm = next(s for s in first["strategies"] if s["regime"] == "RANDOM_PERM" and s["arm"] == "A_BASELINE")
    full = next(s for s in first["subsets"] if s["regime"] == "RANDOM_PERM" and s["k"] == 3)
    std = next(p for p in first["policies"] if p["regime"] == "RANDOM_PERM" and p["policy"] == "STANDARD_VOTING")
    assert fed["correct_pct"] == arm["correct_pct"] == full["correct_pct"] == std["correct_pct"]   # 4 separate paths
    total = sum(fed[f"{k}_pct"] for k in ("norule", "single", "consensus", "conflict"))
    assert abs(total - 100) < 1e-9 and len(first["cases"]) == fed["n_test"]
    lost = sum(c["rows"] for c in first["causes"] if c["regime"] == "RANDOM_PERM")
    assert lost == round(fed["norule_pct"] * fed["n_test"] / 100)
    ab = {r["ablation"]: r for r in study.ablation_cell("t", 1)["ablation"]}
    assert ab["BASE"]["correct_pct"] == fed["correct_pct"] and {"BINS_2", "LOCAL_REDUCT"} <= set(ab)
    prot = {r["protocol"]: r for r in study.group_cell("t", 1)["group"]}
    assert prot["ROW_SPLIT+ROW_CLIENTS"]["subjects_train_and_test"] > 0
    assert prot["SUBJECT_SPLIT+SUBJECT_CLIENTS"]["subjects_in_2plus_clients"] == 0


def test_changed_raw_file_stops_loading(tmp_path, monkeypatch):
    from experiments.closure_20261223 import data
    (tmp_path / "balance").mkdir()
    (tmp_path / "balance" / "balance-scale.data").write_text("B,1,1,1,1\n")
    monkeypatch.setattr(data, "RAW_ROOT", tmp_path)
    data.load.cache_clear()
    with pytest.raises(RuntimeError, match="SHA-256"):
        data.load("balance")


def test_t2_premise_unowned_rows_do_not_abort_the_overlap_control():
    tr = pd.DataFrame([["0", "0", "0", "0", "k0"], ["1", "1", "1", "1", "k1"]], columns=[*COLS, "y"])
    te = tr.iloc[[1]].assign(__row_id__=[0]).reset_index(drop=True)
    parts = {"Client_1": np.array([0]), "Client_2": np.array([0])}                       # row 1 is owned by nobody
    local, _, _, f, res = study.baseline(tr, te, COLS, "y", parts)
    rec, _ = study.diagnose_cell(tr, te, COLS, "y", parts, local, f, res, np.zeros(1, bool))
    assert rec[0]["pooled_certain_rule_exists"] and rec[0]["cause"] == "CERTAINTY_LIMIT"
