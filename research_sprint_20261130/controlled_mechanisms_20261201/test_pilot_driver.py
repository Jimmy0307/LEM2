"""Pure metadata regressions for the controlled mechanism pilot driver."""

from __future__ import annotations

import runpy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


DRIVER_PATH = Path(__file__).with_name("PILOT_DRIVER.py")
DRIVER = runpy.run_path(str(DRIVER_PATH))


def test_exact_reduct_descriptor_distinguishes_candidates_and_local_use() -> None:
    fields = DRIVER["feature_usage_fields"](
        candidate_attributes=("a", "b", "c", "d"),
        global_attributes=("a", "c"),
        local_attributes={"Client_1": ("a",), "Client_2": ("b", "c"), "Client_3": ("c",)},
        scenario="FED_IID",
        reduct_mode="R2_LOCAL_EXACT_REDUCT",
    )

    assert fields["Feature_Set"] == "a;b;c;d"
    assert fields["Feature_Count"] == 4
    assert fields["Used_Feature_Set"] == "CLIENT_SPECIFIC_LOCAL_REDUCTS"
    assert fields["Used_Feature_Count"] == 4 / 3
    assert fields["Feature_Count_Semantics"] == "CANDIDATE_SPACE_COUNT"
    assert fields["Used_Feature_Count_Semantics"] == "MEAN_PER_CLIENT_REDUCT_SIZE"
    assert json.loads(fields["Used_Feature_Attributes_JSON"]) == {
        "Client_1": ["a"], "Client_2": ["b", "c"], "Client_3": ["c"]
    }


def test_shared_global_reduct_used_set_is_explicit_for_r1() -> None:
    fields = DRIVER["feature_usage_fields"](
        candidate_attributes=("a", "b", "c", "d"),
        global_attributes=("a", "c"),
        local_attributes={"Client_1": ("a", "c"), "Client_2": ("a", "c")},
        scenario="FED_IID",
        reduct_mode="R1_SHARED_GLOBAL_REDUCT_CONTROL",
    )

    assert fields["Feature_Set"] == "a;b;c;d"
    assert fields["Used_Feature_Set"] == "a;c"
    assert fields["Used_Feature_Count"] == 2
    assert json.loads(fields["Used_Feature_Attributes_JSON"]) == ["a", "c"]


def test_r1_dependency_rows_are_explicit_and_keep_candidate_set_semantics() -> None:
    setup = {
        "dataset": "Iris",
        "features": ("a", "b", "c", "d"),
        "train_hash": "train",
        "test_hash": "test",
        "split_hash": "split",
        "partition_hash": "partition",
        "cutpoint_hash": "cutpoints",
    }
    rows = DRIVER["r1_dependency_rows"](setup, "NOT_RUN_DEPENDENCY_R2_FAILED")

    assert [row["Scenario"] for row in rows] == ["CENTRALIZED", "FED_IID"]
    assert {row["Status"] for row in rows} == {"NOT_RUN_DEPENDENCY_R2_FAILED"}
    assert all(row["Feature_Set"] == "a;b;c;d" for row in rows)
    assert all(row["Candidate_Feature_Set"] == "a;b;c;d" for row in rows)
    assert all(row["Used_Feature_Set"] == "NOT_AVAILABLE_DEPENDENCY_R2" for row in rows)
    assert all(row["R1_Uses_Global_Information"] is True for row in rows)
    assert all(row["R1_Privacy_Claim"] == "NONE_RESEARCH_CONTROL_ONLY" for row in rows)


def test_r1_resource_deferred_metadata_does_not_claim_r2_failure() -> None:
    setup = {
        "dataset": "Iris",
        "features": ("a", "b", "c", "d"),
        "train_hash": "train",
        "test_hash": "test",
        "split_hash": "split",
        "partition_hash": "partition",
        "cutpoint_hash": "cutpoints",
    }
    rows = DRIVER["r1_dependency_rows"](setup, "READY_NOT_SCHEDULED_DEPENDENCY_R2")

    assert {row["Status"] for row in rows} == {"READY_NOT_SCHEDULED_DEPENDENCY_R2"}
    assert all(row["Used_Feature_Set"] == "NOT_AVAILABLE_DEPENDENCY_R2" for row in rows)


def test_build_progress_checkpoint_appends_and_persists_manifest_and_resource_log(tmp_path: Path) -> None:
    manifest = {"run_id": "fixture", "status": "RUNNING", "new_training_started": False}
    events = [{"Phase": "MODEL_BUILD", "Stage": "Iris:R0", "Status": "STARTED"}]

    DRIVER["persist_progress_checkpoint"](
        tmp_path, manifest, events, {"event_type": "MODEL_BUILD_STARTED", "stage": "Iris:R0"}
    )

    checkpoint = tmp_path / "BUILD_CHECKPOINT.jsonl"
    assert checkpoint.is_file()
    assert manifest["new_training_started"] is True
    assert json.loads((tmp_path / "RUN_MANIFEST.json").read_text()) == manifest
    assert len((tmp_path / "RESOURCE_EXECUTION_LOG.csv").read_text().splitlines()) == 2
    first = json.loads(checkpoint.read_text().splitlines()[0])
    assert first["event_type"] == "MODEL_BUILD_STARTED"
    assert first["stage"] == "Iris:R0"

    events.append({"Phase": "MODEL_BUILD", "Stage": "Iris:R0", "Status": "COMPLETED"})
    DRIVER["persist_progress_checkpoint"](
        tmp_path, manifest, events, {"event_type": "MODEL_BUILD_COMPLETED", "stage": "Iris:R0"}
    )
    assert len(checkpoint.read_text().splitlines()) == 2
    assert len((tmp_path / "RESOURCE_EXECUTION_LOG.csv").read_text().splitlines()) == 3


def test_terminal_manifest_is_published_only_after_output_finalization(tmp_path: Path) -> None:
    manifest = {"run_id": "fixture", "status": "PILOT_COMPLETED", "new_training_started": True}
    DRIVER["begin_output_finalization"](manifest)
    DRIVER["persist_progress_checkpoint"](
        tmp_path, manifest, [], {"event_type": "FINALIZATION_STARTED"}
    )

    assert manifest["status"] == "FINALIZING"
    assert manifest["intended_terminal_status"] == "PILOT_COMPLETED"
    assert manifest["outputs_complete"] is False
    assert json.loads((tmp_path / "RUN_MANIFEST.json").read_text())["status"] == "FINALIZING"

    DRIVER["publish_terminal_manifest"](tmp_path, manifest)

    final_manifest = json.loads((tmp_path / "RUN_MANIFEST.json").read_text())
    assert final_manifest["status"] == "PILOT_COMPLETED"
    assert final_manifest["outputs_complete"] is True


def test_checkpoint_write_error_does_not_relabel_completed_fit_as_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    namespace = DRIVER["run_one_build"].__globals__
    snapshot = {
        "observed_utc": "fixture",
        "protocol_602020_supervisor_pids": [],
        "active_602020_worker_pids": [],
    }
    artifact = SimpleNamespace(
        central_rules=(), local_rules={}, global_rules=(), central_reduct_seconds=0.0,
        structural_metrics={},
    )

    monkeypatch.setitem(namespace, "ACTIVE_MANIFEST", None)
    monkeypatch.setitem(namespace, "resource_snapshot", lambda: snapshot)
    monkeypatch.setitem(namespace, "gate", lambda _snapshot: (True, "PASS"))
    monkeypatch.setitem(namespace, "build_rule_system", lambda *_args, **_kwargs: artifact)

    def fail_completed_checkpoint(_rows: list[dict[str, object]], event: dict[str, object]) -> None:
        if event["event_type"] == "MODEL_BUILD_COMPLETED":
            raise OSError("checkpoint fixture failure")

    monkeypatch.setitem(namespace, "checkpoint_active_run", fail_completed_checkpoint)
    rows: list[dict[str, object]] = []
    with pytest.raises(OSError, match="checkpoint fixture failure"):
        DRIVER["run_one_build"](
            "Fixture:R0", train=None, test=None, features=(), clients={}, reduct_enabled=False,
            run_central=True, run_federated=False, execution_rows=rows,
        )

    assert [row["Status"] for row in rows] == ["STARTED", "COMPLETED"]


def test_successful_mechanism_result_rows_have_completed_status(monkeypatch: pytest.MonkeyPatch) -> None:
    namespace = DRIVER["system_descriptor"].__globals__
    monkeypatch.setitem(namespace, "model_parts", lambda _artifact, _scenario: ((), "major", {}, {}, {}))
    monkeypatch.setitem(namespace, "metric_bundle", lambda *_args: {"accuracy_pct": 100.0})
    monkeypatch.setitem(namespace, "rule_stats", lambda _rules: (0, 0.0))
    setup = {
        "dataset": "Fixture", "source": Path("fixture.csv"), "source_sha256": "source",
        "features": ("a",), "train": [1, 2], "test": [3], "train_hash": "train",
        "test_hash": "test", "split_hash": "split", "partition_hash": "clients",
        "cutpoint_hash": "cutpoints",
    }

    row = DRIVER["system_descriptor"](
        setup, object(), "CENTRALIZED", "R1_SHARED_GLOBAL_REDUCT_CONTROL", 1, "NOT_APPLICABLE_CENTRAL"
    )

    assert row["Status"] == "COMPLETED"
