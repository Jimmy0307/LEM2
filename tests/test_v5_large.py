import csv
import json
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from phase3 import v5_large


def test_contract_and_hard_resource_cap_validation():
    path = Path(__file__).resolve().parents[1] / "docs/research/v5/LARGE_REDUCT_CONTRACT.json"
    contract, checksum = v5_large.read_contract(path)
    assert len(checksum) == 64
    assert v5_large.valid_caps(str(20 * 1024**3), ["200000", "100000"], contract)
    assert not v5_large.valid_caps("max", ["200000", "100000"], contract)
    assert not v5_large.valid_caps(str(21 * 1024**3), ["200000", "100000"], contract)
    assert not v5_large.valid_caps(str(20 * 1024**3), ["300000", "100000"], contract)


def test_plan_uses_complete_inventory_and_preserves_wide_full(tmp_path, monkeypatch):
    contract_path = Path(__file__).resolve().parents[1] / "docs/research/v5/LARGE_REDUCT_CONTRACT.json"
    contract, checksum = v5_large.read_contract(contract_path)
    rows = [{"dataset": f"fixture:{i}", "rows": "20", "features": "55" if i == 0 else "4"} for i in range(50)]
    inventory_path = tmp_path / "inventory.csv"
    with inventory_path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, ["dataset", "rows", "features"])
        writer.writeheader()
        writer.writerows(rows)
    cache = tmp_path / "cache" / "prepared"
    cache.mkdir(parents=True)
    for row in rows:
        name = row["dataset"].replace(":", "__", 1)
        (cache / (name + ".json")).write_text(json.dumps({"pickle_sha256": "0" * 64,
                                                             "full_prepared_sha256": "1" * 64,
                                                             "fixed_cohort_rows": int(row["rows"]),
                                                             "full_features": int(row["features"])}))
        (cache / (name + ".pkl")).touch()
    monkeypatch.setattr(v5_large, "_commit", lambda: "fixture-commit")
    plan = v5_large.make_plan(contract, checksum, rows, inventory_path, cache.parent)
    wide = [j for j in plan["jobs"] if j["dataset"] == "fixture:0" and j["budget"] == "FULL"]
    assert wide and all(j["features"] == 55 for j in wide)
    assert all(j["kind"] == "EXACT" for j in plan["jobs"])
    assert all(j["control"] not in {"C0", "F0", "C1G", "F2G"} for j in plan["jobs"])
    assert plan["reuse"] == "NONE" and plan["formal_acceptance"] == "NOT_GRANTED"
    meta = cache / "fixture__1.json"
    metadata = json.loads(meta.read_text())
    metadata["pickle_sha256"] = "2" * 64
    meta.write_text(json.dumps(metadata))
    changed = v5_large.make_plan(contract, checksum, rows, inventory_path, cache.parent)
    assert changed["cache_metadata_sha256"]["fixture:1"] != plan["cache_metadata_sha256"]["fixture:1"]
    (cache / "fixture__1.pkl").unlink()
    with pytest.raises(FileNotFoundError, match="prepared cache"):
        v5_large.make_plan(contract, checksum, rows, inventory_path, cache.parent)


def test_scheduler_stops_submitting_after_program_errors(tmp_path, monkeypatch):
    contract_path = Path(__file__).resolve().parents[1] / "docs/research/v5/LARGE_REDUCT_CONTRACT.json"
    contract, checksum = v5_large.read_contract(contract_path)
    monkeypatch.setattr(v5_large, "check_cgroup", lambda _: {"cgroup": "fixture"})
    monkeypatch.setattr(v5_large, "exclusive_run_lock", lambda _: nullcontext())
    monkeypatch.setattr(v5_large.shutil, "disk_usage", lambda _: SimpleNamespace(free=200 * 1024**3))
    monkeypatch.setattr(v5_large, "run_guarded", lambda job, args, out, sha: {"job_id": job["job_id"], "state": "FAILED"})
    plan = {"jobs": [{"job_id": str(i)} for i in range(10)], "contract_sha256": checksum}
    assert v5_large.execute(plan, contract, contract_path, tmp_path, tmp_path) == 1
    status = json.loads((tmp_path / "PROGRESS.json").read_text())
    assert status["state"] == "STOPPED_PROGRAM_ERROR"
    assert status["submitted"] <= contract["max_workers"]


@pytest.mark.skipif(os.name != "posix", reason="large scheduler uses a POSIX lock")
def test_scheduler_lock_refuses_duplicate_run(tmp_path):
    with v5_large.exclusive_run_lock(tmp_path):
        with pytest.raises(RuntimeError, match="another scheduler"):
            with v5_large.exclusive_run_lock(tmp_path):
                pass
