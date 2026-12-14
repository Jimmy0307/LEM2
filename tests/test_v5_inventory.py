import json

from phase3.v5_inventory import inspect


def test_v3_selected_is_not_complete(tmp_path):
    path = tmp_path / "arm.json"
    path.write_text(json.dumps({"arm": "C1", "ident": {"execution_version": "v3"}, "entry": {
        "status": "OK", "reducts": {"central": {"reduct": ["a"], "candidates": 2}}}}))
    row = inspect(path)[0]
    assert row["classification"] == "SELECTED_ONLY_UNVERIFIED"
    assert row["reported_candidate_count"] == 2
    assert row["candidate_set_complete"] is False


def test_timeout_and_f1_do_not_infer_local_or_complete_results(tmp_path):
    path = tmp_path / "arm.json"
    path.write_text(json.dumps({"arm": "F2", "entry": {"status": "TIMEOUT>3600"}}))
    assert inspect(path)[0]["classification"] == "NO_RECOVERABLE_REDUCT"
    path.write_text(json.dumps({"arm": "F1", "entry": {"status": "OK", "global_reduct": ["b"],
                    "reducts": {"client": {"reduct": ["b"], "candidates": 1}}}}))
    row = inspect(path)[0]
    assert row["scope"] == "GLOBAL"
    assert row["reported_candidate_count"] is None


def test_corrupt_and_nonexact_are_distinct(tmp_path):
    path = tmp_path / "arm.json"
    path.write_text("")
    assert inspect(path)[0]["classification"] == "UNREADABLE_OR_UNRECOGNIZED"
    path.write_text(json.dumps({"arm": "C1G", "entry": {"status": "OK"}}))
    assert inspect(path) == []
