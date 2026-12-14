import numpy as np
import pandas as pd
import pytest

from phase3.v5_milp import solve
from roughset.reduct import select_minimum_reduct


@pytest.mark.parametrize("seed", range(30))
def test_milp_matches_exhaustive_complete_set(seed):
    rng = np.random.default_rng(seed)
    data = pd.DataFrame(rng.integers(0, 3, (10, 5)), columns=["d", "b", "c", "a", "y"])
    features = ["d", "b", "c", "a"]
    expected = select_minimum_reduct(data, features, "y")
    result = solve(data, features, "y", timeout_seconds=10)
    assert result["state"] == "REDUCT_COMPLETE_EXPERIMENTAL"
    assert tuple(result["solutions"]) == expected.candidate_reducts
    assert result["minimum_size"] == expected.minimum_reduct_size
    assert result["candidate_count"] == expected.candidate_count


def test_solution_limit_is_partial():
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    result = solve(frame, ["a", "b"], "y", max_solutions=1)
    assert result["state"] == "REDUCT_ENUMERATION_PARTIAL"
    assert not result["enumeration_complete"]


def test_over_54_features_with_known_complete_solution_set():
    columns = {f"x{i:02d}": [0, 0, 1, 1] for i in range(55)}
    frame = pd.DataFrame({**columns, "y": [0, 0, 1, 1]})
    result = solve(frame, list(columns), "y", timeout_seconds=30)
    assert result["state"] == "REDUCT_COMPLETE_EXPERIMENTAL"
    assert result["candidate_count"] == 55
    assert result["solutions"] == [(name,) for name in columns]


@pytest.mark.parametrize("frame,features", [
    (pd.DataFrame({"a": [None, None, "x", "x"], "y": [0, 1, 1, 1]}), ["a"]),
    (pd.DataFrame({"a": [0, 0, 1], "b": [1, 1, 0], "y": [0, 1, 1]}), ["a", "b"]),
    (pd.DataFrame({"y": [0, 1, 0]}), []),
    (pd.DataFrame({"a": [0, 1, 2], "y": [1, 1, 1]}), ["a"]),
])
def test_edge_cases_preserve_complete_set(frame, features):
    result = solve(frame, features, "y")
    expected = select_minimum_reduct(frame, features, "y")
    assert result["state"] == "REDUCT_COMPLETE_EXPERIMENTAL"
    assert tuple(result["solutions"]) == expected.candidate_reducts
    assert result["selected_reduct"] == expected.selected_reduct
