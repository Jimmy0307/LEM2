"""V3.1 hotfix (2026-12-11): an arm attempt whose checkpoint was written before the process was killed is closed from
that checkpoint, never recorded as interrupted.

The runner persists an arm in two steps: ArmStore.save (arm checkpoint) and then ArmStore.end (closes the attempt).
A kill between the two (batch deadline, guard kill, container stop) leaves a complete arm checkpoint and an attempt
still STARTED. On resume the runner loads the arm and never touches that attempt again, so without this module the
scheduler closed it as interrupted (BATCH_DEADLINE / KILLED_UNATTRIBUTED / OPERATOR_INTERRUPT), a pre-V3.1 OUT kept it
open forever, and the attempt history contradicted the checkpoint (remote acceptance failure, 2026-12-11).

Evidence rule (all must hold, otherwise the attempt is left to the interruption path unchanged):
  * the last attempt of <stem>__<arm>.attempts.json is STARTED;
  * <stem>__<arm>.json exists and parses, and its entry.attempts summary - which the runner takes while the attempt
    is open, just before ArmStore.save - has n equal to the number of attempts and None as the last class, i.e. it
    was written by this very attempt;
  * the attempt belongs to the job being reconciled (or to no job, for the pre-V3.1 runner).
The attempt is then closed exactly as ArmStore.end would have closed it (outcome = entry status, failure_class =
entry failure_class), with ended_utc taken from the checkpoint file's mtime and a detail record (checkpoint name and
SHA-256, end_unrecorded, the class of the kill that hit the job). Nothing is recomputed, no attempt is added, no
closed attempt is rewritten. This module is not a compute source (the compute fingerprint is unchanged).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .armstore import atomic_json


def _utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def reconcile_attempt(attempts_path: Path, job_id=None, kill_class=None):
    """Close the open attempt of one arm from its checkpoint when the evidence rule holds; return the arm checkpoint
    name, else None. job_id=None accepts any owner; "" only the pre-V3.1 runner (no job id)."""
    attempts_path = Path(attempts_path)
    try:
        att = json.loads(attempts_path.read_text())
    except (OSError, ValueError):
        return None
    if not att or att[-1].get("state") != "STARTED":
        return None
    if job_id is not None and (att[-1].get("job_id") or "") != job_id:
        return None
    arm_p = attempts_path.with_name(attempts_path.name[:-len(".attempts.json")] + ".json")
    try:
        entry = json.loads(arm_p.read_text())["entry"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    summ = entry.get("attempts") if isinstance(entry, dict) else None
    classes = summ.get("classes") if isinstance(summ, dict) else None
    if not (isinstance(classes, list) and summ.get("n") == len(att) and classes and classes[-1] is None
            and "status" in entry):
        return None
    att[-1].update(state="ENDED", ended_utc=_utc(arm_p.stat().st_mtime), outcome=entry["status"],
                   failure_class=entry.get("failure_class"),
                   detail={"reconciled_from_checkpoint": arm_p.name, "checkpoint_sha256": _sha(arm_p),
                           "end_unrecorded": True, "ended_utc_source": "arm checkpoint mtime",
                           "job_interruption_class": kill_class, "reconciled_utc": _utc(datetime.now().timestamp())})
    atomic_json(attempts_path, att)
    return arm_p.name


def reconcile_job(run, dataset: str, stems, job_id: str, kill_class: str) -> list:
    """Scheduler side, before the job's open attempts are closed as interrupted."""
    d = Path(run) / "checkpoints" / dataset.replace(":", "__", 1) / "arms"
    done = []
    for stem in stems:
        for p in sorted(d.glob(f"{stem}__*.attempts.json")):
            name = reconcile_attempt(p, job_id, kill_class)
            if name:
                done.append(name)
    return done


def reconcile_tree(run, job_id=None, kill_class=None) -> list:
    """Every open attempt under run/checkpoints (pre-V3.1 OUT adoption: job_id="")."""
    return [n for p in sorted(Path(run).glob("checkpoints/*/arms/*.attempts.json"))
            for n in [reconcile_attempt(p, job_id, kill_class)] if n]
