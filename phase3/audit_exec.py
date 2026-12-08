"""V3.1 resource-aware audit execution: the sampled budgets as budget-level jobs of the V3 scheduler.

Reuses phase3.scheduler unchanged in behaviour (memory tiers, admission control, process-group RSS guard, OOM circuit
breaker, operator stop, persistent job ledger, orphan recovery). Audit-specific choices, all recorded in the report:
* one job = one sampled budget (dataset, seed, protocol, ordering, budget label) - the job ids are unique per budget,
  so no budget is ever run by two jobs; finished budgets are skipped from their checkpoints (scheduler scan);
* workers default to 1 (the pre-V3.1 audit was sequential); --workers N admits more jobs only within the contract's
  memory budget and tier caps (a lower --memory-budget-gib may be given, never a higher one);
* the task stop rule is not applied (the sequential audit had none): resource outcomes are reported, not stopping;
* the frozen per-arm timeout and the contract job timeout are unchanged; no timeout is extended;
* after every finished job the budget's V2/V3 comparison is persisted (audit_state.persist_budget_evidence).
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from . import audit_state as S
from .orderings import budgets_for
from .scheduler import Job, Scheduler, dataset_shape, task_id, tier_for
from .stage_profile import ENV as PROFILE_ENV


def audit_job_id(e) -> str:
    return f'AUDIT__{task_id(e["dataset"], int(e["seed"]), e["protocol"])}__{e["ordering"]}__{e["budget"]}'


class AuditScheduler(Scheduler):
    def __init__(self, a, contract, budgets, out: Path, attempt_id: str):
        super().__init__(a, contract, "audit")
        self.budgets = budgets
        self.out = out
        self.attempt_id = attempt_id
        self.by_job = {audit_job_id(e): e for e in budgets}
        self.finished = {}

    def build_jobs(self):
        jobs = []
        for e in self.budgets:
            rows, nfeat = dataset_shape(e["dataset"], self.a.cache)
            k = next((kk for lab, kk, _st in budgets_for(nfeat) if lab == e["budget"]), None)
            if k is None:
                k = nfeat
            name, res = tier_for(rows, k, e["dataset"], self.sched)
            tid = task_id(e["dataset"], int(e["seed"]), e["protocol"])
            jobs.append(Job(audit_job_id(e), tid, e["dataset"], int(e["seed"]), e["protocol"], [e["ordering"]],
                            [e["budget"]], rows, k, name, res, rows * (k + 2)))
        if len({j.job_id for j in jobs}) != len(jobs):
            raise S.AuditRefused("duplicate budget in the audit sample")
        return jobs, sorted({j.task_id for j in jobs})

    def on_job_end(self, job, cls):
        if job.job_id not in self.by_job:
            return
        if job.state == "COMPLETE":
            S.persist_budget_evidence(self.out, self.by_job[job.job_id], self.attempt_id)
        self.finished[job.job_id] = {"state": job.state, "failure_class": cls, "utc": S.now()}
        S.atomic_json(self.out / "RECOMPUTE_PROGRESS.json",
                      {"attempt_id": self.attempt_id, "total_samples": len(self.budgets),
                       "finished_jobs_this_attempt": len(self.finished), "jobs": self.finished})


def audit_contract(contract: dict, evidence: str, workers: int, memory_budget_gib: float | None) -> tuple[dict, dict]:
    c = copy.deepcopy(contract)
    policy = {"workers": workers, "memory_budget_gib": float(c["scheduler"]["memory_budget_gib"]),
              "stop_rule": "NOT_APPLIED (audit reports resource outcomes; the pre-V3.1 sequential audit had none)",
              "arm_timeout_seconds": c["limits"]["arm_timeout_seconds"],
              "job_timeout_seconds": c["limits"]["job_timeout_seconds"]}
    if memory_budget_gib is not None:
        if memory_budget_gib > policy["memory_budget_gib"]:
            raise S.AuditRefused(f"--memory-budget-gib {memory_budget_gib} exceeds the contract budget "
                                 f"{policy['memory_budget_gib']}")
        policy["memory_budget_gib"] = c["scheduler"]["memory_budget_gib"] = float(memory_budget_gib)
    c["scheduler"]["workers"] = workers
    c["limits"]["max_failed_task_fraction"] = 1.0
    c["stages"]["audit"] = {"seeds": [], "protocols": [], "orderings": [], "evidence": evidence}
    return c, policy


def run_budgets(out: Path, manifest: dict, contract_path: str, contract: dict, cache: str, *, workers: int,
                memory_budget_gib, profile: bool, remote: bool, attempt_id: str, order="light_first",
                stop_after_jobs=0, diagnosis_ack="", requeue_failed=False) -> dict:
    v3 = out / "sample_v3"
    v3.mkdir(parents=True, exist_ok=True)
    (v3 / "scheduler").mkdir(parents=True, exist_ok=True)
    c, policy = audit_contract(contract, manifest["evidence_mode"], workers, memory_budget_gib)
    a = SimpleNamespace(run=str(v3), cache=cache, contract=str(Path(contract_path).resolve()), manifest="",
                        order=order, shuffle_seed=0, workers=workers, stop_after_jobs=stop_after_jobs,
                        diagnosis_ack=diagnosis_ack, plan_only=False, job_unit="",
                        runner_module="phase3.stage_profile" if profile else "phase3.runner")
    sch = AuditScheduler(a, c, manifest["budgets"], out, attempt_id)
    requeued = requeue_failed_jobs(out, sch, manifest, attempt_id) if requeue_failed else []
    sch.extra_env = {"LEM2_PHASE3_REMOTE": "1" if remote else "0"}
    if profile:
        sch.extra_env[PROFILE_ENV] = str(out / "stage_profile")
    rc = sch.execute()
    jobs = {}
    for e in manifest["budgets"]:
        p = sch.ledger.path(audit_job_id(e))
        jobs[audit_job_id(e)] = json.loads(p.read_text()) if p.exists() else {"state": "NOT_LAUNCHED", "attempts": []}
    merge_runner_logs(v3, sch, manifest)
    return {"scheduler_exit": rc, "policy": policy, "jobs": jobs, "runner_module": a.runner_module, "requeued": requeued}



def requeue_failed_jobs(out: Path, sch: Scheduler, manifest: dict, attempt_id: str) -> list:
    """Operator decision (--requeue-failed-jobs): FAILED budget jobs become PENDING again. The job attempt history and
    its unattributed-interruption counter are kept, finalized arm checkpoints (TIMEOUT, cap, retry limit) are loaded by
    the runner and never retried, PARITY_STOP / SKIPPED_STOPPED_LINE jobs are never re-queued."""
    done = []
    for e in manifest["budgets"]:
        p = sch.ledger.path(audit_job_id(e))
        if not p.exists():
            continue
        rec = json.loads(p.read_text())
        if rec["state"] != "FAILED":
            continue
        rec["attempts"].append({"n": len(rec["attempts"]) + 1, "source": "AUDIT_OPERATOR_REQUEUE", "utc": S.now(),
                                "audit_attempt": attempt_id, "previous_state": "FAILED"})
        rec["state"] = "PENDING"
        S.atomic_json(p, rec)
        done.append(audit_job_id(e))
    if done:
        S.append_ledger(out, {"event": "REQUEUE", "attempt_id": attempt_id, "utc": S.now(), "jobs": done})
    return done


def merge_runner_logs(v3: Path, sch: Scheduler, manifest: dict):
    """sample_v3/RUN_LOG.json: the runner task logs of the audit jobs in sample order (pre-V3.1 file, kept)."""
    log = []
    for e in manifest["budgets"]:
        p = v3 / "scheduler" / "runner_logs" / f"{sch._fn(SimpleNamespace(job_id=audit_job_id(e)))}.json"
        if p.exists():
            log += [{**r, "audit_job": audit_job_id(e)} for r in json.loads(p.read_text())]
    S.atomic_json(v3 / "RUN_LOG.json", log)


def job_tail(v3: Path, job_id: str, n=1000) -> str:
    p = v3 / "scheduler" / "stdio" / f"{Scheduler._fn(SimpleNamespace(job_id=job_id))}.out"
    if not p.exists():
        return ""
    data = p.read_bytes()[-n:]
    return data.decode("utf-8", "replace")


def job_failure_classes(jobs: dict) -> Counter:
    return Counter(at.get("failure_class") or ("OK" if at.get("returncode") == 0 else at.get("source", "NONE"))
                   for j in jobs.values() for at in j.get("attempts", []))
