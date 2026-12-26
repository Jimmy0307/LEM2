"""Statistics and figures of the closure study."""
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from experiments.closure_20261223 import analyze as A
from experiments.closure_20261223 import figures as F
from experiments.closure_20261223 import partial_audit as P
from experiments.closure_20261223.predict import fit, predict
from roughset.core import Rule

DATA = Path(__file__).resolve().parents[1] / "docs/research/closure_20261223/data"


def frame(values):
    return pd.DataFrame([(d, s, v) for (d, s), v in values.items()], columns=["dataset", "seed", "m"])


def test_paired_averages_seeds_inside_a_dataset_first():
    a = frame({("x", 1): 10., ("x", 2): 20., ("y", 1): 5., ("z", 1): 1.})
    b = frame({("x", 1): 0., ("x", 2): 0., ("y", 1): 0., ("z", 1): 0.})
    r = A.paired(a, b, "m", "t")
    assert r["n_datasets"] == 3 and r["diff_pp"] == pytest.approx((15 + 5 + 1) / 3) and (r["wins"], r["losses"]) == (3, 0)


def test_per_dataset_interval_uses_the_nadeau_bengio_factor():
    d = np.array([1., 2., 3., 4.])
    a, b = frame({("x", i): v for i, v in enumerate(d)}), frame({("x", i): 0. for i in range(4)})
    r = A.per_dataset(a, b, "m", "t").iloc[0]
    half = 3.182446 * d.std(ddof=1) * math.sqrt(1 / 4 + .25)
    assert r.nb_ci95_high - r.diff_pp == pytest.approx(half, rel=1e-5)


def test_holm_is_applied_within_each_metric():
    t = A.with_holm([{"metric": "a", "wilcoxon_p": .01}, {"metric": "a", "wilcoxon_p": .04}, {"metric": "b", "wilcoxon_p": .04}])
    assert t.holm_p.tolist() == pytest.approx([.02, .04, .04])


def test_shapley_matches_enumeration_of_orders_and_is_efficient():
    v = {"": 0., "1": 5., "2": 7., "3": 1., "1+2": 9., "1+3": 6., "2+3": 8., "1+2+3": 10.}
    sub = pd.DataFrame([{"dataset": "d", "seed": 1, "regime": "R", "subset": k, "match_coverage_pct": x, "correct_pct": x,
                         "conflict_pct": x} for k, x in v.items() if k])
    got = A.shapley(sub).query("metric == 'correct_pct'").set_index("client")["shapley"]
    for c in "123":
        exp = np.mean([v["+".join(sorted(o[:o.index(c) + 1]))] - v["+".join(sorted(o[:o.index(c)]))]
                       for o in itertools.permutations("123")])
        assert got[c] == pytest.approx(exp)
    assert got.sum() == pytest.approx(10.)


def test_incomplete_runs_are_refused(tmp_path):
    with pytest.raises((RuntimeError, KeyError)):
        A.read(tmp_path)


@pytest.fixture(scope="module")
def tables():
    return A.summarise(A.load_raw(DATA))


def test_published_tables_rebuild_from_the_published_raw_csv(tables):
    for name, t in tables.items():
        old = pd.read_csv(DATA / f"{name}.csv")
        assert list(old) == list(t) and len(old) == len(t), name
        for c in old:
            if pd.api.types.is_numeric_dtype(old[c]) and not pd.api.types.is_bool_dtype(old[c]):
                np.testing.assert_allclose(old[c], t[c].astype(float), rtol=1e-4, atol=1e-6, err_msg=f"{name}.{c}")


def test_published_numbers_are_internally_consistent(tables):
    m = pd.read_csv(DATA / "RAW_models.csv.gz")
    np.testing.assert_allclose(m[["norule_pct", "single_pct", "consensus_pct", "conflict_pct"]].sum(axis=1), 100, atol=1e-3)
    c = pd.read_csv(DATA / "RAW_cases.csv.gz")
    f = m[(m.model == "FEDERATED") & (m.regime == "RANDOM_PERM")].set_index(["dataset", "seed"])
    got = 100 * c.assign(z=c.kind == "NoRule").groupby(["dataset", "seed"])["z"].mean()
    np.testing.assert_allclose(got, f["norule_pct"].reindex(got.index), atol=1e-3)
    assert not c.loc[c.kind == "NoRule", "correct"].any() and c.loc[c.kind == "NoRule", "cause"].notna().all()
    assert (tables["T07_norule_causes_overall"].query("cause == 'AGGREGATION_LOSS'")["rows"] == 0).all()


def test_every_figure_is_generated_from_the_tables(tmp_path):
    k = F.Kit(DATA, tmp_path, "test")
    for f in (F.f01, F.f02, F.f03, F.f04, F.f05, F.f06, F.f07, F.f08, F.f09, F.f10, F.f11):
        f(k)
    assert len(list(tmp_path.glob("*.svg"))) == len(list(tmp_path.glob("*.png"))) == 11


def test_partial_conflict_counts_rescued_rows_with_disagreeing_rules():
    train = pd.DataFrame({"a": ["0", "1"], "b": ["0", "1"], "y": ["n", "p"]})
    rules = [Rule((("a", "0"), ("b", "0")), "n", 1), Rule((("a", "1"), ("b", "1")), "p", 1)]
    f = fit(rules, train, "y")
    counts = f.matcher.counts(pd.DataFrame({"a": ["0", "0", "0"], "b": ["1", "0", "9"]}))
    keep = np.ones(2, bool)
    p = predict(f, counts, keep, .5)
    assert p["rescued"].tolist() == [True, False, True]
    assert P.partial_conflict(f, counts, keep, .5, p["rescued"]).tolist() == [True, False, False]
    assert not P.partial_conflict(f, counts, keep, None, p["rescued"]).any()


def test_gap_between_models_splits_exactly_by_row_type():
    from experiments.closure_20261223 import academic_tables as T
    t = T.build(DATA)
    g = t["T35_gap_by_row_type"].pivot(index="regime", columns="part", values="diff_pp")
    np.testing.assert_allclose(g[["conflict", "agree", "norule"]].sum(axis=1), g["total"], atol=1e-6)
    raw = pd.read_csv(DATA / "RAW_academic_audit.csv.gz")
    assert raw.counts_match.all() and len(raw) == 14 * 42 * 3
    np.testing.assert_allclose(raw[["conf_left_two_sided_pct", "conf_left_one_sided_pct", "conf_left_uncovered_pct"]]
                               .dropna().sum(axis=1), 100, atol=1e-6)
    for name, df in t.items():
        old = pd.read_csv(DATA / f"{name}.csv")
        num = old.select_dtypes("number").columns
        np.testing.assert_allclose(old[num], df[num].astype(float), rtol=1e-4, atol=1e-5, err_msg=name)


def test_academic_audit_cell_reproduces_scores_and_client_counts(monkeypatch):
    from experiments.closure_20261223 import academic_audit as Q
    from experiments.closure_20261223.predict import Matcher
    train = pd.DataFrame({"a": ["0", "0", "1"], "y": ["n", "p", "p"]})
    rules = [Rule((("a", "0"),), "n", 1), Rule((("a", "1"),), "p", 1)]
    f = fit(rules, train, "y")
    assert Q.client_counts_match(rules, f, train, "y", {"1": [0], "2": [1, 2]})
    assert not Q.client_counts_match(rules, f, train, "y", {"1": [0], "2": [2]})          # a missing row is noticed
    M = Matcher([*rules, Rule((("a", "0"),), "p", 1)]).match(train)
    f3 = fit([*rules, Rule((("a", "0"),), "p", 1)], train, "y")
    c = Q.composition(f3, M, np.array([0]))
    assert c["conf_has_false_rule_pct"] == 100 and c["conf_left_uncovered_pct"] == 100


def test_professor_split_and_owner_only_votes():
    from experiments.closure_20261223 import teacher_global as G
    train, server = G.split(np.arange(12960), np.random.default_rng(1))
    assert [len(v) for v in train.values()] == [3456] * 3 and len(server) == 2592
    everything = np.concatenate([*train.values(), server])
    assert len(np.unique(everything)) == 12960                                  # nothing missing, nothing repeated
    df = pd.DataFrame({"a": ["0", "0", "0"], "y": ["p", "p", "n"]})
    rule = Rule((("a", "0"),), "p", 1)
    weights, supports, sizes = G.owner_context({"c1": [rule], "c2": []}, df, {"c1": [0, 1], "c2": [2]}, "y")
    assert weights[rule.key] == 2 and len(supports[rule.key]) == 2              # client 2 did not make the rule: no vote
    assert sizes == {"p": 2, "n": 1}


def test_professor_report_numbers_come_from_the_per_seed_file():
    D = DATA.parent / "meeting" / "global_model"
    p, s = pd.read_csv(D / "per_seed.csv"), pd.read_csv(D / "summary.csv")
    assert p.groupby("data_share").seed.nunique().eq(42).all()
    np.testing.assert_allclose(p[["agree_pct", "conflict_pct", "norule_pct"]].sum(axis=1), 100, atol=1e-6)
    m = p.groupby("data_share").mean()
    for c in ("norule_pct", "acc_STANDARD_VOTING_pct", "acc_conflict_wrong_pct"):
        np.testing.assert_allclose(s[f"{c}_mean"], m[c], rtol=1e-4)
    text = (D.parent / "0_GLOBAL_MODEL_REPORT.md").read_text(encoding="utf-8")
    for share, r in m.iterrows():                                               # the data-size table
        row = next(x for x in text.splitlines() if f"{round(12960 * share):,} 筆（" in x and x.startswith("|"))
        assert [x.strip(" *") for x in row.split("|")[2:5]] == [
            f"{r.norule_pct:.2f}%", f"{r.conflict_pct:.1f}%", f"{r.acc_STANDARD_VOTING_pct:.1f}%"]
    full, sd = m.loc[1.0], p[p.data_share == 1].std()
    for name in ("FIRST_MATCH", "SIMPLE_VOTING", "STANDARD_VOTING", "GLOBAL_STRENGTH", "POPULATION_STANDARD",
                 "POPULATION_GLOBAL"):
        label, c = name.replace("_", " ").title(), f"acc_{name}_pct"
        row = next(x for x in text.splitlines() if x.startswith("|") and label in x and "±" in x)
        assert f"{full[c]:.1f} ± {sd[c]:.1f}%" in row


def test_professor_walkthrough_agrees_with_the_official_run_and_the_report():
    D = DATA.parent / "meeting"
    w = json.loads((D / "global_model" / "walkthrough_seed1.json").read_text(encoding="utf-8"))
    p = pd.read_csv(D / "global_model" / "per_seed.csv").query("seed == 1 and data_share == 1").iloc[0]
    g = pd.read_csv(D / "global_model" / "stage_counts.csv")
    n = w["test_rows"]
    assert w["agree"] + w["conflict"] + w["norule"] == n == 2592
    assert w["global_rules"] == p.rules == g.set_index("seed").rules_global[1]
    for name, right in w["conflict_correct"].items():
        np.testing.assert_allclose(100 * (w["agree_correct"] + right) / n, p[f"acc_{name}_pct"])
    assert sum(c["correct"] for c in w["per_class_standard_voting"].values()) == (
        w["agree_correct"] + w["conflict_correct"]["STANDARD_VOTING"])
    text = (D / "0_GLOBAL_MODEL_REPORT.md").read_text(encoding="utf-8")
    for s in w["lem2_long"]["steps"]:
        cells = [s["pair"], *(f"{s[k]:,}" for k in ("block", "overlap_with_goal", "rows_matching_all", "of_them_in_class"))]
        assert "| " + " | ".join(cells) + " |" in text
    for c, v in w["per_class_standard_voting"].items():
        assert f"| {c} | {v['rows']} | {v['correct']} | {100 * v['correct'] / v['rows']:.1f}% | {v['norule']} |" in text
        cells = [f"{w['by_class'][k].get(c, 0):,}" for k in ("client1", "client2", "client3", "server_test")]
        assert f"| {c} | " + " | ".join(cells) + " |" in text
    m = g.mean()
    assert f"| 42 次平均 | {m.rules_client1:.1f} | {m.rules_client2:.1f} | {m.rules_client3:.1f} |" in text
    assert f"{m.duplicates_removed:.1f} | {m.rules_global:.1f} |" in text


def test_professor_pretraining_split_and_choice():
    from experiments.closure_20261223 import teacher_global as G
    from experiments.closure_20261223 import teacher_pretrain as T
    p80, server = G.split(np.arange(12960), np.random.default_rng(3))
    p60, valid = T.inner_split(p80)
    assert [len(v) for v in p60.values()] == [2592] * 3 and len(valid) == len(server) == 2592
    assert len(np.unique(np.concatenate([*p60.values(), valid, server]))) == 12960
    assert T.choose(dict.fromkeys(T.TIE_ORDER, 90.0)) == "SIMPLE_VOTING"
    assert T.choose({**dict.fromkeys(T.TIE_ORDER, 90.0), "POPULATION_GLOBAL": 91.0}) == "POPULATION_GLOBAL"


def test_professor_reduct_and_conflict_origin_on_a_small_table():
    from experiments.closure_20261223 import teacher_pretrain as T
    d = pd.DataFrame({"a": ["0", "0", "1", "1"], "b": ["0", "1", "0", "1"], "y": ["n", "p", "n", "p"]})
    assert T.indispensable(d, ["a", "b"], "y") == {"a": 0, "b": 4}                # b alone decides y: a can go
    one, two = Rule((("a", "0"),), "n", "c1"), Rule((("b", "1"),), "p", "c2")
    split_up = T.conflict_origin({"c1": [one], "c2": [two]}, [one, two], d)
    assert (split_up["conflict_rows"], split_up["conflict_only_after_merging"]) == (1, 1)
    inside = T.conflict_origin({"c1": [one, two]}, [one, two], d)
    assert inside["conflict_already_inside_a_client"] == 1


def test_professor_pretraining_report_matches_its_data():
    D = DATA.parent / "meeting"
    p = pd.read_csv(D / "global_model" / "pretrain_per_seed.csv")
    g = pd.read_csv(D / "global_model" / "per_seed.csv").query("data_share == 1")
    np.testing.assert_allclose(p.test80_fixed, g.acc_STANDARD_VOTING_pct)          # same test rows, same 80% model
    text = (D / "0_GLOBAL_MODEL_REPORT.md").read_text(encoding="utf-8")
    for c in ("FIRST_MATCH", "SIMPLE_VOTING", "STANDARD_VOTING", "GLOBAL_STRENGTH", "POPULATION_STANDARD",
              "POPULATION_GLOBAL"):
        v = p[f"val_{c}"]
        assert f"| {c.replace('_', ' ').title()} | {v[0]:.2f}% | {v.mean():.2f}% | {(p.chosen == c).sum()} |" in text
    for c in ("test60_fixed", "test60_chosen", "test80_chosen", "test80_fixed"):
        assert f"{p[c].mean():.2f} ± {p[c].std():.2f}%" in text
    for a, b in (("test60_chosen", "test60_fixed"), ("test80_chosen", "test80_fixed"), ("test60_chosen", "test80_fixed"),
                 ("test60_fixed", "test80_fixed")):
        d = p[a] - p[b]
        assert f"| −{-d.mean():.2f} | {(d > 0).sum()} 次 | {(d == 0).sum()} 次 | {(d < 0).sum()} 次 |" in text
    main = (D / "0_GLOBAL_MODEL_REPORT.md").read_text(encoding="utf-8")
    r = pd.read_csv(D / "global_model" / "reduct_check.csv").query("training == '80%'")
    first = r[(r.seed == 1) & (r.client == "client1")].iloc[0]
    for a in r.columns[3:]:
        assert r[a].min() > 0 and f"| {a} | {first[a]:,} | {r[a].min():,} |" in main
    o = pd.read_csv(D / "global_model" / "conflict_origin.csv")
    for c in ("conflict_already_inside_a_client", "conflict_only_after_merging"):
        assert f"| {o[c][0]} | {o[c].mean():.1f} | {100 * o[c].sum() / o.conflict_rows.sum():.0f}% |" in main


def test_professor_case_flow_matches_the_report():
    D = DATA.parent / "meeting"
    c = pd.read_csv(D / "global_model" / "case_flow.csv")
    p = pd.read_csv(D / "global_model" / "pretrain_per_seed.csv")
    assert (c.agree + c.conflict + c.norule == c.rows).all()                       # every row is in exactly one case
    assert (c.agree_correct + c.conflict_correct == c.correct).all()               # a row without a rule is never correct
    part = {k: g.reset_index(drop=True) for k, g in c.groupby(["version", "stage"])}
    a, v, b = part["A", "test"], part["B", "validation"], part["B", "test"]
    np.testing.assert_allclose(100 * a.correct / a.rows, p.test80_fixed)
    np.testing.assert_allclose(100 * b.correct / b.rows, p.test80_chosen)
    assert (b.method == p.chosen).all()
    text = (D / "0_GLOBAL_MODEL_REPORT.md").read_text(encoding="utf-8")
    for name, g in (("版本 A 測試", a), ("版本 B 驗證（60% 模型）", v), ("版本 B 測試", b)):
        m = g.mean(numeric_only=True)
        assert (f"| {name} | {m.conflict:.1f} | {m.conflict_correct:.1f} | {m.conflict_wrong:.1f} | "
                f"{100 * m.conflict_correct / m.conflict:.1f}% |") in text
    wrong = [{"規則衝突，投票選錯": g.conflict_wrong.mean(), "答案一致，但是錯的": (g.agree - g.agree_correct).mean(),
              "No-Rule": g.norule.mean()} for g in (a, b)]
    for k in wrong[0]:
        cells = " | ".join(f"{w[k]:.1f} | {100 * w[k] / sum(w.values()):.0f}%" for w in wrong)
        assert f"| {k} | {cells} |" in text
    totals = " | ".join(f"**{sum(w.values()):.1f}** | **100%**" for w in wrong)
    assert f"| **合計** | {totals} |" in text
    n = pd.read_csv(D / "global_model" / "norule_origin.csv")
    assert (n.norule_global == a.norule).all() and (n.norule_one_condition_short == n.norule_global).all()
    assert f"共 {n.norule_global.sum()} 筆" in text
    for k in (1, 2, 3):
        m = n[f"norule_client{k}_rules_only"]
        assert (n.norule_global <= m).all() and f"| 只用 Client {k} 的規則 | {m.mean():.1f} | {m.mean() / 25.92:.2f}% |" in text
