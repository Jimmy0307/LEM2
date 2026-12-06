"""Phase 3 V3 gates 7-9 with the REAL runner through the scheduler (small cached datasets only):
execution-order invariance, arm-checkpoint resume and SIGKILL recovery give results identical, field by field,
to an uninterrupted direct runner run."""
from __future__ import annotations

import csv
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from phase3.compare_v2_v3 import compare  # noqa: E402
from phase3.orderings import budgets_for  # noqa: E402

CACHE = Path(os.environ.get("LEM2_V3_TEST_CACHE", "/home/user/lem2_backend_runs/v3_dev/cache"))
DS = "OML51:openml_1480"
pytestmark = pytest.mark.skipif(not (CACHE / "prepared" / "OML51__openml_1480.json").exists(),
                                reason="prepared cache for openml_1480 not available")


def _contract(tmp, workers, unit_by_tier=None):
    c = json.loads((ROOT / "phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json").read_text())
    c["stages"]["acceptance"] = {"seeds": [1], "protocols": ["60_20_20"],
                                 "orderings": ["SOURCE", "MI_TRAIN", "RANDOM", "NOISE"], "evidence": "all"}
    c["scheduler"].update({"workers": workers, "poll_seconds": 0.02, "rss_sample_seconds": 0.2, "progress_seconds": 1,
                           "job_unit_by_tier": unit_by_tier or {}})
    p = tmp / "contract.json"
    p.write_text(json.dumps(c))
    m = tmp / "manifest.csv"
    with open(m, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["dataset"])
        w.writeheader()
        w.writerow({"dataset": DS})
    return p, m


def _sched_args(cp, man, run, *extra):
    return [sys.executable, "-m", "phase3.scheduler", "--contract", str(cp), "--stage", "acceptance", "--manifest",
            str(man), "--run", str(run), "--cache", str(CACHE), *extra]


def _same(a, b):
    counts, table, succ, mism = compare(str(a), str(b))
    assert counts["only_v2"] == 0 and counts["only_v3"] == 0 and counts["common"] > 0
    assert not succ, succ
    assert not mism, mism[:5]
    return counts


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    out = tmp_path_factory.mktemp("direct")
    p = subprocess.run([sys.executable, "-m", "phase3.runner", "--out", str(out), "--datasets", DS, "--seeds", "1",
                        "--protocols", "60_20_20", "--cache", str(CACHE), "--evidence", "all"],
                       cwd=ROOT, capture_output=True, text=True, timeout=900, env={**os.environ, "PYTHONHASHSEED": "0"})
    assert p.returncode == 0, p.stdout + p.stderr
    return out


@pytest.mark.parametrize("order,workers,unit", [("light_first", 2, None), ("shuffled", 3, None),
                                                ("cost_desc", 1, {"S": "ordering"})])
def test_execution_order_invariance(tmp_path, reference, order, workers, unit):
    cp, man = _contract(tmp_path, workers, unit)
    run = tmp_path / "run"
    p = subprocess.run(_sched_args(cp, man, run, "--order", order, "--shuffle-seed", "7"), cwd=ROOT,
                       capture_output=True, text=True, timeout=900)
    assert p.returncode == 0, p.stdout + p.stderr
    c = _same(reference, run)
    full = json.loads((CACHE / "prepared" / "OML51__openml_1480.json").read_text())["full_features"]
    assert c["common"] == 4 * len(budgets_for(full))          # every (ordering, budget label) checkpoint
    logs = list((run / "task_logs").glob("*.json"))
    assert len(logs) == 1 and json.loads(logs[0].read_text())[0]["status"] == "COMPLETE"


def _open_attempt(run):
    arms = run / "checkpoints" / DS.replace(":", "__", 1) / "arms"
    if not arms.exists():
        return None
    for p in arms.glob("*.attempts.json"):
        try:
            att = json.loads(p.read_text())
        except ValueError:
            continue
        if att and att[-1]["state"] == "STARTED":
            return p, att[-1]
    return None


def test_sigkill_recovery_and_arm_resume_identical(tmp_path, reference):
    cp, man = _contract(tmp_path, 1)
    run = tmp_path / "run"
    sched = subprocess.Popen(_sched_args(cp, man, run, "--order", "cost_desc"), cwd=ROOT, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
    hit, deadline = None, time.time() + 300
    while time.time() < deadline and sched.poll() is None:
        hit = _open_attempt(run)
        if hit and list(hit[0].parent.glob("*__C0.json")):     # at least one arm already checkpointed
            break
        hit = None
        time.sleep(0.005)
    assert hit, "no open arm attempt observed"
    os.killpg(int(hit[1]["pid"]), signal.SIGKILL)               # external SIGKILL of the job's process group
    out, _ = sched.communicate(timeout=600)
    assert sched.returncode == 4, out
    br = json.loads((run / "scheduler" / "CIRCUIT_BREAKER.json").read_text())
    assert br["class"] == "KILLED_UNATTRIBUTED"
    killed = json.loads(hit[0].read_text())
    assert killed[-1]["state"] == "ENDED" and killed[-1]["failure_class"] == "KILLED_UNATTRIBUTED"
    stem = hit[0].name.rsplit("__", 1)[0]
    done_before = {p.name: p.stat().st_mtime_ns for p in hit[0].parent.glob(f"{stem}__*.json")
                   if not p.name.endswith(".attempts.json")}
    ack = tmp_path / "ack.json"
    ack.write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "test: external SIGKILL", "action": "retry"}))
    p = subprocess.run(_sched_args(cp, man, run, "--diagnosis-ack", str(ack)), cwd=ROOT, capture_output=True,
                       text=True, timeout=900)
    assert p.returncode == 0, p.stdout + p.stderr
    after = json.loads(hit[0].read_text())
    assert [a["failure_class"] for a in after] == ["KILLED_UNATTRIBUTED", None]
    for name, mt in done_before.items():                        # arm-level resume: finished arms not recomputed
        assert (hit[0].parent / name).stat().st_mtime_ns == mt
        att = json.loads((hit[0].parent / name.replace(".json", ".attempts.json")).read_text())
        assert len(att) == 1
    _same(reference, run)
