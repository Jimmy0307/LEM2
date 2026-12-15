import pandas as pd
import pytest

from phase3.v5_safe_dedup import group_inputs


def rec(job, *, control="F2", scope="client1", values=(0, 1), row_identity="ordered"):
    return {"job_id": job, "frame": pd.DataFrame({"a": values, "y": [0, 1]}), "features": ["a"], "target": "y",
            "context": {"dataset_fingerprint": "dataset", "training_scope": {"control": control, "scope": scope},
                        "row_identity": row_identity, "discretization": {"method": "fixed"},
                        "scientific_parameters": {"mode": "all-minimum"}}}


def test_identical_inputs_only_same_scope_and_context():
    records = [rec("a"), rec("b"), rec("other_client", scope="client2"), rec("other_rows", row_identity="other"),
               rec("different_values", values=(1, 0)), rec("f3a", control="F3"), rec("f3b", control="F3")]
    assert group_inputs(records) == [["a", "b"], ["other_client"], ["other_rows"], ["different_values"], ["f3a"], ["f3b"]]


def test_retention_budget_is_fail_closed_and_ids_unique():
    assert group_inputs([rec("a"), rec("b")], max_retained_bytes=0) == [["a"], ["b"]]
    with pytest.raises(ValueError, match="unique"):
        group_inputs([rec("a"), rec("a")])


def test_hash_collision_cannot_merge_different_tables(monkeypatch):
    import phase3.v5_safe_dedup as module
    monkeypatch.setattr(module, "_identity", lambda *args: {"forced_collision": True})
    assert module.group_inputs([rec("a"), rec("b", values=(1, 0))]) == [["a"], ["b"]]
    assert module.group_inputs([rec("a"), rec("b", scope="client2")]) == [["a"], ["b"]]
