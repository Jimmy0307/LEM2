"""Regression tests for remote audit invocation; never train on large datasets."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from phase3 import checkpoint_audit as A
from phase3 import config as C

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json"


def sample_fixture(tmp_path):
    run, out, cache = (tmp_path / name for name in ("v2", "audit", "missing-cache"))
    out.mkdir()
    rel = "checkpoints/UCI20__covertype/seed01__60_20_20__SOURCE__F2.json"
    dest = run / rel
    dest.parent.mkdir(parents=True)
    record = dict(dataset="UCI20:covertype", seed=1, protocol="60_20_20", ordering="SOURCE", budget="F2",
                  controls={}, params_sha256=C.params_sha256(), prereg_version=C.PREREG_VERSION,
                  evidence_mode="none", complete=True)
    dest.write_text(json.dumps(record))
    (run / "RUN_MANIFEST.json").write_text(json.dumps(dict(params_sha256=C.params_sha256(), execution="REMOTE")))
    return run, out, cache, [{"file": rel}]


def test_remote_mode_requires_an_explicit_validated_contract(monkeypatch):
    monkeypatch.setenv("LEM2_PHASE3_REMOTE", "1")
    probe = [sys.executable, "-c", "import os; print(os.environ['LEM2_PHASE3_REMOTE'])"]
    assert A._run(probe, ROOT)[1].strip() == "0"
    assert A._run(probe, ROOT, contract=str(CONTRACT))[1].strip() == "1"
    probe = [sys.executable, "-c", "import os; print(os.environ['OPENBLAS_NUM_THREADS'])"]
    assert A._run(probe, ROOT, contract=str(CONTRACT))[1].strip() == "1"


@pytest.mark.parametrize("field", ["params_sha256", "scientific_params_sha256", "resource_limits_sha256", "execution_version"])
def test_rejects_contract_from_another_execution_before_output(tmp_path, field):
    spec = json.loads(CONTRACT.read_text())
    spec[field] = "wrong"
    cp = tmp_path / "bad.json"
    cp.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="contract does not match"):
        A.main([str(tmp_path / "v2"), str(tmp_path / "out"), "--contract", str(cp)])
    assert not (tmp_path / "out").exists()


def test_rejects_changed_remote_timeout(tmp_path):
    spec = json.loads(CONTRACT.read_text())
    spec["limits"]["arm_timeout_seconds"] = 7200
    cp = tmp_path / "bad.json"
    cp.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="arm timeout"):
        A.validate_contract(cp)


def test_large_remote_recompute_passes_guard_and_requires_verified_cache(tmp_path):
    run, out, cache, sample = sample_fixture(tmp_path)
    result = A.recompute(run, out, str(cache), sample, ROOT, "none", contract=str(CONTRACT))
    # No source is provided: reaching the verified-cache gate proves remote mode,
    # without weakening the source check or training a real large model.
    manifest = json.loads((out / "sample_v3/RUN_MANIFEST.json").read_text())
    assert manifest["execution"] == "REMOTE"
    assert manifest["contract_sha256"] == hashlib.sha256(CONTRACT.read_bytes()).hexdigest()
    log = json.loads((out / "sample_v3/RUN_LOG.json").read_text())
    assert "verified FETCH cache" in log[0]["status"]
    assert result["runner_failures"] == 1 and result["fields_compared"] == 0
    assert json.loads((out / "RECOMPUTE_PROGRESS.json").read_text())["completed_samples"] == 1


def test_large_local_recompute_still_refuses_without_contract(tmp_path):
    run, out, cache, sample = sample_fixture(tmp_path)
    result = A.recompute(run, out, str(cache), sample, ROOT, "none")
    assert "too large for local execution" in result["runs"][0]["log_tail"]
    assert not (out / "sample_v3/RUN_MANIFEST.json").exists()


def test_remote_resume_keeps_default_v2_refusal_and_explicit_audit_gate(tmp_path):
    run, out, cache, sample = sample_fixture(tmp_path)
    dest = out / "sample_v2" / sample[0]["file"]
    dest.parent.mkdir(parents=True)
    dest.write_bytes((run / sample[0]["file"]).read_bytes())
    result = A.resume_test(run, out, str(cache), sample, ROOT, "none", contract=str(CONTRACT))
    assert result["default"]["rc"] != 0 and result["default"]["refused"]
    assert not result["default"]["missing_recomputed"]
    log = json.loads((out / "resume_accept/RUN_LOG.json").read_text())
    assert "verified FETCH cache" in log[0]["status"]
    assert not result["accept"]["refused"]
    assert not result["accept"]["missing_recomputed"]
    assert result["default"]["v2_files_untouched"] and result["accept"]["v2_files_untouched"]


def test_audit_cannot_pass_when_successful_child_produces_no_checkpoint(monkeypatch, tmp_path):
    run, out, cache, sample = sample_fixture(tmp_path)
    monkeypatch.setattr(A, "recompute", lambda *a, **kw:dict(sampled=1, runner_failures=0,
        compare={"common":0,"only_v2":1,"only_v3":0}, fields_compared=0,
        field_differences=0, mismatches=[], success_set_changes=[]))
    assert A.main([str(run),str(out),"--cache",str(cache),"--sample","1","--contract",str(CONTRACT)]) == 1
    assert json.loads((out/"CHECKPOINT_AUDIT.json").read_text())["status"] == "NOT_COMPATIBLE"
