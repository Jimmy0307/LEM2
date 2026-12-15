import pandas as pd

from phase3.v5_persistent_exact import search
from phase3.v5_verify_persistent import verify

CONTEXT = {"dataset_fingerprint": "fixture", "training_scope": "central", "row_identity": "ordered",
           "discretization": "fixed", "scientific_parameters": {"mode": "exact"}}


def test_full_set_verified_independently_and_limit_is_partial(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "red.db"
    search(frame, ["a", "b"], "y", path, CONTEXT)
    report = verify(frame, ["a", "b"], "y", path, CONTEXT)
    assert report["status"] == "PASS_COMPLETE_SET" and report["checked_candidates"] == 2
    assert verify(frame, ["a", "b"], "y", path, CONTEXT, max_candidates=1)["status"] == "VERIFY_LIMIT"
    high = verify(frame, ["a", "b"], "y", path, CONTEXT, exhaustive_width=1)
    assert high["status"] == "CANDIDATES_VALID_COMPLETENESS_NOT_INDEPENDENTLY_REPROVEN"


def test_incomplete_search_is_not_verified(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    path = tmp_path / "red.db"
    search(frame, ["a", "b"], "y", path, CONTEXT, max_evaluations=2)
    assert verify(frame, ["a", "b"], "y", path, CONTEXT)["status"] == "INCOMPLETE"
