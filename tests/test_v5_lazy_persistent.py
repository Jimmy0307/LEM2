import numpy as np
import pandas as pd
import pytest
import sqlite3

from phase3.v5_lazy_persistent import search
from phase3.v5_persistent_exact import iter_solutions
from roughset.reduct import select_minimum_reduct

CONTEXT = {"dataset_fingerprint": "fixture", "training_scope": "central", "row_identity": "ordered",
           "discretization": "fixed", "scientific_parameters": {"mode": "exact"}}


@pytest.mark.parametrize("seed", range(80))
def test_lazy_frontier_matches_frozen_exhaustive(seed, tmp_path):
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(rng.integers(0, 3, (12, 6)), columns=["e", "d", "b", "c", "a", "y"])
    features = ["e", "d", "b", "c", "a"]
    expected = select_minimum_reduct(frame, features, "y")
    path = tmp_path / "search.sqlite"
    result = search(frame, features, "y", path, CONTEXT, max_nodes=2, batch_size=1)
    while not result["enumeration_complete"]:
        assert result["candidate_count"] is None and not result["optimality_proven"]
        result = search(frame, features, "y", path, CONTEXT, resume=True, max_nodes=3, batch_size=2)
    assert result["minimum_size"] == expected.minimum_reduct_size
    assert result["candidate_count"] == expected.candidate_count
    assert tuple(result["selected_reduct"]) == expected.selected_reduct
    assert tuple(sorted(iter_solutions(path))) == expected.candidate_reducts


def test_wide_known_complete_solution_set_and_empty_reduct(tmp_path):
    features = [f"x{i:02d}" for i in range(55)]
    frame = pd.DataFrame({**{x: [0, 1] for x in features}, "y": [0, 1]})
    path = tmp_path / "wide.sqlite"
    result = search(frame, features, "y", path, CONTEXT, max_nodes=4)
    while not result["enumeration_complete"]:
        result = search(frame, features, "y", path, CONTEXT, resume=True, max_nodes=7)
    assert result["candidate_count"] == 55 and result["minimum_size"] == 1
    assert sorted(iter_solutions(path)) == [(x,) for x in features]
    empty = pd.DataFrame({"a": [0, 1], "y": [1, 1]})
    r = search(empty, ["a"], "y", tmp_path / "empty.sqlite", CONTEXT)
    assert r["selected_reduct"] == [] and r["candidate_count"] == 1


def test_scope_change_and_incomplete_enumeration_fail_closed(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "partial.sqlite"
    r = search(frame, ["a", "b"], "y", path, CONTEXT, max_nodes=1)
    assert not r["enumeration_complete"] and r["candidate_count"] is None
    with pytest.raises(ValueError, match="incomplete"):
        list(iter_solutions(path))
    with pytest.raises(ValueError, match="identity mismatch"):
        search(frame, ["a", "b"], "y", path, dict(CONTEXT, training_scope="client"), resume=True)


@pytest.mark.parametrize("frame,features", [
    (pd.DataFrame({"a": [None, None, "x", "x"], "y": [0, 1, 1, 1]}), ["a"]),
    (pd.DataFrame({"a": [0, 0, 1], "b": [1, 1, 0], "y": [0, 1, 1]}), ["a", "b"]),
    (pd.DataFrame({"y": [0, 1, 0]}), []),
    (pd.DataFrame({"a": [0, 1, 2], "y": [1, 1, 1]}), ["a"]),
])
def test_edge_tables_match_frozen(frame, features, tmp_path):
    result = search(frame, features, "y", tmp_path / "edge.sqlite", CONTEXT)
    expected = select_minimum_reduct(frame, features, "y")
    assert result["enumeration_complete"]
    assert tuple(sorted(iter_solutions(tmp_path / "edge.sqlite"))) == expected.candidate_reducts


def test_frontier_tampering_is_detected(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "frontier.sqlite"
    search(frame, ["a", "b"], "y", path, CONTEXT, max_nodes=1)
    with sqlite3.connect(path) as conn:
        conn.execute("DELETE FROM frontier WHERE id=(SELECT MIN(id) FROM frontier)")
    with pytest.raises(ValueError, match="inconsistent checkpoint state"):
        search(frame, ["a", "b"], "y", path, CONTEXT, resume=True)
