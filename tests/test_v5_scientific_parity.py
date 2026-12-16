import numpy as np
import pandas as pd
import pytest

from fedrs.metrics import scores
from fedrs.predict import POLICIES, build_context, candidate_profile, match_matrix, resolve_scalable
from phase3.v5_lem2 import induce_lem2_on_reduct as candidate
from phase3.v5_persistent_exact import iter_solutions, search
from roughset.pipeline import induce_lem2_on_reduct as frozen
from roughset.reduct import select_minimum_reduct
from v4.shadow import canonical


@pytest.mark.parametrize("seed", range(12))
def test_complete_reduct_rules_support_predictions_and_metrics(tmp_path, seed):
    rng = np.random.default_rng(seed)
    values = rng.integers(0, 3, (48, 4))
    frame = pd.DataFrame(values, columns=["a", "b", "c", "d"]).astype(str)
    frame["y"] = ((values[:, 0] + values[:, 1]) % 3).astype(str)
    train, test = frame.iloc[:36].copy(), frame.iloc[36:].copy()
    features = ["d", "b", "a", "c"]
    context = {"dataset_fingerprint": f"synthetic-{seed}", "training_scope": {"control": "C1", "scope": "central"},
               "row_identity": f"train-order-{seed}", "discretization": "already-discrete",
               "scientific_parameters": {"mode": "all-minimum"}}
    path = tmp_path / f"red-{seed}.sqlite"
    outcome = search(train, features, "y", path, context)
    expected = select_minimum_reduct(train, features, "y")
    assert outcome["enumeration_complete"]
    assert tuple(sorted(iter_solutions(path))) == expected.candidate_reducts
    assert tuple(outcome["selected_reduct"]) == expected.selected_reduct
    baseline = frozen(train, list(expected.selected_reduct), "y", source="central")
    actual = candidate(train, list(outcome["selected_reduct"]), "y", source="central")
    assert canonical(actual) == canonical(baseline)
    left, right = build_context(baseline, train, "y", "0"), build_context(actual, train, "y", "0")
    np.testing.assert_array_equal(left.support, right.support)
    np.testing.assert_array_equal(left.weights, right.weights)
    m0, m1 = match_matrix(test, baseline), match_matrix(test, actual)
    np.testing.assert_array_equal(m0, m1)
    p0, p1 = candidate_profile(m0, left, test["y"]), candidate_profile(m1, right, test["y"])
    for key in p0:
        np.testing.assert_array_equal(p0[key], p1[key])
    for policy in POLICIES:
        y0, y1 = resolve_scalable(m0, left, policy), resolve_scalable(m1, right, policy)
        np.testing.assert_array_equal(y0, y1)
        assert scores(test["y"], y0) == scores(test["y"], y1)
