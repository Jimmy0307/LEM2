"""Resource-aware budget-level job scheduler for Phase 3 V3 (Amendment A5; replaces spark_driver for dispatch).

One TASK = (dataset, seed, protocol) exactly as in V2 (task ids and the stage task count are unchanged; the 5% stop
rule keeps the task denominator). One JOB = one runner process for a task restricted to (ordering, budget) when
job_unit = "budget" (or to an ordering / the whole task for the coarser units). Science per budget is unchanged.

Resource model (contract v3 "scheduler"):
* memory tiers: each job gets a reservation from its tier (rows x (k + 2) cells; per-dataset overrides allowed);
* admission: a job starts only if the sum of reservations of running jobs plus its own fits memory_budget_gib,
  the worker count allows it and its tier is below its concurrency cap (heavy-job throttling);
* process-group budget: every job runs in its own session / process group; the scheduler samples the RSS of the
  whole group. If the sum over all groups of max(RSS, reservation) exceeds the budget, the job with the largest
  overrun is killed (MEMORY_GUARD_KILLED) before the kernel OOM killer acts; its retry gets the next tier;
* OOM circuit breaker: a SIGKILL that the scheduler did not send (cgroup oom_kill counter grew, or unattributed)
  opens the breaker: no new job is admitted, running jobs drain, a diagnosis bundle is written and the scheduler
  exits 4. It continues only with --diagnosis-ack FILE naming the breaker id; the killed arm gets one retry
  (armstore retry limit), after which it is recorded as RESOURCE_BLOCKED and counted as a task failure.
* operator stop (SIGTERM/SIGINT): admission stops, running jobs get SIGTERM (they close the running arm attempt as
  OPERATOR_INTERRUPT and exit 75), then SIGKILL after a grace period; nothing is counted as a failure; exit 75.
* stop rule: failed tasks / stage tasks_total > max_failed_task_fraction, evaluated after every job, from the
  persisted job ledger (identical decision in one run and across resumes); exit 3.

usage: python -m phase3.scheduler --contract C --stage S --manifest M --run R --cache CACHE
       [--order light_first|cost_desc|shuffled] [--shuffle-seed N] [--workers N] [--stop-after-jobs N]
       [--diagnosis-ack FILE] [--plan-only]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import signal
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import config as C
from . import batch_deadline as BD
from .attempt_reconcile import reconcile_job
from .armstore import atomic_json, close_open_attempts
from .exec_config import EXECUTION_VERSION, param_hashes
from .loader import frozen_meta
from .orderings import budgets_for
from .resources import cgroup_memory, group_pids, group_rss_bytes, oom_kill_count

GIB = 1 << 30
EXIT_STOP_RULE, EXIT_BREAKER, EXIT_OPERATOR = 3, 4, 75
RETRYABLE_JOB = ("OOM_KILLED", "MEMORY_GUARD_KILLED", "JOB_TIMEOUT", "KILLED_UNATTRIBUTED")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def task_id(dataset, seed, protocol):
    return f'{dataset.replace(":", "__", 1)}__seed{seed:02d}__{protocol}'


def dataset_shape(dataset, cache):
    p = Path(cache) / "prepared" / (dataset.replace(":", "__", 1) + ".json")
    if p.exists():
        m = json.loads(p.read_text())
        return int(m["fixed_cohort_rows"]), int(m["full_features"])
    m = frozen_meta(dataset)
    return int(float(m["used_rows"])), int(m["original_features"])


@dataclass
class Job:
    job_id: str
    task_id: str
    dataset: str
    seed: int
    protocol: str
    orderings: list
    budgets: list
    rows: int
    width: int
    tier: str
    reservation_gib: float
    cost: int
    state: str = "PENDING"
    attempts: list = field(default_factory=list)
    unattributed_interruptions: int = 0
    tier_bumps: int = 0


def tier_for(rows, width, dataset, sched):
    tiers = sched["memory_tiers"]
    name = None
    if dataset in sched.get("tier_overrides", {}):
        name = sched["tier_overrides"][dataset]
    else:
        cells = rows * (width + 2)
        for t in tiers:
            if t["max_cells"] is None or cells <= t["max_cells"]:
                name = t["name"]
                break
        floor = next((f["tier"] for f in sched.get("row_floors", []) if rows >= f["min_rows"]), None)
        if floor and [t["name"] for t in tiers].index(floor) > [t["name"] for t in tiers].index(name):
            name = floor
    res = next(t["reservation_gib"] for t in tiers if t["name"] == name)
    return name, float(res)


def job_groups(unit, orderings, labels, nfeat):
    """(orderings, budget labels, width) per job. Budget unit: one job per applicable budget; the NOT_APPLICABLE
    labels (no model, status-only checkpoint) ride with the FULL job of the same ordering."""
    if unit == "task":
        return [(list(orderings), [lab for lab, _k, _st in labels], nfeat)]
    if unit == "ordering":
        return [([o], [lab for lab, _k, _st in labels], nfeat) for o in orderings]
    na = [lab for lab, _k, st in labels if st != "APPLICABLE"]
    out = []
    for o in orderings:
        for lab, k, st in labels:
            if st != "APPLICABLE":
                continue
            out.append(([o], [lab] + (na if lab == "FULL" else []), k))
    return out


def build_jobs(manifest, stage, sched, cache):
    ds = [r["dataset"] for r in csv.DictReader(open(manifest, encoding="utf-8"))]
    bad = [d for d in ds if d in C.PERMANENTLY_EXCLUDED]
    if bad:
        raise SystemExit(f"manifest contains permanently excluded datasets: {bad}")
    jobs, tasks = [], []
    for d in ds:
        rows, nfeat = dataset_shape(d, cache)
        labels = budgets_for(nfeat)
        full_tier, _ = tier_for(rows, nfeat, d, sched)
        unit = sched.get("job_unit_by_tier", {}).get(full_tier, sched.get("job_unit", "budget"))
        for s in stage["seeds"]:
            for p in stage["protocols"]:
                tid = task_id(d, s, p)
                tasks.append(tid)
                for ords, buds, k in job_groups(unit, stage["orderings"], labels, nfeat):
                    name, res = tier_for(rows, k, d, sched)
                    jid = tid if unit == "task" else tid + "__" + "+".join(ords) + "__" + "+".join(buds)
                    jobs.append(Job(jid, tid, d, s, p, ords, buds, rows, k, name, res, rows * (k + 2)))
    return jobs, tasks


def order_jobs(jobs, order, seed, sched):
    rank = {t["name"]: i for i, t in enumerate(sched["memory_tiers"])}
    if order == "cost_desc":
        return sorted(jobs, key=lambda j: (-j.cost, j.job_id))
    if order == "shuffled":
        out = sorted(jobs, key=lambda j: j.job_id)
        random.Random(seed).shuffle(out)
        return out
    return sorted(jobs, key=lambda j: (rank[j.tier], j.cost, j.job_id))          # light_first


class Ledger:
    """Persistent per-job state (scheduler/jobs/<job_id>.json); the single source for resume and the stop rule."""

    def __init__(self, run):
        self.dir = Path(run) / "scheduler" / "jobs"
        self.dir.mkdir(parents=True, exist_ok=True)

    def path(self, jid):
        return self.dir / (hashlib.sha1(jid.encode()).hexdigest()[:10] + "__" + jid[-120:] + ".json")

    def load(self, job: Job):
        p = self.path(job.job_id)
        if p.exists():
            rec = json.loads(p.read_text())
            job.state = rec["state"]
            job.attempts = rec["attempts"]
            job.unattributed_interruptions = rec.get("unattributed_interruptions", 0)
            job.tier_bumps = rec.get("tier_bumps", 0)
            job.tier, job.reservation_gib = rec.get("tier", job.tier), rec.get("reservation_gib", job.reservation_gib)

    def save(self, job: Job):
        atomic_json(self.path(job.job_id), asdict(job))


def checkpoint_done(run, job: Job, run_ident: dict) -> bool:
    base = Path(run) / "checkpoints" / job.dataset.replace(":", "__", 1)
    for o in job.orderings:
        for b in job.budgets:
            p = base / f"seed{job.seed:02d}__{job.protocol}__{o}__{b}.json"
            if not p.exists():
                return False
            rec = json.loads(p.read_text())
            if not rec.get("complete") or any(rec.get(k) != v for k, v in run_ident.items()):
                return False
    return True


def checkpoint_failed_arms(run, job: Job) -> list:
    """Arms recorded as task failures (RESOURCE_BLOCKED after the retry limit) in this job's budget checkpoints.
    Read from disk so the stop rule sees them whether the budget ran in this attempt or was skipped on resume."""
    base = Path(run) / "checkpoints" / job.dataset.replace(":", "__", 1)
    out = []
    for o in job.orderings:
        for b in job.budgets:
            p = base / f"seed{job.seed:02d}__{job.protocol}__{o}__{b}.json"
            if not p.exists():
                continue
            try:
                rec = json.loads(p.read_text())
            except ValueError:
                continue
            for arm, e in sorted(rec.get("controls", {}).items()):
                if e.get("counts_as_task_failure"):
                    out.append({"arm_file": f"{p.stem}__{arm}.json", "status": e.get("status")})
    return out


def _merge_failed(*lists):
    seen, out = set(), []
    for lst in lists:
        for x in lst or []:
            if x.get("arm_file") not in seen:
                seen.add(x.get("arm_file"))
                out.append(x)
    return out


def orphan_alive(pgid, job_id) -> bool:
    """True if process group pgid still has a member whose command line carries this job id (guards pid reuse)."""
    if not pgid:
        return False
    for pid in group_pids(int(pgid)):
        try:
            if job_id.encode() in Path(f"/proc/{pid}/cmdline").read_bytes():
                return True
        except OSError:
            continue
    return False


class Scheduler:
    def __init__(self, a, contract, stage_name):
        self.a = a
        self.contract = contract
        self.stage_name = stage_name
        self.stage = contract["stages"][stage_name]
        self.sched = contract["scheduler"]
        self.limits = contract["limits"]
        self.run = Path(a.run)
        self.ledger = Ledger(self.run)
        self.budget_gib = float(self.sched["memory_budget_gib"])
        self.workers = int(a.workers or self.sched["workers"])
        self.running = {}                       # pid -> dict(job, proc, start, res, peak, killed_by)
        self.stop_requested = None
        self.stop_sent_at = None
        self.events = []
        self.oom0 = oom_kill_count()
        self.extra_env = {}                     # V3.1 audit: explicit child environment (remote flag, profiling)

    # ---------------------------------------------------------------- hooks --
    def build_jobs(self):
        """Job set of this run (V3.1: overridden by the checkpoint audit for its fixed sample of budgets)."""
        return build_jobs(self.a.manifest, self.stage, self.sched, self.a.cache)

    def on_job_end(self, job: Job, cls):
        """Called after every reaped job attempt (V3.1: the audit persists per-budget comparison evidence)."""

    # -------------------------------------------------------------- helpers --
    def log_event(self, kind, **kw):
        ev = {"utc": _now(), "kind": kind, **kw}
        self.events.append(ev)
        with open(self.run / "scheduler" / "EVENTS.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, default=str) + "\n")

    def breaker_path(self):
        return self.run / "scheduler" / "CIRCUIT_BREAKER.json"

    def failed_tasks(self, jobs):
        bad = set()
        for j in jobs:
            if j.state in ("FAILED", "PARITY_STOP") or any(at.get("final_failed_arms") for at in j.attempts):
                bad.add(j.task_id)
        return bad

    def stop_rule(self, jobs, tasks_total):
        bad = self.failed_tasks(jobs)
        limit = float(self.limits["max_failed_task_fraction"]) * tasks_total
        return len(bad) > limit, len(bad), limit

    def tier_bump(self, job: Job):
        names = [t["name"] for t in self.sched["memory_tiers"]]
        i = names.index(job.tier)
        if i + 1 < len(names):
            job.tier = names[i + 1]
            job.reservation_gib = float(self.sched["memory_tiers"][i + 1]["reservation_gib"])
        else:
            job.reservation_gib = min(self.budget_gib, job.reservation_gib * 2)
        job.tier_bumps += 1

    def admissible(self, job: Job):
        reserved = sum(r["res"] for r in self.running.values())
        if len(self.running) >= self.workers:
            return False
        if reserved + job.reservation_gib > self.budget_gib + 1e-9:
            return False
        cap = self.sched.get("max_concurrent", {}).get(job.tier)
        if cap is not None and sum(1 for r in self.running.values() if r["job"].tier == job.tier) >= cap:
            return False
        return True

    # --------------------------------------------------------------- launch --
    def launch(self, job: Job):
        sd = self.run / "scheduler"
        cmd = [sys.executable, "-m", self.a.runner_module, "--out", str(self.run), "--datasets", job.dataset,
               "--seeds", str(job.seed), "--protocols", job.protocol, "--orderings", ",".join(job.orderings),
               "--budgets", ",".join(job.budgets), "--cache", self.a.cache, "--contract", self.a.contract,
               "--evidence", self.stage["evidence"], "--task-log", str(sd / "runner_logs" / f"{self._fn(job)}.json"),
               "--job-id", job.job_id, "--job-log", str(sd / "job_logs" / f"{self._fn(job)}.json"),
               "--retry-limit", str(self.sched.get("oom_retry_limit", 1))]
        env = dict(os.environ, PYTHONHASHSEED="0", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1", **self.extra_env)
        (sd / "stdio").mkdir(parents=True, exist_ok=True)
        (sd / "job_logs").mkdir(parents=True, exist_ok=True)
        (sd / "job_logs" / f"{self._fn(job)}.json").unlink(missing_ok=True)     # never read a previous attempt's log
        out = open(sd / "stdio" / f"{self._fn(job)}.out", "ab")
        proc = subprocess.Popen(cmd, env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        job.state = "RUNNING"
        job.attempts.append({"n": len(job.attempts) + 1, "started_utc": _now(), "pid": proc.pid, "tier": job.tier,
                             "reservation_gib": job.reservation_gib, "oom_kill_before": oom_kill_count(),
                             "batch_deadline_epoch": BD.current_deadline()})
        self.ledger.save(job)
        self.running[proc.pid] = {"job": job, "proc": proc, "start": time.time(), "res": job.reservation_gib,
                                  "peak": 0, "killed_by": None, "out": out}
        self.log_event("START", job=job.job_id, tier=job.tier, reservation_gib=job.reservation_gib)

    @staticmethod
    def _fn(job):
        return hashlib.sha1(job.job_id.encode()).hexdigest()[:10]

    # ------------------------------------------------------------- monitor --
    def sample(self):
        for pid, r in self.running.items():
            rss = group_rss_bytes(pid)
            r["rss"] = rss
            r["peak"] = max(r["peak"], rss)
        used = sum(max(r.get("rss", 0) / GIB, r["res"]) for r in self.running.values())
        if used > self.budget_gib and self.running:
            over = max(self.running.items(), key=lambda kv: kv[1].get("rss", 0) / GIB - kv[1]["res"])
            pid, r = over
            if r.get("rss", 0) / GIB > r["res"] and r["killed_by"] is None:
                r["killed_by"] = "MEMORY_GUARD_KILLED"
                self.log_event("MEMORY_GUARD_KILL", job=r["job"].job_id, rss_gib=r["rss"] / GIB, reservation=r["res"],
                               used_gib=used, budget_gib=self.budget_gib)
                self._kill(pid, signal.SIGKILL)
        timeout = float(self.limits["job_timeout_seconds"])
        for pid, r in self.running.items():
            if r["killed_by"] is None and time.time() - r["start"] > timeout:
                r["killed_by"] = "JOB_TIMEOUT"
                self.log_event("JOB_TIMEOUT_KILL", job=r["job"].job_id)
                self._kill(pid, signal.SIGKILL)

    @staticmethod
    def _kill(pgid, sig):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            pass

    def reap(self, jobs, tasks_total):
        finished = []
        for pid, r in list(self.running.items()):
            rc = r["proc"].poll()
            if rc is None:
                continue
            self._kill(pid, signal.SIGKILL)            # no stray children of the group survive the job
            r["out"].close()
            finished.append(self._classify(r, rc))
            del self.running[pid]
        return finished

    def _classify(self, r, rc):
        job: Job = r["job"]
        at = job.attempts[-1]
        jl = self.run / "scheduler" / "job_logs" / f"{self._fn(job)}.json"
        rec = json.loads(jl.read_text()) if jl.exists() else {}
        oom_now = oom_kill_count()
        at.update(ended_utc=_now(), returncode=rc, wall_seconds=round(time.time() - r["start"], 2),
                  peak_group_rss_gib=round(r["peak"] / GIB, 4), oom_kill_after=oom_now,
                  job_log_status=rec.get("status"),
                  final_failed_arms=_merge_failed(rec.get("final_failed_arms"), checkpoint_failed_arms(self.run, job)))
        cls = None
        if rc == 0:
            job.state = "COMPLETE"
        elif rc == EXIT_OPERATOR or (rc < 0 and r["killed_by"] == "OPERATOR_INTERRUPT"):
            job.state, cls = "PENDING", "OPERATOR_INTERRUPT"
        elif rc < 0:
            if r["killed_by"] in ("MEMORY_GUARD_KILLED", "JOB_TIMEOUT"):
                cls = r["killed_by"]
            elif rc == -signal.SIGKILL and at.get("oom_kill_before") is not None and oom_now is not None \
                    and oom_now > at["oom_kill_before"]:
                cls = "OOM_KILLED"
            else:
                cls = "KILLED_UNATTRIBUTED"
            job.state = "PENDING"
        elif str(rec.get("status", "")).startswith("PARITY_STOP"):
            job.state = "PARITY_STOP"
        else:
            job.state = "FAILED"
            cls = "PROGRAM_ERROR"
        at["failure_class"] = cls
        stems = [f"seed{job.seed:02d}__{job.protocol}__{o}__{b}" for o in job.orderings for b in job.budgets]
        reconciled = [] if rc == 0 else reconcile_job(self.run, job.dataset, stems, job.job_id, cls or job.state)
        if reconciled:                                  # arm finished, its attempt end was never recorded (hotfix)
            at["reconciled_arm_attempts"] = reconciled
        if cls in RETRYABLE_JOB or cls == "OPERATOR_INTERRUPT":
            closed = close_open_attempts(self.run, job.dataset, stems, job.job_id, cls,
                                         {"returncode": rc, "peak_group_rss_gib": at["peak_group_rss_gib"]})
            at["closed_arm_attempts"] = closed
            if cls in RETRYABLE_JOB:
                if not closed and not reconciled:           # a kill at an arm boundary stays attributed to the arm
                    job.unattributed_interruptions += 1
                    if job.unattributed_interruptions > int(self.sched.get("oom_retry_limit", 1)):
                        job.state = "FAILED"
                        at["failure_class"] = cls + "_OUTSIDE_ARMS_AFTER_RETRY"
                if cls in ("MEMORY_GUARD_KILLED", "OOM_KILLED") and job.state == "PENDING":
                    self.tier_bump(job)
        self.ledger.save(job)
        self.log_event("END", job=job.job_id, state=job.state, failure_class=cls, rc=rc)
        return job, cls

    # ---------------------------------------------------------------- main --
    def open_breaker(self, job, cls):
        bid = hashlib.sha1(f"{job.job_id}{_now()}".encode()).hexdigest()[:12]
        rec = {"breaker_id": bid, "opened_utc": _now(), "trigger_job": job.job_id, "class": cls,
               "trigger_attempt": job.attempts[-1], "cgroup": cgroup_memory(),
               "running_jobs": [{"job": r["job"].job_id, "tier": r["job"].tier, "reservation_gib": r["res"],
                                 "rss_gib": r.get("rss", 0) / GIB} for r in self.running.values()],
               "memory_budget_gib": self.budget_gib, "workers": self.workers,
               "next_step": "diagnose (cgroup events, job stdio, arm attempts), then rerun with --diagnosis-ack FILE "
                            "where FILE is JSON {breaker_id, diagnosis, action}; the killed arm is retried once"}
        atomic_json(self.breaker_path(), rec)
        self.log_event("BREAKER_OPEN", **{k: rec[k] for k in ("breaker_id", "trigger_job", "class")})

    def progress(self, jobs, tasks, final=False, arms=False):
        st = Counter(j.state for j in jobs)
        bad = self.failed_tasks(jobs)
        by_task = {}
        for j in jobs:
            by_task.setdefault(j.task_id, []).append(j.state)
        complete = sum(1 for t, v in by_task.items() if t not in bad and all(s == "COMPLETE" for s in v))
        rec = {"utc": _now(), "stage": self.stage_name, "execution_version": EXECUTION_VERSION,
               "tasks_total": len(tasks), "tasks_complete": complete, "tasks_failed": len(bad),
               "task_failure_fraction": len(bad) / max(1, len(tasks)),
               "stop_rule_limit_tasks": float(self.limits["max_failed_task_fraction"]) * len(tasks),
               "jobs_total": len(jobs), "jobs_by_state": dict(st),
               "budget_job_failure_rate": st.get("FAILED", 0) / max(1, len(jobs)),
               "running": [{"job": r["job"].job_id, "tier": r["job"].tier, "rss_gib": round(r.get("rss", 0) / GIB, 3),
                            "seconds": round(time.time() - r["start"])} for r in self.running.values()],
               "reserved_gib": sum(r["res"] for r in self.running.values()), "memory_budget_gib": self.budget_gib,
               "breaker_open": self.breaker_path().exists(), "stop_requested": self.stop_requested, "final": final}
        if final or arms:                             # full arm scan is O(arm files): not every poll
            self.arm_cache = arm_metrics(self.run)
        rec.update(getattr(self, "arm_cache", {}))
        atomic_json(self.run / "scheduler" / "PROGRESS.json", rec)
        return rec

    def write_task_logs(self, jobs):
        by_task = {}
        for j in jobs:
            by_task.setdefault(j.task_id, []).append(j)
        d = self.run / "task_logs"
        d.mkdir(parents=True, exist_ok=True)
        bad = self.failed_tasks(jobs)
        for tid, js in by_task.items():
            if any(j.state in ("PENDING", "RUNNING") for j in js):
                continue
            states = [j.state for j in js]
            st = "COMPLETE" if all(s == "COMPLETE" for s in states) else next(s for s in states if s != "COMPLETE")
            if tid in bad and st == "COMPLETE":
                st = "FAILED: RESOURCE_BLOCKED_AFTER_RETRY"     # every job ran, but an arm is a final task failure
            j0 = js[0]
            atomic_json(d / f"{tid}.json", [{"dataset": j0.dataset, "seed": j0.seed, "protocol": j0.protocol,
                                            "status": st, "jobs": {j.job_id: j.state for j in js}}])

    def execute(self):
        a, sched = self.a, self.sched
        jobs, tasks = self.build_jobs()
        if a.plan_only:
            plan = Counter((j.tier, j.reservation_gib) for j in jobs)
            print(json.dumps({"tasks": len(tasks), "jobs": len(jobs),
                              "by_tier": {f"{k[0]}:{k[1]}": v for k, v in sorted(plan.items())}}))
            return 0
        hashes = param_hashes()
        run_ident = {"params_sha256": hashes["params_sha256"], "execution_version": EXECUTION_VERSION,
                     "evidence_mode": self.stage["evidence"]}
        for j in jobs:
            self.ledger.load(j)
            if j.state == "RUNNING":                  # the scheduler itself died while this job ran
                self._recover_running(j)
            if j.state == "PENDING" and checkpoint_done(self.run, j, run_ident):
                j.state = "COMPLETE"
                j.attempts.append({"n": len(j.attempts) + 1, "source": "CHECKPOINT_SCAN", "utc": _now(),
                                   "final_failed_arms": checkpoint_failed_arms(self.run, j)})
                self.ledger.save(j)
        stopped = {p.stem for p in (self.run / "STOP").glob("*.json")} if (self.run / "STOP").exists() else set()
        if self.breaker_path().exists():
            if not a.diagnosis_ack:
                print(json.dumps({"refused": "circuit breaker open", "breaker": str(self.breaker_path())}))
                return EXIT_BREAKER
            ack = json.loads(Path(a.diagnosis_ack).read_text())
            br = json.loads(self.breaker_path().read_text())
            if ack.get("breaker_id") != br["breaker_id"] or not str(ack.get("diagnosis", "")).strip():
                raise SystemExit("diagnosis ack does not match the open breaker or has no diagnosis text")
            hist = self.run / "scheduler" / "breaker_history"
            hist.mkdir(parents=True, exist_ok=True)
            atomic_json(hist / f"{br['breaker_id']}.json", {**br, "ack": ack, "closed_utc": _now()})
            self.breaker_path().unlink()
            self.log_event("BREAKER_CLOSED", breaker_id=br["breaker_id"])
        hit, nbad, limit = self.stop_rule(jobs, len(tasks))
        if hit:
            self.progress(jobs, tasks, final=True)
            print(json.dumps({"stop_rule": True, "failed_tasks": nbad, "limit": limit}))
            return EXIT_STOP_RULE
        order = order_jobs([j for j in jobs if j.state == "PENDING"], a.order, a.shuffle_seed, sched)
        if a.stop_after_jobs:
            order = order[:a.stop_after_jobs]
        signal.signal(signal.SIGTERM, self._on_signal)
        signal.signal(signal.SIGINT, self._on_signal)
        last_sample = last_prog = last_arms = 0.0
        breaker = False
        stop_hit = False
        operator_pending = False
        while order or self.running:
            self._operator_stop_step()
            for job, cls in self.reap(jobs, len(tasks)):
                self.on_job_end(job, cls)
                if cls == "OPERATOR_INTERRUPT":
                    operator_pending = True           # stays PENDING for the next scheduler invocation
                if cls in ("OOM_KILLED", "KILLED_UNATTRIBUTED") and not breaker:
                    breaker = True
                    self.open_breaker(job, cls)
                if job.state == "PENDING" and cls in RETRYABLE_JOB:
                    order.append(job)                 # retry (guard kill / timeout) re-enters the queue, bigger tier
                if job.state == "PARITY_STOP":
                    stopped.add(job.dataset.replace(":", "__", 1))
                hit, nbad, limit = self.stop_rule(jobs, len(tasks))
                if hit and not stop_hit:
                    stop_hit = True
                    self.log_event("STOP_RULE", failed_tasks=nbad, limit=limit)
            if time.time() - last_sample >= float(sched.get("rss_sample_seconds", 2)):
                self.sample()
                last_sample = time.time()
            if not (breaker or stop_hit or self.stop_requested):
                i = 0
                while i < len(order):
                    job = order[i]
                    if job.dataset.replace(":", "__", 1) in stopped:
                        job.state = "SKIPPED_STOPPED_LINE"
                        self.ledger.save(job)
                        order.pop(i)
                        continue
                    if job.state != "PENDING":
                        order.pop(i)
                        continue
                    if self.admissible(job):
                        order.pop(i)
                        self.launch(job)
                        continue
                    i += 1
                if order and not self.running and not any(self.admissible(j) for j in order):
                    raise SystemExit(f"no pending job fits the memory budget ({self.budget_gib} GiB): "
                                     f"{order[0].job_id} needs {order[0].reservation_gib} GiB")
            else:
                order = [j for j in order if j.state == "PENDING"] if not self.running else order
                if not self.running:
                    break
            if time.time() - last_prog >= float(sched.get("progress_seconds", 30)):
                self.progress(jobs, tasks, arms=time.time() - last_arms >= float(sched.get("arm_metrics_seconds", 600)))
                last_arms = time.time() if time.time() - last_arms >= float(sched.get("arm_metrics_seconds", 600)) else last_arms
                last_prog = time.time()
            time.sleep(float(sched.get("poll_seconds", 1)))
        self.write_task_logs(jobs)
        prog = self.progress(jobs, tasks, final=True)
        summary = {**prog, "events": len(self.events), "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest(),
                   **hashes, "commit": os.environ.get("LEM2_COMMIT", ""), "image": os.environ.get("LEM2_PHASE3_IMAGE", ""),
                   "order": a.order, "workers": self.workers, "runner_module": a.runner_module,
                   "job_unit_override": a.job_unit}
        atomic_json(self.run / "scheduler" / f"SCHEDULER_SUMMARY_{int(time.time())}.json", summary)
        print(json.dumps({k: summary[k] for k in ("tasks_total", "tasks_complete", "tasks_failed", "jobs_by_state",
                                                  "breaker_open")}))
        if self.stop_requested or operator_pending:
            return EXIT_OPERATOR
        if breaker:
            return EXIT_BREAKER
        if stop_hit:
            return EXIT_STOP_RULE
        return int(prog["tasks_failed"] > 0)

    def _on_signal(self, signum, frame):
        """Only records the request; the main loop fans out SIGTERM, keeps reaping and escalates after the grace."""
        self.stop_requested = self.stop_requested or signal.Signals(signum).name

    def _operator_stop_step(self):
        if not self.stop_requested:
            return
        grace = float(self.sched.get("operator_grace_seconds", 120))
        if self.stop_sent_at is None:
            self.stop_sent_at = time.time()
            self.log_event("OPERATOR_STOP", signal=self.stop_requested, batch_deadline_epoch=BD.current_deadline(),
                           at_or_after_batch_deadline=BD.deadline_reached())
        for pid, r in self.running.items():         # also reaches jobs launched while the signal was pending
            if r.get("term_sent") is None:
                r["killed_by"] = r["killed_by"] or "OPERATOR_INTERRUPT"
                r["term_sent"] = time.time()
                self._kill(pid, signal.SIGTERM)
            elif time.time() - r["term_sent"] > grace and r["proc"].poll() is None:
                self._kill(pid, signal.SIGKILL)

    def _recover_running(self, j: Job):
        """Ledger says RUNNING: the scheduler died. A still-alive orphan group of this job is stopped first (SIGTERM,
        grace, SIGKILL) so the job is never run twice concurrently; it is an orchestrator interruption
        (OPERATOR_INTERRUPT, no retry consumed). A dead group is an unclassified kill (KILLED_UNATTRIBUTED), unless
        the launcher verified that the batch deadline killed it (BATCH_DEADLINE, decision D3: no retry consumed;
        see phase3.batch_deadline)."""
        pgid = j.attempts[-1].get("pid") if j.attempts else None
        alive = orphan_alive(pgid, j.job_id)
        if alive:
            self._kill(int(pgid), signal.SIGTERM)
            deadline = time.time() + float(self.sched.get("operator_grace_seconds", 120))
            while time.time() < deadline and orphan_alive(pgid, j.job_id):
                time.sleep(0.2)
            while orphan_alive(pgid, j.job_id):
                self._kill(int(pgid), signal.SIGKILL)
                time.sleep(0.2)
        ev = None if alive or not j.attempts else BD.verify_scheduled(j.attempts[-1], BD.read_log(), time.time())
        cls = "OPERATOR_INTERRUPT" if alive else BD.CLASS if ev else "KILLED_UNATTRIBUTED"
        detail = {"scheduler_restart": True, "orphan_was_alive": alive, **({"batch_deadline": ev} if ev else {})}
        stems = [f"seed{j.seed:02d}__{j.protocol}__{o}__{b}" for o in j.orderings for b in j.budgets]
        reconciled = reconcile_job(self.run, j.dataset, stems, j.job_id, cls)          # checkpoint already written
        j.attempts[-1].update(failure_class=cls, ended_utc=_now(), **detail,
                              **({"reconciled_arm_attempts": reconciled} if reconciled else {}))
        close_open_attempts(self.run, j.dataset, stems, j.job_id, cls, detail)
        j.state = "PENDING"
        self.ledger.save(j)
        self.log_event("RECOVER_RUNNING", job=j.job_id, orphan_was_alive=alive, failure_class=cls)


def arm_metrics(run) -> dict:
    """Arm failure rate by class and scientific completeness over the arm checkpoints written so far."""
    cls, total = Counter(), 0
    for p in Path(run).glob("checkpoints/*/arms/*.json"):
        if p.name.endswith(".attempts.json"):
            continue
        try:
            e = json.loads(p.read_text())["entry"]
        except (OSError, ValueError, KeyError):
            continue
        total += 1
        cls[e.get("failure_class") or "OK"] += 1
    ok = cls.get("OK", 0)
    return {"arms_recorded": total, "arms_by_class": dict(cls),
            "arm_failure_rate": (total - ok - cls.get("SCIENTIFIC_CAP", 0)) / max(1, total),
            "scientific_completeness": ok / max(1, total - cls.get("SCIENTIFIC_CAP", 0)),
            "scientific_completeness_incl_design_cap": ok / max(1, total)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--contract", required=True)
    ap.add_argument("--stage", required=True, choices=("acceptance", "pilot", "full"))
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--order", default=None, choices=("light_first", "cost_desc", "shuffled"))
    ap.add_argument("--shuffle-seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--stop-after-jobs", type=int, default=0, help="acceptance resume test: launch only N jobs")
    ap.add_argument("--diagnosis-ack", default="")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--job-unit", default="", choices=("", "budget", "ordering", "task"),
                    help="override the contract's job granularity for every tier (execution only; recorded)")
    ap.add_argument("--runner-module", default="phase3.runner", help="tests only (fault injection); refused for pilot/full")
    a = ap.parse_args(argv)
    if a.runner_module != "phase3.runner" and a.stage in ("pilot", "full"):
        raise SystemExit("--runner-module is a test hook; formal stages always run phase3.runner")
    contract = json.loads(Path(a.contract).read_text())
    hashes = param_hashes()
    if contract["params_sha256"] != hashes["params_sha256"] or \
            contract.get("scientific_params_sha256") != hashes["scientific_params_sha256"]:
        raise SystemExit("contract was frozen for different analysis parameters")
    if contract.get("execution_version") != EXECUTION_VERSION:
        raise SystemExit(f"contract is for execution version {contract.get('execution_version')!r}, code is {EXECUTION_VERSION}")
    if a.stage in ("pilot", "full"):
        raise SystemExit("diagnostic candidate: formal pilot/full disabled")
    if a.stage in ("pilot", "full") and not a.plan_only:
        acc = Path(contract["acceptance_record"])
        rec = json.loads(acc.read_text()) if acc.exists() else {}
        want = {"status": "ACCEPTANCE_PASS", "params_sha256": hashes["params_sha256"],
                "execution_version": EXECUTION_VERSION, "commit": os.environ.get("LEM2_COMMIT", ""),
                "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest()}
        bad = {k: rec.get(k) for k, v in want.items() if rec.get(k) != v or not v}
        if bad:
            raise SystemExit(f"formal compute refused: acceptance record does not match this commit/params/contract: {bad}")
    stage = contract["stages"][a.stage]
    if stage["evidence"] != C.ROW_EVIDENCE_BY_STAGE[a.stage]:
        raise SystemExit(f"refused: contract evidence={stage['evidence']!r} for {a.stage}")
    a.order = a.order or contract["scheduler"].get("order", "light_first")
    if a.job_unit:
        contract["scheduler"] = {**contract["scheduler"], "job_unit": a.job_unit, "job_unit_by_tier": {}}
    Path(a.run).mkdir(parents=True, exist_ok=True)
    (Path(a.run) / "scheduler").mkdir(parents=True, exist_ok=True)
    return Scheduler(a, contract, a.stage).execute()


if __name__ == "__main__":
    raise SystemExit(main())
