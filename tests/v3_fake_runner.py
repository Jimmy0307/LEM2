"""Fault-injection stand-in for phase3.runner (scheduler tests only; refused by the scheduler for pilot/full).

Accepts the runner's CLI. Behaviour per job attempt comes from RUN/fake_plan.json: {job_id: [b1, b2, ...]} where
b_i is used on launch i (last one repeats); default "ok". Behaviours:
  ok | fail (program error) | parity (PARITY_STOP) | sigkill (SIGKILL itself while an arm attempt is open)
  hog:MB (allocate MB and sleep) | sleep:S (sleep S seconds inside the arm; SIGTERM -> operator interrupt, exit 75)
  sigkill_after_save / fail_after_save (arm checkpoint written, then SIGKILL / program error before the attempt is
  closed: the save -> end window of phase3.runner.run_budget). As in phase3.runner, a saved arm is reused on resume.
The arm-attempt bookkeeping uses the real ArmStore, so retry / final-status semantics are the production ones.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import sys
import time
from pathlib import Path

from phase3.armstore import ArmStore
from phase3.exec_config import EXECUTION_VERSION, param_hashes
from phase3.orderings import budgets_for


class Stop(BaseException):
    pass


def _term(signum, frame):
    raise Stop()


def main():
    ap = argparse.ArgumentParser()
    for k in ("--out", "--datasets", "--seeds", "--protocols", "--orderings", "--budgets", "--cache", "--contract",
              "--evidence", "--task-log", "--job-id", "--job-log", "--retry-limit"):
        ap.add_argument(k, default="")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, _term)
    out, ds, seed, proto = Path(a.out), a.datasets, int(a.seeds), a.protocols
    plan = json.loads((out / "fake_plan.json").read_text()) if (out / "fake_plan.json").exists() else {}
    cnt = out / "fake_counts" / (hashlib.sha1(a.job_id.encode()).hexdigest()[:12] + ".n")
    cnt.parent.mkdir(parents=True, exist_ok=True)
    n = int(cnt.read_text()) if cnt.exists() else 0
    cnt.write_text(str(n + 1))
    beh = plan.get(a.job_id, ["ok"])
    b = beh[min(n, len(beh) - 1)]
    h = param_hashes()
    ident = {"params_sha256": h["params_sha256"], "execution_version": EXECUTION_VERSION, "evidence_mode": a.evidence}
    meta = json.loads((Path(a.cache) / "prepared" / (ds.replace(":", "__", 1) + ".json")).read_text())
    labels = [lab for lab, _k, _st in budgets_for(int(meta["full_features"]))]
    budgets = [x for x in a.budgets.split(",") if x] or labels
    final_failed, status, interrupted = [], "COMPLETE", False
    target = None                                  # "beh@LABEL": behaviour at that budget label; else first label run
    if "@" in b:
        b, target = b.split("@", 1)
    first = True
    try:
        for o in a.orderings.split(","):
            for lab in budgets:
                path = out / "checkpoints" / ds.replace(":", "__", 1) / f"seed{seed:02d}__{proto}__{o}__{lab}.json"
                if path.exists():                  # skipped on resume: still report its final arm failures
                    c1 = json.loads(path.read_text())["controls"]["C1"]
                    if c1.get("counts_as_task_failure"):
                        final_failed.append({"arm_file": f"{path.stem}__C1.json", "status": c1["status"]})
                    continue
                store = ArmStore(path, ident, a.job_id, int(a.retry_limit or 1))
                prev = store.load("C1")
                final, _cls = (None, None) if prev else store.decide("C1")
                act = b if ((target is None and first) or target == lab) else "ok"
                first = False
                arm_status = "OK"
                if prev:
                    arm_status = prev["entry"]["status"]
                elif final:
                    final_failed.append({"arm_file": store.path("C1").name, "status": final})
                    arm_status = final
                else:
                    store.start("C1")
                    if act in ("sigkill_after_save", "fail_after_save"):
                        store.save("C1", {"status": "OK", "failure_class": None, "attempts": store.summary("C1")})
                        if act == "fail_after_save":
                            raise RuntimeError("injected program error after the arm checkpoint")
                        os.kill(os.getpid(), signal.SIGKILL)
                    if act == "sigkill":
                        os.kill(os.getpid(), signal.SIGKILL)
                    if act.startswith("hog:"):
                        blob = bytearray(int(act[4:]) << 20)
                        for i in range(0, len(blob), 4096):
                            blob[i] = 1
                        time.sleep(60)
                    if act.startswith("sleep:"):
                        time.sleep(float(act[6:]))
                    if act == "fail":
                        raise RuntimeError("injected program error")
                    store.end("C1", "OK", None)
                    store.save("C1", {"status": "OK", "failure_class": None})
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({**ident, "dataset": ds, "seed": seed, "protocol": proto, "ordering": o,
                                            "budget": lab, "complete": True,
                                            "controls": {"C1": {"status": arm_status,
                                                                "counts_as_task_failure": bool(final)}}}))
                if act == "parity":
                    stop = out / "STOP" / (ds.replace(":", "__", 1) + ".json")
                    stop.parent.mkdir(parents=True, exist_ok=True)
                    stop.write_text("{}")
                    status = "PARITY_STOP: injected"
                    raise StopIteration
    except StopIteration:
        pass
    except Stop:
        interrupted = True
        for p in (out / "checkpoints" / ds.replace(":", "__", 1) / "arms").glob("*.attempts.json"):
            att = json.loads(p.read_text())
            if att and att[-1]["state"] == "STARTED" and att[-1].get("job_id") == a.job_id:
                att[-1].update(state="ENDED", outcome="INTERRUPTED", failure_class="OPERATOR_INTERRUPT")
                p.write_text(json.dumps(att))
        status = "INTERRUPTED_OPERATOR"
    except RuntimeError as exc:
        status = f"FAILED: {exc}"
    Path(a.job_log).parent.mkdir(parents=True, exist_ok=True)
    Path(a.job_log).write_text(json.dumps({"job_id": a.job_id, "status": status, "final_failed_arms": final_failed}))
    if interrupted:
        return 75
    return 0 if status == "COMPLETE" else 1


if __name__ == "__main__":
    sys.exit(main())
