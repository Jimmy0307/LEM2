"""V3.1 decision D3: a verified batch-deadline interruption does not consume an arm retry.

The launcher (docker/phase3/remote_run_v3.sh, run()) exports LEM2_BATCH_DEADLINE_EPOCH (launch time + the batch
limit, e.g. 86400 s for audit_v2) and LEM2_BATCH_DEADLINE_LOG=/out/BATCH_DEADLINES.jsonl into the container. When
`timeout` fired (container exit 124 = SIGTERM at the limit, 137 = SIGKILL after the -k grace) it appends one record:
  {"source": "LAUNCHER", "label", "deadline_epoch", "rc", "ended_epoch", "ended_utc", "commit"}

An interruption is classified BATCH_DEADLINE only when it is verified:
  * scheduler job attempts (V3.1 audit and pilot): the attempt recorded the batch deadline it ran under (scheduler
    launch), that deadline has passed, and a LAUNCHER record with exactly that deadline_epoch, rc 124 / 137 and
    ended_epoch >= deadline_epoch exists (a container OOM kill also exits 137, but before the deadline: not verified);
  * pre-V3.1 producer (legacy audit OUT; its arm attempts carry no deadline): an OPERATOR_FROM_LAUNCHER_LOG record
    transcribed by the operator from the launcher log (rc 124 / 137, label, ended_utc, launcher_log_sha256 of the log
    file it was read from), and the open attempt started before ended_utc.
Anything else keeps the V3 classification (KILLED_UNATTRIBUTED / INTERRUPTED_UNCLASSIFIED; both consume the retry).
BATCH_DEADLINE is not in armstore.RETRYABLE, so it never counts toward the arm retry limit; the attempt stays in the
attempt history, closed with this class and the matching record as detail. The graceful path (SIGTERM at the deadline
reaches the scheduler / runner first) was already OPERATOR_INTERRUPT, which never consumed a retry.
Nothing here extends a timeout or changes which outcome is final: finalized arms (TIMEOUT, caps, retry limit) are
never retried.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

CLASS = "BATCH_DEADLINE"
DEADLINE_RC = (124, 137)
ENV_EPOCH = "LEM2_BATCH_DEADLINE_EPOCH"
ENV_LOG = "LEM2_BATCH_DEADLINE_LOG"
LAUNCHER = "LAUNCHER"
OPERATOR = "OPERATOR_FROM_LAUNCHER_LOG"


def current_deadline():
    v = os.environ.get(ENV_EPOCH, "").strip()
    return int(v) if v.isdigit() else None


def deadline_reached(now=None) -> bool:
    d = current_deadline()
    return d is not None and (time.time() if now is None else now) >= d


def read_log(path=None) -> list:
    """Deadline-exit records (rc 124 / 137). Unreadable lines verify nothing and are skipped."""
    p = Path(path) if path else (Path(os.environ[ENV_LOG]) if os.environ.get(ENV_LOG) else None)
    if p is None or not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("rc") in DEADLINE_RC:
            out.append(r)
    return out


def _utc(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def verify_scheduled(attempt: dict, entries: list, now_epoch: float):
    """The matching LAUNCHER record for a scheduler job attempt killed together with its scheduler, else None."""
    dl = attempt.get("batch_deadline_epoch")
    if not isinstance(dl, int) or now_epoch < dl:
        return None
    return next((e for e in entries if e.get("source") == LAUNCHER and e.get("deadline_epoch") == dl
                 and isinstance(e.get("ended_epoch"), int) and e["ended_epoch"] >= dl), None)


def verify_legacy(started_utc, entries: list):
    """The matching operator record for an arm attempt a pre-V3.1 producer left open, else None."""
    st = _utc(started_utc)
    if st is None:
        return None
    for e in entries:
        end = _utc(e.get("ended_utc"))
        if e.get("source") == OPERATOR and end is not None and st < end and e.get("label") \
                and len(str(e.get("launcher_log_sha256", ""))) == 64:
            return e
    return None
