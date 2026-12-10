"""Phase 3 V3 scheduler: contract / params SHA, job plan, stop rule (normal == resume), circuit breaker, memory
guard, job timeout, operator interrupt, scheduler restart. Fault injection through tests/v3_fake_runner.py."""
from __future__ import annotations

import copy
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

from phase3 import config as C  # noqa: E402
from phase3.exec_config import V2_PARAMS_SHA256, param_hashes  # noqa: E402
from phase3.orderings import budgets_for  # noqa: E402
from phase3.scheduler import build_jobs, tier_for  # noqa: E402

CONTRACT = ROOT / "phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json"
FAKE = "tests.v3_fake_runner"


# ------------------------------------------------------------------ contract --
def test_contract_v3_params_sha_verified():
    c = json.loads(CONTRACT.read_text())
    h = param_hashes()
    v2 = json.loads((ROOT / "phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json").read_text())
    assert h["params_sha256"] == V2_PARAMS_SHA256 == v2["params_sha256"] == c["params_sha256"]
    assert c["scientific_params_sha256"] == h["scientific_params_sha256"]
    assert c["resource_limits_sha256"] == h["resource_limits_sha256"]
    for k in ("datasets", "never_included"):
        assert c["scope"][k] == v2["scope"][k]
    for st in ("acceptance", "pilot", "full"):
        for k in ("seeds", "protocols", "orderings", "evidence"):
            assert c["stages"][st][k] == v2["stages"][st][k]
    for k, v in v2["limits"].items():
        assert c["limits"][k] == v


def test_config_byte_identical_to_v2_commit():
    try:
        old = subprocess.run(["git", "show", "6ff5cfa0:phase3/config.py"], cwd=ROOT, capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("git history not available")
    assert (ROOT / "phase3/config.py").read_bytes() == old


# ---------------------------------------------------------------------- plan --
def test_pilot_plan_keeps_1500_tasks_and_covers_every_budget_once():
    c = json.loads(CONTRACT.read_text())
    jobs, tasks = build_jobs(ROOT / "docs/research/phase3_20261203/DATASET50_MANIFEST.csv", c["stages"]["pilot"],
                             c["scheduler"], "/nonexistent-cache")
    assert len(tasks) == len(set(tasks)) == 1500
    seen = {}
    for j in jobs:
        for o in j.orderings:
            for b in j.budgets:
                key = (j.task_id, o, b)
                assert key not in seen
                seen[key] = j.job_id
    assert {j.task_id for j in jobs} == set(tasks)
    from phase3.scheduler import dataset_shape
    want = 0
    for d in {j.dataset for j in jobs}:
        want += len(budgets_for(dataset_shape(d, "/nonexistent-cache")[1])) * 4 * 30
    assert len(seen) == want


def test_tiers_monotone_and_row_floor():
    s = json.loads(CONTRACT.read_text())["scheduler"]
    assert tier_for(150, 4, "x", s)[0] == "S"
    assert tier_for(581012, 2, "x", s)[0] == "L"           # row floor
    assert tier_for(1_000_000, 28, "x", s)[0] == "L"
    assert tier_for(1_000_000, 54, "x", s)[0] == "XL"
    names = [t["name"] for t in s["memory_tiers"]]
    last = 0
    for cells in (10, 10**6, 10**6 + 1, 10**7, 4 * 10**7, 10**9):
        i = names.index(tier_for(cells // 3, 1, "x", s)[0])
        assert i >= last
        last = i


# ----------------------------------------------------------------- fake runs --
def _setup(tmp, n_ds=6, sched=None, limits=None, plan=None):
    c = json.loads(CONTRACT.read_text())
    c["stages"]["acceptance"] = {"seeds": [1], "protocols": ["80_20"], "orderings": ["SOURCE"], "evidence": "all"}
    c["scheduler"].update({"poll_seconds": 0.05, "rss_sample_seconds": 0.1, "progress_seconds": 0.5,
                           "operator_grace_seconds": 10, "workers": 1})
    c["scheduler"].update(sched or {})
    c["limits"].update(limits or {})
    cache = tmp / "cache"
    (cache / "prepared").mkdir(parents=True)
    rows = []
    for i in range(n_ds):
        d = f"FAKE:d{i:02d}"
        (cache / "prepared" / f"FAKE__d{i:02d}.json").write_text(json.dumps({"fixed_cohort_rows": 100, "full_features": 4}))
        rows.append({"dataset": d})
    man = tmp / "manifest.csv"
    with open(man, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["dataset"])
        w.writeheader()
        w.writerows(rows)
    cp = tmp / "contract.json"
    cp.write_text(json.dumps(c))
    run = tmp / "run"
    run.mkdir()
    if plan:
        (run / "fake_plan.json").write_text(json.dumps(plan))
    return cp, man, run, cache


def _args(cp, man, run, cache, *extra):
    return [sys.executable, "-m", "phase3.scheduler", "--contract", str(cp), "--stage", "acceptance", "--manifest",
            str(man), "--run", str(run), "--cache", str(cache), "--runner-module", FAKE, *extra]


def _sched(cp, man, run, cache, *extra):
    p = subprocess.run(_args(cp, man, run, cache, *extra), cwd=ROOT, capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr


def _jid(i):
    return f"FAKE__d{i:02d}__seed01__80_20"


def _ledger(run):
    out = {}
    for p in (run / "scheduler" / "jobs").glob("*.json"):
        r = json.loads(p.read_text())
        out[r["job_id"]] = r
    return out


def _progress(run):
    return json.loads((run / "scheduler" / "PROGRESS.json").read_text())


def test_all_ok_writes_v2_task_logs(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=3)
    rc, out = _sched(cp, man, run, cache)
    assert rc == 0, out
    pr = _progress(run)
    assert pr["tasks_total"] == 3 and pr["tasks_complete"] == 3 and pr["tasks_failed"] == 0
    assert pr["jobs_by_state"] == {"COMPLETE": 3}
    for i in range(3):
        log = json.loads((run / "task_logs" / f"{_jid(i)}.json").read_text())
        assert log[0]["status"] == "COMPLETE"
    rc, out = _sched(cp, man, run, cache)                    # idempotent resume: nothing relaunched
    assert rc == 0 and all(len(r["attempts"]) == 1 for r in _ledger(run).values())


def _stop_case(tmp, resume):
    # 40 tasks, 5% -> limit 2 tasks; failures injected in tasks 3, 9 and 15: stop after the third failure
    plan = {_jid(3): ["fail"], _jid(9): ["fail"], _jid(15): ["fail"]}
    cp, man, run, cache = _setup(tmp, n_ds=40, plan=plan)
    if resume:
        rc1, o1 = _sched(cp, man, run, cache, "--stop-after-jobs", "11")      # passes the first two failures
        assert rc1 == 1, o1
        assert _progress(run)["tasks_failed"] == 2
    rc, out = _sched(cp, man, run, cache)
    led = _ledger(run)
    return rc, out, _progress(run), sorted(j for j, r in led.items() if r["state"] == "COMPLETE"), \
        sorted(j for j, r in led.items() if r["state"] == "FAILED")


def test_stop_rule_same_in_normal_run_and_resume(tmp_path):
    a = _stop_case(tmp_path / "a", resume=False)
    b = _stop_case(tmp_path / "b", resume=True)
    assert a[0] == b[0] == 3, (a[1], b[1])
    for pr in (a[2], b[2]):
        assert pr["tasks_total"] == 40                      # denominator never changes
        assert pr["tasks_failed"] == 3 and pr["stop_rule_limit_tasks"] == pytest.approx(2.0)
    assert a[3] == b[3] and a[4] == b[4] == [_jid(3), _jid(9), _jid(15)]
    # resuming a stopped stage refuses immediately with the same decision
    cp = tmp_path / "a" / "contract.json"
    rc, out = _sched(cp, tmp_path / "a" / "manifest.csv", tmp_path / "a" / "run", tmp_path / "a" / "cache")
    assert rc == 3 and '"failed_tasks": 3' in out


def test_parity_stop_counts_and_stops_line(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=30, plan={_jid(0): ["parity"]})     # 1/30 < 5%
    rc, out = _sched(cp, man, run, cache)
    assert rc == 1, out
    led = _ledger(run)
    assert led[_jid(0)]["state"] == "PARITY_STOP" and led[_jid(1)]["state"] == "COMPLETE"
    assert _progress(run)["tasks_failed"] == 1


def _attempts(run, i):
    p = run / "checkpoints" / f"FAKE__d{i:02d}" / "arms" / "seed01__80_20__SOURCE__F2__C1.attempts.json"
    return json.loads(p.read_text())


def test_unattributed_sigkill_opens_breaker_then_ack_retry(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=3, plan={_jid(0): ["sigkill", "ok"]})
    rc, out = _sched(cp, man, run, cache)
    assert rc == 4, out
    br = json.loads((run / "scheduler" / "CIRCUIT_BREAKER.json").read_text())
    assert br["class"] == "KILLED_UNATTRIBUTED"
    led = _ledger(run)
    assert led[_jid(0)]["state"] == "PENDING" and led[_jid(0)]["attempts"][-1]["failure_class"] == "KILLED_UNATTRIBUTED"
    assert sum(r["state"] == "COMPLETE" for r in led.values()) == 0     # nothing admitted after the breaker opened
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["KILLED_UNATTRIBUTED"]
    rc, out = _sched(cp, man, run, cache)                                # refused without a diagnosis
    assert rc == 4 and "circuit breaker open" in out
    bad = tmp_path / "bad_ack.json"
    bad.write_text(json.dumps({"breaker_id": "nope", "diagnosis": "x"}))
    rc, out = _sched(cp, man, run, cache, "--diagnosis-ack", str(bad))
    assert rc != 0 and "does not match" in out
    ack = tmp_path / "ack.json"
    ack.write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "injected test kill", "action": "retry"}))
    rc, out = _sched(cp, man, run, cache, "--diagnosis-ack", str(ack))
    assert rc == 0, out
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["KILLED_UNATTRIBUTED", None]
    assert (run / "scheduler" / "breaker_history" / f"{br['breaker_id']}.json").exists()
    assert _progress(run)["tasks_failed"] == 0


def test_second_kill_is_resource_blocked_and_counts_as_task_failure(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=30, plan={_jid(0): ["sigkill"]})
    for n in range(2):
        rc, out = _sched(cp, man, run, cache, *([] if n == 0 else ["--diagnosis-ack", str(tmp_path / "ack.json")]))
        assert rc == 4, out
        br = json.loads((run / "scheduler" / "CIRCUIT_BREAKER.json").read_text())
        (tmp_path / "ack.json").write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "test"}))
    rc, out = _sched(cp, man, run, cache, "--diagnosis-ack", str(tmp_path / "ack.json"))
    assert rc == 1, out                                     # finished, one task failed (below the stop limit)
    led = _ledger(run)
    fa = led[_jid(0)]["attempts"][-1]["final_failed_arms"]
    assert fa and fa[0]["status"].startswith("RESOURCE_BLOCKED: KILLED_UNATTRIBUTED_AFTER_RETRY")
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["KILLED_UNATTRIBUTED", "KILLED_UNATTRIBUTED"]
    pr = _progress(run)
    assert pr["tasks_failed"] == 1 and pr["tasks_total"] == 30
    assert pr["tasks_complete"] == 29                        # a failed task is never also counted complete
    log = json.loads((run / "task_logs" / f"{_jid(0)}.json").read_text())
    assert log[0]["status"].startswith("FAILED")


def test_memory_guard_kills_overrun_and_retries_with_bigger_tier(tmp_path):
    tiers = [{"name": "S", "max_cells": 10**6, "reservation_gib": 0.15},
             {"name": "M", "max_cells": 10**7, "reservation_gib": 0.2},
             {"name": "L", "max_cells": 4 * 10**7, "reservation_gib": 0.25},
             {"name": "XL", "max_cells": None, "reservation_gib": 0.3}]
    cp, man, run, cache = _setup(tmp_path, n_ds=2, plan={_jid(0): ["hog:600", "ok"]},
                                 sched={"memory_tiers": tiers, "memory_budget_gib": 0.35})
    rc, out = _sched(cp, man, run, cache)
    assert rc == 0, out
    led = _ledger(run)
    at = led[_jid(0)]["attempts"]
    assert [a["failure_class"] for a in at] == ["MEMORY_GUARD_KILLED", None]
    assert led[_jid(0)]["tier"] == "M" and at[1]["tier"] == "M"
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["MEMORY_GUARD_KILLED", None]
    assert not (run / "scheduler" / "CIRCUIT_BREAKER.json").exists()   # attributed kill: no breaker


def test_job_timeout_is_classified_and_retried(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=1, plan={_jid(0): ["sleep:60", "ok"]},
                                 limits={"job_timeout_seconds": 2})
    rc, out = _sched(cp, man, run, cache)
    assert rc == 0, out
    assert [a["failure_class"] for a in _ledger(run)[_jid(0)]["attempts"]] == ["JOB_TIMEOUT", None]


def test_operator_interrupt_never_counts(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=2, plan={_jid(0): ["sleep:60", "ok"]})
    p = subprocess.Popen(_args(cp, man, run, cache), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    deadline = time.time() + 60
    while time.time() < deadline:
        arms = list((run / "checkpoints" / "FAKE__d00" / "arms").glob("*.attempts.json")) \
            if (run / "checkpoints" / "FAKE__d00" / "arms").exists() else []
        if arms:
            break
        time.sleep(0.1)
    p.send_signal(signal.SIGTERM)
    out, _ = p.communicate(timeout=60)
    assert p.returncode == 75, out
    led = _ledger(run)
    assert led[_jid(0)]["state"] == "PENDING"
    assert led[_jid(0)]["attempts"][-1]["failure_class"] == "OPERATOR_INTERRUPT"
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["OPERATOR_INTERRUPT"]
    assert not (run / "scheduler" / "CIRCUIT_BREAKER.json").exists()
    rc, out = _sched(cp, man, run, cache)
    assert rc == 0, out
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["OPERATOR_INTERRUPT", None]


def test_scheduler_restart_closes_running_job(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=1)
    rc, _ = _sched(cp, man, run, cache, "--stop-after-jobs", "0", "--plan-only")
    led_dir = run / "scheduler" / "jobs"
    from phase3.scheduler import Job, Ledger
    c = json.loads(cp.read_text())
    jobs, _t = build_jobs(man, c["stages"]["acceptance"], c["scheduler"], cache)
    j = copy.deepcopy(jobs[0])
    j.state, j.attempts = "RUNNING", [{"n": 1, "pid": 999999}]
    Ledger(run).save(j)
    arms = run / "checkpoints" / "FAKE__d00" / "arms"
    arms.mkdir(parents=True)
    (arms / "seed01__80_20__SOURCE__F2__C1.attempts.json").write_text(
        json.dumps([{"attempt": 1, "state": "STARTED", "job_id": j.job_id}]))
    rc, out = _sched(cp, man, run, cache)
    assert rc == 0, out
    at = _ledger(run)[j.job_id]["attempts"]
    assert at[0]["failure_class"] == "KILLED_UNATTRIBUTED" and at[0]["scheduler_restart"]
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["KILLED_UNATTRIBUTED", None]
    assert led_dir.exists()


def test_formal_stage_refuses_test_hook_and_missing_acceptance(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=1)
    args = _args(cp, man, run, cache)
    args[args.index("acceptance")] = "pilot"
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    assert p.returncode != 0 and "test hook" in (p.stdout + p.stderr)
    args = args[:args.index("--runner-module")]
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env={**os.environ, "LEM2_COMMIT": "abc"})
    assert p.returncode != 0 and "acceptance record" in (p.stdout + p.stderr)


def test_excluded_dataset_refused(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=1)
    man.write_text("dataset\n" + C.PERMANENTLY_EXCLUDED[0] + "\n")
    rc, out = _sched(cp, man, run, cache, "--plan-only")
    assert rc != 0 and "permanently excluded" in out


@pytest.mark.skipif(os.environ.get("LEM2_OOM_DRILL") != "1", reason="kernel OOM drill: only inside a memory-limited "
                    "container (docker/phase3/remote_run_v3.sh oom_drill)")
def test_real_cgroup_oom_kill_opens_breaker(tmp_path):
    from phase3.resources import oom_kill_count
    assert oom_kill_count() is not None, "cgroup memory.events not readable"
    big = [{"name": n, "max_cells": m, "reservation_gib": 64} for n, m in (("S", 10**6), ("M", 10**7), ("L", 4 * 10**7),
                                                                          ("XL", None))]
    cp, man, run, cache = _setup(tmp_path, n_ds=30, plan={_jid(0): ["hog:4000", "ok"]},
                                 sched={"memory_tiers": big, "memory_budget_gib": 64})       # guard never fires
    rc, out = _sched(cp, man, run, cache)
    assert rc == 4, out
    br = json.loads((run / "scheduler" / "CIRCUIT_BREAKER.json").read_text())
    assert br["class"] == "OOM_KILLED" and br["cgroup"].get("events", {}).get("oom_kill", 0) >= 1
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["OOM_KILLED"]
    (tmp_path / "ack.json").write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "drill: 4 GB hog in "
                                                   "a 1 GB container", "action": "retry once"}))
    rc, out = _sched(cp, man, run, cache, "--diagnosis-ack", str(tmp_path / "ack.json"))
    assert rc == 0, out
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["OOM_KILLED", None]


def test_final_failure_in_skipped_budget_still_counts(tmp_path):
    # multi-budget job: F2 becomes RESOURCE_BLOCKED after its retry, then the job dies at F4; on the next launch F2
    # is skipped (checkpoint exists) and must still be reported as a task failure
    cp, man, run, cache = _setup(tmp_path, n_ds=30, plan={_jid(0): ["sigkill", "sigkill", "sigkill@F4", "ok"]})
    rc, out = _sched(cp, man, run, cache)
    for n in range(3):
        assert rc == 4, out
        br = json.loads((run / "scheduler" / "CIRCUIT_BREAKER.json").read_text())
        (tmp_path / "ack.json").write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "test"}))
        rc, out = _sched(cp, man, run, cache, "--diagnosis-ack", str(tmp_path / "ack.json"))
    assert rc == 1, out
    led = _ledger(run)[_jid(0)]
    assert led["state"] == "COMPLETE"
    assert any(f["arm_file"].startswith("seed01__80_20__SOURCE__F2__C1") for f in led["attempts"][-1]["final_failed_arms"])
    f4 = json.loads((run / "checkpoints" / "FAKE__d00" / "arms" / "seed01__80_20__SOURCE__F4__C1.attempts.json").read_text())
    assert [x["failure_class"] for x in f4] == ["KILLED_UNATTRIBUTED", None]
    pr = _progress(run)
    assert pr["tasks_failed"] == 1 and pr["tasks_complete"] == 29


def test_restart_stops_live_orphan_before_relaunch(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=1, plan={_jid(0): ["sleep:120", "ok"]})
    p = subprocess.Popen(_args(cp, man, run, cache), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    deadline, pid = time.time() + 60, None
    while time.time() < deadline and pid is None:
        led = _ledger(run) if (run / "scheduler" / "jobs").exists() else {}
        r = led.get(_jid(0))
        if r and r["state"] == "RUNNING" and _attempts_exist(run):
            pid = r["attempts"][-1]["pid"]
        time.sleep(0.1)
    assert pid
    p.kill()                                                 # scheduler dies, the job group survives (own session)
    p.communicate(timeout=30)
    from phase3.scheduler import orphan_alive
    assert orphan_alive(pid, _jid(0))
    rc, out = _sched(cp, man, run, cache)
    assert rc == 0, out
    assert not orphan_alive(pid, _jid(0))
    at = _ledger(run)[_jid(0)]["attempts"]
    assert at[0]["failure_class"] == "OPERATOR_INTERRUPT" and at[0]["orphan_was_alive"] is True
    assert [a["failure_class"] for a in _attempts(run, 0)] == ["OPERATOR_INTERRUPT", None]   # no retry consumed


def _attempts_exist(run):
    return (run / "checkpoints" / "FAKE__d00" / "arms" / "seed01__80_20__SOURCE__F2__C1.attempts.json").exists()


def test_asymmetric_execution_failure_is_not_a_parity_failure():
    from phase3.runner import parity_record
    ok = {"status": "OK"}
    blocked = {"status": "RESOURCE_BLOCKED: OOM_KILLED_AFTER_RETRY (attempts=2)", "failure_class": "OOM_KILLED"}
    timeout = {"status": "RESOURCE_BLOCKED: TIMEOUT>3600s", "failure_class": "ARM_TIMEOUT"}
    rec = parity_record({}, {"C1": ok, "F3": blocked, "F4": timeout}, ["C1", "F3", "F4"], {})
    assert rec["F3==C1"]["pass"] is None and rec["F3==C1"]["reason"].startswith("NOT_EVALUATED_EXECUTION_FAILURE")
    assert rec["F4==C1"]["pass"] is False and rec["F4==C1"]["reason"].startswith("ASYMMETRIC_BLOCK")  # V2 rule kept


def test_audit_refuses_out_containing_run(tmp_path):
    run = tmp_path / "a" / "run"
    run.mkdir(parents=True)
    p = subprocess.run([sys.executable, "-m", "phase3.checkpoint_audit", str(run), str(tmp_path / "a")], cwd=ROOT,
                       capture_output=True, text=True)
    assert p.returncode != 0 and "disjoint" in (p.stdout + p.stderr)


# ---------------------------------------------- hotfix 2026-12-11: kill between arm checkpoint and attempt end --
def test_reap_sigkill_after_arm_checkpoint_closes_attempt_from_checkpoint(tmp_path):
    """Reap path: the job is SIGKILLed after its arm checkpoint was written but before the attempt was closed. The
    attempt is closed from the checkpoint (outcome OK, no interruption class, no retry used), the job-level kill stays
    on record (breaker), and the resumed job reuses the arm: no second attempt, nothing recomputed."""
    cp, man, run, cache = _setup(tmp_path, n_ds=3, plan={_jid(0): ["sigkill_after_save", "ok"]})
    rc, out = _sched(cp, man, run, cache)
    assert rc == 4, out                                                   # an unattributed job kill still opens it
    led = _ledger(run)[_jid(0)]
    assert led["attempts"][-1]["failure_class"] == "KILLED_UNATTRIBUTED"
    assert led["attempts"][-1]["reconciled_arm_attempts"] == ["seed01__80_20__SOURCE__F2__C1.json"]
    assert led["attempts"][-1]["closed_arm_attempts"] == []
    assert led.get("unattributed_interruptions", 0) == 0                 # the kill hit an arm boundary
    att = _attempts(run, 0)
    assert len(att) == 1 and att[0]["state"] == "ENDED" and att[0]["outcome"] == "OK" and att[0]["failure_class"] is None
    assert att[0]["detail"]["job_interruption_class"] == "KILLED_UNATTRIBUTED"
    arm = run / "checkpoints" / "FAKE__d00" / "arms" / "seed01__80_20__SOURCE__F2__C1.json"
    sha = arm.read_bytes()
    br = json.loads((run / "scheduler" / "CIRCUIT_BREAKER.json").read_text())
    (tmp_path / "ack.json").write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "test", "action": "retry"}))
    rc, out = _sched(cp, man, run, cache, "--diagnosis-ack", str(tmp_path / "ack.json"))
    assert rc == 0, out
    assert _attempts(run, 0) == att and arm.read_bytes() == sha        # reused: no new attempt, no rewrite
    assert _progress(run)["tasks_failed"] == 0


def test_reap_program_error_after_arm_checkpoint_closes_attempt_from_checkpoint(tmp_path):
    cp, man, run, cache = _setup(tmp_path, n_ds=3, plan={_jid(0): ["fail_after_save"]})
    rc, out = _sched(cp, man, run, cache)
    led = _ledger(run)[_jid(0)]
    assert led["state"] == "FAILED" and led["attempts"][-1]["failure_class"] == "PROGRAM_ERROR", out
    assert led["attempts"][-1]["reconciled_arm_attempts"] == ["seed01__80_20__SOURCE__F2__C1.json"]
    att = _attempts(run, 0)
    assert len(att) == 1 and att[0]["outcome"] == "OK" and att[0]["detail"]["job_interruption_class"] == "PROGRAM_ERROR"
