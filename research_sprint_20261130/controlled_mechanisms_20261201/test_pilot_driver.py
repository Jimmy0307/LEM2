"""Pure metadata regressions for the controlled mechanism pilot driver."""

from __future__ import annotations

import runpy
import json
from pathlib import Path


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
