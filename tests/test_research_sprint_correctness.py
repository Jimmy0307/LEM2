"""Low-cost invariance checks for the 2026-11-30 research sprint."""
from __future__ import annotations

from itertools import permutations

import numpy as np
import pandas as pd

from fedrs.discretize import apply_cuts, condition_columns, fit_equal_width
from fedrs.induce import beta_positive_mask, induce_federation, union_rules
from fedrs.partition import original_partition
from fedrs.predict import (
    POLICIES,
    build_context,
    candidate_profile,
    match_matrix,
    resolve,
    resolve_scalable,
)
from roughset.evaluation import (
    fit_rule_support_sets,
    majority_class,
    predict_with_policy,
)
from roughset.pipeline import induce_lem2_on_reduct
from roughset.reduct import select_minimum_reduct


def _balanced_data(n_per_value: int = 12) -> pd.DataFrame:
    rows = []
    for i in range(n_per_value):
        for x in (0, 1):
            rows.append({"x": float(x), "z": float((i + x) % 4), "label": "A" if x == 0 else "B"})
    frame = pd.DataFrame(rows)
    frame["__row_id__"] = np.arange(len(frame), dtype=int)
    return frame


def _fit_one(raw: pd.DataFrame, clients: dict[str, pd.DataFrame]):
    target = "label"
    features = ["x", "z"]
    continuous = ["x", "z"]
    cut = fit_equal_width(clients, continuous, target, 3)
    discretized = {name: apply_cuts(frame, cut, target, ()) for name, frame in clients.items()}
    pooled = pd.concat(list(discretized.values()), ignore_index=True)
    cond = condition_columns(features, continuous)
    reduct = select_minimum_reduct(pooled, cond, target).selected_reduct
    rules = tuple(induce_lem2_on_reduct(pooled, reduct, target, source="central"))
    default = majority_class(pooled, target)
    ctx = build_context(rules, pooled, target, default)
    return cut, discretized, pooled, reduct, rules, ctx


def test_b01_centralized_equals_federated_one_client():
    train = _balanced_data()
    central = _fit_one(train, {"central": train})
    one_client = _fit_one(train, {"client_0": train.copy()})

    assert central[0].cuts == one_client[0].cuts
    assert central[3] == one_client[3]
    assert [r.key for r in central[4]] == [r.key for r in one_client[4]]
    probe = central[2][["x_bin", "z_bin"]].copy()
    for policy in POLICIES:
        assert resolve(match_matrix(probe, central[4]), central[5], policy).tolist() == resolve(
            match_matrix(probe, one_client[4]), one_client[5], policy
        ).tolist()


def test_b02_iid_partition_recombine_restores_centralized_training_rows():
    train = _balanced_data()
    clients = original_partition(train, "label", n_clients=3, seed=17, regime="IID")
    client_ids = [set(frame["__row_id__"].astype(int)) for frame in clients.values()]
    assert all(not (client_ids[i] & client_ids[j]) for i in range(3) for j in range(i + 1, 3))
    assert set.union(*client_ids) == set(train["__row_id__"].astype(int))

    recombined = pd.concat(list(clients.values()), ignore_index=True).sort_values("__row_id__")
    recombined = recombined.reset_index(drop=True)
    assert recombined["__row_id__"].tolist() == train["__row_id__"].tolist()
    central = _fit_one(train, {"central": train})
    restored = _fit_one(recombined, {"central": recombined})
    assert central[3] == restored[3]
    assert [r.key for r in central[4]] == [r.key for r in restored[4]]


def test_b03_equal_width_discretization_parity_for_same_training_rows():
    train = _balanced_data()
    split = original_partition(train, "label", n_clients=3, seed=29, regime="IID")
    central_cut = fit_equal_width({"central": train}, ["x", "z"], "label", 3)
    iid_cut = fit_equal_width(split, ["x", "z"], "label", 3)
    assert central_cut.cuts == iid_cut.cuts
    for feature in ("x", "z"):
        assert np.isclose(train[feature].min(), pd.concat(list(split.values()))[feature].min())
        assert np.isclose(train[feature].max(), pd.concat(list(split.values()))[feature].max())
    central_bins = apply_cuts(train, central_cut, "label", ())
    iid_bins = apply_cuts(train, iid_cut, "label", ())
    for feature in ("x_bin", "z_bin"):
        assert central_bins[feature].tolist() == iid_bins[feature].tolist()


def test_b05_reference_vectorized_and_scalable_predictors_match_all_policies():
    c0 = pd.DataFrame({"x": ["0"] * 8 + ["1"] * 8, "label": ["A"] * 8 + ["B"] * 8})
    c1 = pd.DataFrame({"x": ["0"] * 8 + ["1"] * 8, "label": ["C"] * 8 + ["B"] * 8})
    c2 = pd.DataFrame({"x": ["0"] * 8 + ["1"] * 8, "label": ["A"] * 8 + ["B"] * 8})
    clients = {"c0": c0, "c1": c1, "c2": c2}
    local = induce_federation(clients, ["x"], "label")
    rules, _ = union_rules(local)
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    supports, sizes = fit_rule_support_sets(pooled, rules, "label")
    weights = {rule.key: float(len(supports.get(rule.key, set()))) for rule in rules}
    default = "A"
    ctx = build_context(rules, pooled, "label", default)
    probe = pd.DataFrame({"x": ["0", "1", "2"]})
    matrix = match_matrix(probe, rules)

    for policy in POLICIES:
        ref = [predict_with_policy(row, rules, default, policy, weights, supports, sizes)[0]
               for _, row in probe.iterrows()]
        assert resolve(matrix, ctx, policy).tolist() == [str(value) for value in ref]
        assert resolve_scalable(matrix, ctx, policy).tolist() == [str(value) for value in ref]


def test_b06_client_permutations_only_first_match_depends_on_order():
    a = pd.DataFrame({"x": ["0"] * 8 + ["1"] * 8, "label": ["A"] * 8 + ["B"] * 8})
    b = pd.DataFrame({"x": ["0"] * 8 + ["1"] * 8, "label": ["C"] * 8 + ["B"] * 8})
    c = a.copy()
    clients = {"a": a, "b": b, "c": c}
    local = induce_federation(clients, ["x"], "label")
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    probe = pd.DataFrame({"x": ["0", "1", "unknown"]})
    predictions: dict[str, list[list[str]]] = {policy: [] for policy in POLICIES}

    for order in permutations(clients):
        ordered_models = {name: local[name] for name in order}
        rules, _ = union_rules(ordered_models)
        ctx = build_context(rules, pooled, "label", "A")
        matrix = match_matrix(probe, rules)
        for policy in POLICIES:
            predictions[policy].append(resolve(matrix, ctx, policy).tolist())

    assert len({tuple(x) for x in predictions["FIRST_MATCH"]}) > 1
    for policy in set(POLICIES) - {"FIRST_MATCH"}:
        assert len({tuple(x) for x in predictions[policy]}) == 1, policy


def test_b07_global_positive_region_is_subset_of_pooled_local_positive_regions():
    c0 = pd.DataFrame({"f": ["0"] * 4 + ["1"] * 2, "label": ["A"] * 4 + ["B"] * 2})
    c1 = pd.DataFrame({"f": ["0"] + ["1"] * 3, "label": ["C"] + ["B"] * 3})
    c0["__row_id__"] = np.arange(len(c0), dtype=int)
    c1["__row_id__"] = np.arange(len(c1), dtype=int) + len(c0)
    clients = {"c0": c0, "c1": c1}
    local_masks = {name: beta_positive_mask(frame, ["f"], "label", 1.0)
                   for name, frame in clients.items()}
    local_pos = sum(int(mask.sum()) for mask in local_masks.values())
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    global_mask = beta_positive_mask(pooled, ["f"], "label", 1.0)
    global_pos = int(global_mask.sum())
    local_pos_ids = set()
    for name, frame in clients.items():
        local_pos_ids.update(frame.loc[local_masks[name], "__row_id__"].astype(int))
    global_pos_ids = set(pooled.loc[global_mask, "__row_id__"].astype(int))
    assert local_pos == len(pooled)
    assert global_pos == 5
    assert global_pos <= local_pos
    assert global_pos_ids <= local_pos_ids
    local_only_positive = local_pos - global_pos
    global_boundary_to_local_positive = local_only_positive
    assert local_only_positive == 5
    assert global_boundary_to_local_positive == 5

    local_models = induce_federation(clients, ["f"], "label")
    federated_rules, _ = union_rules(local_models)
    central_model = induce_federation({"central": pooled}, ["f"], "label")["central"]
    central_rules = central_model.rules
    probe = pd.DataFrame({"f": ["0", "1", "2"]})

    def profile(rules):
        ctx = build_context(rules, pooled, "label", "B")
        return candidate_profile(match_matrix(probe, rules), ctx, ["A", "B", "C"])

    fed_profile = profile(federated_rules)
    central_profile = profile(central_rules)
    assert fed_profile["multi"].tolist() == [True, False, False]
    assert fed_profile["no_hit"].tolist() == [False, False, True]
    assert central_profile["multi"].tolist() == [False, False, False]
    assert central_profile["no_hit"].tolist() == [True, False, True]
    assert np.isclose((~fed_profile["no_hit"]).mean(), 2 / 3)
    assert np.isclose(fed_profile["multi"].mean(), 1 / 3)
    assert np.isclose((~central_profile["no_hit"]).mean(), 1 / 3)
