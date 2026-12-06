"""Arm-level atomic checkpoints and attempt history (Phase 3 V3, Amendment A5).

Layout (under the V2 per-dataset checkpoint directory, invisible to the V2 ``checkpoints/*/*.json`` globs):
    checkpoints/<ds>/arms/<budget-stem>__<arm>.json           completed arm (entry + identity), atomic
    checkpoints/<ds>/arms/<budget-stem>__<arm>.attempts.json  attempt history, atomic rewrite

Attempt states: STARTED -> ENDED(outcome, failure_class). An attempt left STARTED was interrupted; the scheduler
closes it with the class it observed (OOM_KILLED, MEMORY_GUARD_KILLED, JOB_TIMEOUT, OPERATOR_INTERRUPT,
KILLED_UNATTRIBUTED); a runner that finds it still open closes it as INTERRUPTED_UNCLASSIFIED.
Retry policy (decision Q4): OPERATOR_INTERRUPT never consumes a retry; every other interruption class does. After
``retry_limit`` retries (default 1, i.e. 2 attempts) the arm is final: resource classes become a recorded
RESOURCE_BLOCKED status that also counts as a task failure for the stop rule; INTERRUPTED_UNCLASSIFIED becomes a
program error (job FAILED).
"""
from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path

RETRYABLE = ("OOM_KILLED", "MEMORY_GUARD_KILLED", "JOB_TIMEOUT", "KILLED_UNATTRIBUTED", "INTERRUPTED_UNCLASSIFIED")
RESOURCE_FINAL = {"OOM_KILLED": "RESOURCE_BLOCKED: OOM_KILLED_AFTER_RETRY",
                  "MEMORY_GUARD_KILLED": "RESOURCE_BLOCKED: MEMORY_GUARD_AFTER_RETRY",
                  "JOB_TIMEOUT": "RESOURCE_BLOCKED: JOB_TIMEOUT_AFTER_RETRY",
                  "KILLED_UNATTRIBUTED": "RESOURCE_BLOCKED: KILLED_UNATTRIBUTED_AFTER_RETRY"}


class ResumeRefused(RuntimeError):
    pass


class InterruptedTwice(RuntimeError):
    """An arm was interrupted beyond the retry limit without any resource classification (program error)."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, default=_default))
    tmp.replace(path)


def _default(o):
    import numpy as np
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (np.ndarray, tuple, set)):
        return list(o)
    raise TypeError(type(o))


def failure_class(status: str):
    """Classification of an arm status written by the runner itself."""
    if status == "OK":
        return None
    if "NOT_ATTEMPTED" in status:
        return "SCIENTIFIC_CAP"                 # exact reduct over MAX_EXACT_FEATURES (design limit, unchanged)
    if "TIMEOUT>" in status:
        return "ARM_TIMEOUT"
    if status.endswith("MEMORY") or "MEMORY (global" in status:
        return "MEMORY_ERROR"
    for cls, st in RESOURCE_FINAL.items():
        if status.startswith(st):
            return cls
    return "OTHER"


class ArmStore:
    def __init__(self, budget_path: Path, ident: dict, job_id: str = "", retry_limit: int = 1):
        self.dir = Path(budget_path).parent / "arms"
        self.stem = Path(budget_path).stem
        self.ident = ident
        self.job_id = job_id
        self.retry_limit = int(retry_limit)

    def path(self, arm):
        return self.dir / f"{self.stem}__{arm}.json"

    def attempts_path(self, arm):
        return self.dir / f"{self.stem}__{arm}.attempts.json"

    def load(self, arm):
        p = self.path(arm)
        if not p.exists():
            return None
        rec = json.loads(p.read_text())
        if rec.get("ident") != self.ident:
            diff = sorted(k for k in set(rec.get("ident", {})) | set(self.ident)
                          if rec.get("ident", {}).get(k) != self.ident.get(k))
            raise ResumeRefused(f"arm checkpoint {p.name} was written under a different identity: {diff}")
        return rec

    def save(self, arm, entry: dict):
        atomic_json(self.path(arm), {"ident": self.ident, "arm": arm, "entry": entry})

    def attempts(self, arm) -> list:
        p = self.attempts_path(arm)
        return json.loads(p.read_text()) if p.exists() else []

    def _write_attempts(self, arm, att):
        atomic_json(self.attempts_path(arm), att)

    def decide(self, arm):
        """Close a stale open attempt, then return (None, None) to run, or (final_status, final_class)."""
        att = self.attempts(arm)
        if att and att[-1]["state"] == "STARTED":
            att[-1].update(state="ENDED", ended_utc=_now(), outcome="INTERRUPTED",
                           failure_class="INTERRUPTED_UNCLASSIFIED")
            self._write_attempts(arm, att)
        counted = [a for a in att if a.get("failure_class") in RETRYABLE]
        if len(counted) > self.retry_limit:
            last = counted[-1]["failure_class"]
            if last in RESOURCE_FINAL:
                return f"{RESOURCE_FINAL[last]} (attempts={len(att)})", last
            raise InterruptedTwice(f"arm {self.stem}__{arm} interrupted {len(counted)} times without a resource "
                                   f"classification")
        return None, None

    def start(self, arm):
        att = self.attempts(arm)
        att.append({"attempt": len(att) + 1, "state": "STARTED", "started_utc": _now(), "job_id": self.job_id,
                    "pid": os.getpid(), "host": socket.gethostname()})
        self._write_attempts(arm, att)

    def end(self, arm, outcome: str, fclass):
        att = self.attempts(arm)
        if att and att[-1]["state"] == "STARTED":
            att[-1].update(state="ENDED", ended_utc=_now(), outcome=outcome, failure_class=fclass)
            self._write_attempts(arm, att)

    def summary(self, arm) -> dict:
        att = self.attempts(arm)
        return {"n": len(att), "classes": [a.get("failure_class") for a in att]}


def close_open_attempts(run: Path, dataset: str, stems, job_id: str, fclass: str, detail: dict) -> list:
    """Scheduler side: close every attempt this job left open, with the interruption class it observed."""
    closed = []
    d = Path(run) / "checkpoints" / dataset.replace(":", "__", 1) / "arms"
    for stem in stems:
        for p in sorted(d.glob(f"{stem}__*.attempts.json")):
            att = json.loads(p.read_text())
            if att and att[-1]["state"] == "STARTED" and att[-1].get("job_id") == job_id:
                att[-1].update(state="ENDED", ended_utc=_now(), outcome="INTERRUPTED", failure_class=fclass,
                               detail=detail)
                atomic_json(p, att)
                closed.append(p.name)
    return closed
