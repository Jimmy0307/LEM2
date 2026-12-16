import json
import sqlite3
import subprocess
import sys
import time

import numpy as np
import pandas as pd
import pytest

from phase3.v5_persistent_exact import iter_solutions, search
from roughset.reduct import select_minimum_reduct

CONTEXT = {"dataset_fingerprint": "fixture", "training_scope": "central", "row_identity": "row-order-1",
           "discretization": "already-discrete", "scientific_parameters": {"mode": "exact"}}


@pytest.mark.parametrize("seed", range(30))
def test_incremental_resume_equals_complete_exhaustive_reference(tmp_path, seed):
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(rng.integers(0, 3, (10, 5)), columns=["d", "b", "c", "a", "y"])
    features = ["d", "b", "c", "a"]
    expected = select_minimum_reduct(frame, features, "y")
    path = tmp_path / "red.db"
    result = search(frame, features, "y", path, CONTEXT, max_evaluations=1, batch_size=1)
    while not result["enumeration_complete"]:
        assert result["candidate_count"] is None
        result = search(frame, features, "y", path, CONTEXT, resume=True, max_evaluations=2, batch_size=2)
    assert result["candidate_count"] == expected.candidate_count
    assert tuple(result["selected_reduct"]) == expected.selected_reduct
    assert tuple(sorted(iter_solutions(path))) == expected.candidate_reducts


def test_partial_optimal_and_distinct_identity_refused(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "red.db"
    result = search(frame, ["b", "a"], "y", path, CONTEXT, max_evaluations=2)
    assert result["state"] == "REDUCT_ENUMERATION_PARTIAL" and result["optimality_proven"]
    assert result["candidate_count"] is None and result["known_solutions"] == 1
    with pytest.raises(ValueError, match="incomplete"):
        list(iter_solutions(path))
    with pytest.raises(ValueError, match="identity mismatch"):
        search(frame, ["b", "a"], "y", path, dict(CONTEXT, training_scope="client"), resume=True)
    result = search(frame, ["b", "a"], "y", path, CONTEXT, resume=True)
    assert result["candidate_count"] == 2
    assert result["selected_reduct"] == ["a"]


def test_solution_tampering_is_refused(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "y": [0, 1]})
    path = tmp_path / "red.db"
    search(frame, ["a"], "y", path, CONTEXT)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE solutions SET solution=?", (json.dumps(["not_a"]),))
    with pytest.raises(ValueError, match="digest mismatch"):
        search(frame, ["a"], "y", path, CONTEXT, resume=True)
    with pytest.raises(ValueError, match="integrity mismatch"):
        list(iter_solutions(path))


def test_skipped_frontier_is_refused(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "frontier.db"
    search(frame, ["a", "b"], "y", path, CONTEXT, max_evaluations=1)
    with sqlite3.connect(path) as conn:
        state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
        state["next"] = [1]
        conn.execute("UPDATE metadata SET value=? WHERE key='state'", (json.dumps(state),))
    with pytest.raises(ValueError, match="frontier count mismatch"):
        search(frame, ["a", "b"], "y", path, CONTEXT, resume=True)


def test_corrupted_lexicographic_selection_is_refused(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "selected.db"
    search(frame, ["a", "b"], "y", path, CONTEXT)
    with sqlite3.connect(path) as conn:
        state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
        state["selected"] = ["b"]
        conn.execute("UPDATE metadata SET value=? WHERE key='state'", (json.dumps(state),))
    with pytest.raises(ValueError, match="lexicographically first"):
        search(frame, ["a", "b"], "y", path, CONTEXT, resume=True)


def test_high_dimension_and_empty_reduct(tmp_path):
    features = [f"x{i:02}" for i in range(55)]
    frame = pd.DataFrame({**{f: [0, 1] for f in features}, "y": [0, 1]})
    path = tmp_path / "wide.db"
    result = search(frame, features, "y", path, CONTEXT, max_evaluations=11)
    while not result["enumeration_complete"]:
        result = search(frame, features, "y", path, CONTEXT, resume=True, max_evaluations=11)
    assert result["candidate_count"] == 55 and result["minimum_size"] == 1
    assert len(list(iter_solutions(path))) == 55
    single_class = pd.DataFrame({"a": [0, 1], "y": [1, 1]})
    empty = search(single_class, ["a"], "y", tmp_path / "empty.db", CONTEXT)
    assert empty["selected_reduct"] == [] and empty["candidate_count"] == 1


def test_interrupted_transaction_replays_without_loss(tmp_path, monkeypatch):
    import phase3.v5_persistent_exact as backend
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "red.db"
    first = search(frame, ["a", "b"], "y", path, CONTEXT, max_evaluations=2, batch_size=1)
    assert first["known_solutions"] == 1
    original = backend._solution_digest
    def interrupted(conn):
        raise RuntimeError("injected failure before transaction commit")
    monkeypatch.setattr(backend, "_solution_digest", interrupted)
    with pytest.raises(RuntimeError, match="injected failure"):
        search(frame, ["a", "b"], "y", path, CONTEXT, resume=True, batch_size=1)
    monkeypatch.setattr(backend, "_solution_digest", original)
    result = search(frame, ["a", "b"], "y", path, CONTEXT, resume=True)
    assert result["candidate_count"] == 2
    assert sorted(iter_solutions(path)) == [("a",), ("b",)]


def test_failed_initial_publish_leaves_no_checkpoint(tmp_path, monkeypatch):
    import phase3.v5_persistent_exact as backend
    frame = pd.DataFrame({"a": [0, 1], "y": [0, 1]})
    path = tmp_path / "red.db"
    original = backend.os.link
    def interrupted(*args):
        raise OSError("injected publish failure")
    monkeypatch.setattr(backend.os, "link", interrupted)
    with pytest.raises(OSError, match="publish failure"):
        search(frame, ["a"], "y", path, CONTEXT)
    assert not path.exists()
    monkeypatch.setattr(backend.os, "link", original)
    assert search(frame, ["a"], "y", path, CONTEXT)["enumeration_complete"]


def test_killed_process_recovers_committed_frontier(tmp_path):
    frame = pd.DataFrame({"a": [0, 0, 1, 1], "b": [0, 1, 0, 1], "y": [0, 1, 1, 0]})
    path = tmp_path / "killed.db"
    script = tmp_path / "child.py"
    script.write_text("""
import json, sys, time
import pandas as pd
from phase3 import v5_persistent_exact as p
original = p.PosOracle.pos
def slow(self, attrs):
    time.sleep(0.05)
    return original(self, attrs)
p.PosOracle.pos = slow
frame = pd.DataFrame({'a':[0,0,1,1], 'b':[0,1,0,1], 'y':[0,1,1,0]})
p.search(frame, ['a','b'], 'y', sys.argv[1], json.loads(sys.argv[2]), batch_size=1)
""", encoding="utf-8")
    child = subprocess.Popen([sys.executable, "-c", script.read_text(encoding="utf-8"), str(path), json.dumps(CONTEXT)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 15
        initialized = False
        while time.monotonic() < deadline and child.poll() is None:
            if path.exists():
                try:
                    with sqlite3.connect(path, timeout=0.1) as conn:
                        initialized = conn.execute("SELECT COUNT(*) FROM metadata").fetchone()[0] == 4
                except sqlite3.Error:
                    pass
            if initialized:
                break
            time.sleep(0.05)
        assert initialized, child.stderr.read().decode() if child.poll() is not None else "not initialized"
        child.kill()
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
    result = search(frame, ["a", "b"], "y", path, CONTEXT, resume=True, batch_size=1)
    assert result["enumeration_complete"]
    assert tuple(iter_solutions(path)) == select_minimum_reduct(frame, ["a", "b"], "y").candidate_reducts
