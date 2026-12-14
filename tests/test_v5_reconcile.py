from phase3.v5_reconcile import reconcile
from phase3.v5_reduct_only import plan_jobs


def test_selected_scopes_do_not_prove_complete_enumeration():
    jobs = plan_jobs([{"dataset": "O3:A", "rows": "20", "features": "3"}], ["O3:A"], [1], ["80_20"],
                     ["SOURCE"], ["F2"], ["C1", "F2", "F3"])
    src = "/read/checkpoints/O3__A/arms/seed01__80_20__SOURCE__F2__F2.json"
    rows = [{"source": src, "arm": "F2", "scope": f"Client_{i}",
             "classification": "SELECTED_ONLY_UNVERIFIED"} for i in range(1, 4)]
    out = {r["control"]: r for r in reconcile({"jobs": jobs}, rows)}
    assert out["F2"]["evidence_status"] == "SELECTED_ONLY_ALL_SCOPES_UNVERIFIED"
    assert out["F2"]["candidate_set_complete"] is False
    assert out["C1"]["evidence_status"] == "NO_ARM_CHECKPOINT"
    partial = reconcile({"jobs": jobs}, rows[:2])
    assert next(r for r in partial if r["control"] == "F2")["evidence_status"] == "SELECTED_ONLY_PARTIAL_SCOPES"


def test_failed_arm_is_not_inferred_from_timeout():
    jobs = plan_jobs([{"dataset": "O3:A", "rows": "20", "features": "3"}], ["O3:A"], [1], ["80_20"],
                     ["SOURCE"], ["F2"], ["C1"])
    row = {"source": "/read/checkpoints/O3__A/arms/seed01__80_20__SOURCE__F2__C1.json", "arm": "C1",
           "scope": "", "classification": "NO_RECOVERABLE_REDUCT"}
    assert reconcile({"jobs": jobs}, [row])[0]["evidence_status"] == "ARM_NO_RECOVERABLE_REDUCT"
