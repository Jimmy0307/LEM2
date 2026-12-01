import itertools

import pandas as pd
import pytest

from experiments.closure_20261130.selection import (POLICIES, TIE_ORDERS, SelectionContract, select,
                                                    select_frame)


def scores(**kw):
    base = {p: 50.0 for p in POLICIES}
    base.update(kw)
    return base


def test_unique_winner():
    r = select(scores(GLOBAL_STRENGTH=60.0), SelectionContract())
    assert r.selected == "GLOBAL_STRENGTH" and r.unique_winner and not r.all_six_tied and r.co_best == ("GLOBAL_STRENGTH",)


@pytest.mark.parametrize("order", list(TIE_ORDERS))
def test_all_tied_uses_order(order):
    r = select(scores(), SelectionContract(tie_order=order))
    assert r.all_six_tied and r.selected == TIE_ORDERS[order][0] and len(r.co_best) == 6


def test_partial_tie_order_dependence():
    s = scores(FIRST_MATCH=70.0, STANDARD_VOTING=70.0)
    assert select(s, SelectionContract(tie_order="PROJECT_POLICY_ORDER")).selected == "STANDARD_VOTING"
    assert select(s, SelectionContract(tie_order="VALIDATION_FIRST_STV_FIRST")).selected == "STANDARD_VOTING"
    assert select(s, SelectionContract(tie_order="PREDICT_DECLARATION_ORDER")).selected == "FIRST_MATCH"
    assert set(select(s, SelectionContract()).co_best) == {"FIRST_MATCH", "STANDARD_VOTING"}


def test_tolerance_is_exact_for_count_ratios():
    n = 37
    s = scores(SIMPLE_VOTING=100 * 20 / n, GLOBAL_STRENGTH=100 * 21 / n)
    assert select(s, SelectionContract()).co_best == ("GLOBAL_STRENGTH",)


def test_contract_validation():
    with pytest.raises(ValueError):
        SelectionContract(metric="test_accuracy")
    with pytest.raises(ValueError):
        SelectionContract(tie_order="BEST_ON_TEST")
    with pytest.raises(ValueError):
        select({"FIRST_MATCH": 1.0}, SelectionContract())


def test_orders_match_source_code():
    from fedrs.experiment import POLICY_ORDER
    from fedrs.predict import POLICIES as DECL
    assert tuple(POLICY_ORDER) == TIE_ORDERS["PROJECT_POLICY_ORDER"]
    assert tuple(DECL) == TIE_ORDERS["PREDICT_DECLARATION_ORDER"]
    assert sorted(TIE_ORDERS["VALIDATION_FIRST_STV_FIRST"]) == sorted(POLICIES)


def frame():
    rows = []
    for m, pol in itertools.product(range(3), POLICIES):
        acc = {0: 50.0, 1: 60.0 if pol == "POPULATION_GLOBAL" else 50.0, 2: 55.0 if pol in ("FIRST_MATCH", "GLOBAL_STRENGTH") else 40.0}[m]
        rows.append({"model": m, "selection_policy": pol, "split": "val", "accuracy_pct": acc, "balanced_accuracy_pct": 100 - acc})
    return pd.DataFrame(rows)


def test_select_frame_matches_scalar():
    df = frame()
    for order in TIE_ORDERS:
        for metric in ("accuracy_pct", "balanced_accuracy_pct"):
            c = SelectionContract(metric=metric, tie_order=order)
            got = select_frame(df, c, ["model"]).set_index("model")
            for m, g in df.groupby("model"):
                r = select(dict(zip(g.selection_policy, g[metric])), c)
                assert got.loc[m, "selected"] == r.selected
                assert got.loc[m, "co_best"] == "|".join(r.co_best)
                assert got.loc[m, "n_co_best"] == len(r.co_best)


def test_select_frame_rejects_test_rows():
    df = frame().assign(split="test")
    with pytest.raises(ValueError):
        select_frame(df, SelectionContract(), ["model"])


def test_select_frame_rejects_missing_policy():
    df = frame()
    with pytest.raises(ValueError):
        select_frame(df[df.selection_policy != "FIRST_MATCH"], SelectionContract(), ["model"])
