"""V3.1 hotfix (2026-12-11): an arm attempt whose checkpoint was written before the process was killed is closed from
that checkpoint, never recorded as interrupted.

The runner persists an arm in two steps: ArmStore.save (arm checkpoint) and then ArmStore.end (closes the attempt).
A kill between the two (batch deadline, guard kill, container stop) leaves a complete arm checkpoint and an attempt
still STARTED. On resume the runner loads the arm and never touches that attempt again, so without this module the
scheduler closed it as interrupted (BATCH_DEADLINE / KILLED_UNATTRIBUTED / OPERATOR_INTERRUPT), a pre-V3.1 OUT kept it
open forever, and the attempt history contradicted the checkpoint (remote acceptance failure, 2026-12-11).

Evidence rule. ALL must hold, otherwise nothing is written and the attempt is left to the interruption path:
  attempt identity
    * the last attempt of <stem>__<arm>.attempts.json is STARTED, its number equals its position, and it belongs to
      the job being reconciled (or to no job, for the pre-V3.1 runner);
  checkpoint identity
    * <stem>__<arm>.json exists and parses; its "arm" is <arm>; its "ident" is a non-empty dict equal to the ident
      of every other arm checkpoint of the same budget (same run identity);
  the checkpoint was written by exactly this attempt
    * entry.attempts - taken by the runner while the attempt is open, just before ArmStore.save - has n = number of
      attempts, classes[:-1] = the classes of the earlier (closed) attempts, and None as the last class;
  integrity
    * the SHA-256 recorded is that of the very bytes checked, and the file still has it right before the write.
The attempt is then closed as ArmStore.end would have closed it: outcome = entry status, failure_class = entry
failure_class. The real end time was never recorded and is not reconstructed: no file mtime is used; ended_utc is the
reconciliation time and detail.ended_utc_source says so. Nothing is recomputed, no attempt is added, no closed attempt
is rewritten. A failed write (full disk, read-only) or a malformed file means "not reconciled", never an error.
Limit: the checkpoint carries no job token, so two jobs writing the same arm concurrently could not be told apart;
the scheduler never schedules two jobs on the same budget stem and kills a live orphan before reconciling.
This module is not a compute source (the compute fingerprint is unchanged).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .armstore import atomic_json

ENDED_UTC_SOURCE = "reconciliation time: the actual end was not recorded (killed between checkpoint and attempt end)"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(p: Path):
    """(bytes, sha256, parsed JSON) of one read, or None."""
    try:
        blob = p.read_bytes()
        return blob, hashlib.sha256(blob).hexdigest(), json.loads(blob)
    except (OSError, ValueError):
        return None


def _same_run(arm_p: Path, stem: str, ident: dict) -> bool:
    for q in arm_p.parent.glob(f"{stem}__*.json"):
        if q == arm_p or q.name.endswith(".attempts.json"):
            continue
        r = _read(q)
        if r is None or not isinstance(r[2], dict) or r[2].get("ident") != ident:
            return False
    return True


def reconcile_attempt(attempts_path: Path, job_id=None, kill_class=None):
    """Close the open attempt of one arm from its checkpoint when the evidence rule holds; return the arm checkpoint
    name, else None. job_id=None accepts any owner; "" only the pre-V3.1 runner (no job id)."""
    attempts_path = Path(attempts_path)
    base = attempts_path.name[:-len(".attempts.json")] if attempts_path.name.endswith(".attempts.json") else None
    if not base or "__" not in base:
        return None
    stem, arm = base.rsplit("__", 1)
    ra = _read(attempts_path)
    if ra is None or not isinstance(ra[2], list) or not ra[2]:
        return None
    att = ra[2]
    if not all(isinstance(a, dict) for a in att):          # malformed history: refuse, never crash
        return None
    last = att[-1]
    if last.get("state") != "STARTED" or last.get("attempt") != len(att):
        return None
    if job_id is not None and (last.get("job_id") or "") != job_id:
        return None
    arm_p = attempts_path.with_name(base + ".json")
    rc = _read(arm_p)
    if rc is None or not isinstance(rc[2], dict):
        return None
    _blob, sha, rec = rc
    ident, entry = rec.get("ident"), rec.get("entry")
    if rec.get("arm") != arm or not isinstance(ident, dict) or not ident or not isinstance(entry, dict) \
            or "status" not in entry:
        return None
    summ = entry.get("attempts")
    classes = summ.get("classes") if isinstance(summ, dict) else None
    if not (isinstance(classes, list) and summ.get("n") == len(att) == len(classes) and classes[-1] is None
            and classes[:-1] == [a.get("failure_class") for a in att[:-1]]):
        return None
    if not _same_run(arm_p, stem, ident):
        return None
    again = _read(arm_p)                                  # unchanged since it was checked
    again_att = _read(attempts_path)
    if again is None or again[1] != sha or again_att is None or again_att[1] != ra[1]:
        return None
    last.update(state="ENDED", ended_utc=_now(), outcome=entry["status"], failure_class=entry.get("failure_class"),
                detail={"reconciled_from_checkpoint": arm_p.name, "checkpoint_sha256": sha,
                        "end_unrecorded": True, "ended_utc_source": ENDED_UTC_SOURCE,
                        "job_interruption_class": kill_class})
    try:
        atomic_json(attempts_path, att)
    except OSError:                                       # could not close: the caller's interruption path decides
        return None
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
