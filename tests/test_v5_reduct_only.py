import json
import hashlib
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

from phase3.v5_reduct_only import plan_jobs


def test_plan_preserves_control_scope_and_applicability():
    rows = [{"dataset": "small", "rows": "100", "features": "4"}]
    jobs = plan_jobs(rows, ["small"], [1], ["80_20"], ["SOURCE", "RANDOM"],
                     ["F2", "F4", "FULL"], ["C0", "C1", "F0", "F1", "F2", "F3", "F4", "C1G", "F2G"])
    assert len(jobs) == 22
    assert sum(j["expected_scopes"] for j in jobs) == 38
    assert all(j["budget"] != "F4" for j in jobs)
    assert all(j["control"] not in ("C0", "F0") for j in jobs)
    assert {j["control"] for j in jobs if j["ordering"] == "RANDOM"} == {"C1", "F2", "C1G", "F2G"}
    assert all(j["kind"] == "GREEDY" for j in jobs if j["control"].endswith("G"))
    assert len({j["job_id"] for j in jobs}) == len(jobs)


def test_plan_only_cli_and_resume_identity(tmp_path):
    inventory = tmp_path / "inventory.csv"
    inventory.write_text("dataset,rows,features\nsmall,100,4\n", encoding="utf-8")
    contract = Path(__file__).resolve().parents[1] / "docs/research/v5/LOCAL_SMOKE_CONTRACT.json"
    out, cache = tmp_path / "output", tmp_path / "cache"
    cmd = [sys.executable, "-m", "phase3.v5_reduct_only", "--datasets", "all", "--inventory", str(inventory),
           "--contract", str(contract), "--cache", str(cache), "--out", str(out), "--protocols", "80_20",
           "--orderings", "SOURCE", "--budgets", "F2", "--controls", "C1,F2", "--plan-only"]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    plan = json.loads((out / "PLAN.json").read_text(encoding="utf-8"))
    assert len(plan["jobs"]) == 2 and plan["scope_count_before_reuse"] == 4
    subprocess.run(cmd + ["--resume"], check=True, capture_output=True, text=True)
    bad = subprocess.run(cmd + ["--resume", "--timeout", "5"], capture_output=True, text=True)
    assert bad.returncode != 0 and "resume refused" in bad.stderr


def test_plan_rejects_missing_dimensions():
    with pytest.raises(ValueError):
        plan_jobs([], [], [1], ["80_20"], ["SOURCE"], ["F2"], ["C1"])


def test_worker_checkpoints_each_control_scope_and_resume(tmp_path, monkeypatch):
    import os
    import types
    if os.name == "nt":
        sys.modules.setdefault("resource", types.ModuleType("resource"))
    import pandas as pd
    from phase3 import loader
    from phase3.v5_reduct_only import worker
    frame = pd.DataFrame({"a": [str(i % 2) for i in range(120)],
                          "b": [str((i // 2) % 2) for i in range(120)],
                          "y": [str(i % 2) for i in range(120)]})
    full = loader.FullSource("fixture", frame, ["a", "b"], [], ["a", "b"], "y", "raw",
                             "fixture-sha", ["a", "b"])
    monkeypatch.setattr(loader, "load_cached", lambda dataset, cache: full)
    jobs = plan_jobs([{"dataset": "fixture", "rows": "120", "features": "2"}], ["fixture"], [1],
                     ["80_20"], ["SOURCE", "MI_TRAIN", "RANDOM", "NOISE"], ["FULL"],
                     ["C1", "F1", "F2", "F3", "F4", "C1G", "F2G"])
    for job in jobs:
        dest = tmp_path / job["ordering"] / job["control"]
        worker(job, "unused", dest, "test-contract", False)
        files = list(dest.glob("*.json"))
        assert len(files) == job["expected_scopes"]
        for path in files:
            record = json.loads(path.read_text(encoding="utf-8"))
            assert record["state"] == ("GREEDY_COMPLETE" if job["kind"] == "GREEDY" else "REDUCT_COMPLETE")
            context = record["context"] if job["kind"] == "EXACT" else record["identity"]["context"]
            assert context["training_scope"]["control"] == job["control"]
        worker(job, "unused", dest, "test-contract", True)


def test_cli_subprocess_exact_scopes_resume_and_timeout(tmp_path):
    """Synthetic cache fixture only; exercises the real loader and subprocess guard."""
    import pandas as pd
    from phase3.loader import FullSource, _sha, frozen_meta
    dataset = "OML51:openml_1480"
    frame = pd.DataFrame({"a": [str(i % 2) for i in range(120)],
                          "b": [str((i // 2) % 2) for i in range(120)],
                          "y": [str(i % 2) for i in range(120)]})
    sha = _sha(frame)
    full = FullSource(dataset, frame, ["a", "b"], [], ["a", "b"], "y",
                      frozen_meta(dataset)["raw_sha256"], sha, ["a", "b"])
    blob = pickle.dumps(full)
    cache = tmp_path / "cache" / "prepared"
    cache.mkdir(parents=True)
    (cache / "OML51__openml_1480.pkl").write_bytes(blob)
    (cache / "OML51__openml_1480.json").write_text(json.dumps({"pickle_sha256": hashlib.sha256(blob).hexdigest(),
                                                                "full_prepared_sha256": sha}))
    inventory = tmp_path / "inventory.csv"
    inventory.write_text(f"dataset,rows,features\n{dataset},120,2\n", encoding="utf-8")
    contract = Path(__file__).resolve().parents[1] / "docs/research/v5/LOCAL_SMOKE_CONTRACT.json"
    out = tmp_path / "out"
    cmd = [sys.executable, "-m", "phase3.v5_reduct_only", "--datasets", dataset, "--inventory", str(inventory),
           "--contract", str(contract), "--cache", str(cache.parent), "--out", str(out), "--protocols", "80_20",
           "--orderings", "SOURCE", "--budgets", "FULL", "--controls", "C1,F1,F2,F3,F4", "--timeout", "30"]
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=90)
    status = json.loads((out / "RUN_STATUS.json").read_text())
    assert [r["state"] for r in status["results"]] == ["COMPLETE"] * 5
    assert len(list((out / "jobs").glob("*/scopes/*.json"))) == 7
    subprocess.run(cmd + ["--resume"], check=True, capture_output=True, text=True, timeout=90)
    persistent_out = tmp_path / "persistent"
    persistent = list(cmd)
    persistent[persistent.index(str(out))] = str(persistent_out)
    persistent[persistent.index("C1,F1,F2,F3,F4")] = "C1,F2"
    persistent += ["--solver", "persistent"]
    subprocess.run(persistent, check=True, capture_output=True, text=True, timeout=90)
    assert len(list((persistent_out / "jobs").glob("*/scopes/*.sqlite"))) == 4
    subprocess.run(persistent + ["--resume"], check=True, capture_output=True, text=True, timeout=90)
    timeout_out = tmp_path / "timeout"
    cmd[cmd.index(str(out))] = str(timeout_out)
    cmd[cmd.index("30")] = "0.001"
    timed = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert timed.returncode == 1
    status = json.loads((timeout_out / "RUN_STATUS.json").read_text())
    assert all(x["state"] == "REDUCT_TIMEOUT" for x in status["results"])
    assert not list((timeout_out / "jobs").glob("*/scopes/*.json"))
