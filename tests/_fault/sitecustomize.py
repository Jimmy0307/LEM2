"""Test-only deterministic fault injection (tests/_fault is put on PYTHONPATH only by tests that set LEM2_TEST_FAULT).

LEM2_TEST_FAULT="<point>:<n>:<marker>" freezes the process (SIGSTOP) right after the n-th ArmStore.<point> call in that
process and writes <marker> (JSON: pid, point, arm and attempts file names). The test then kills the frozen process
group, which places a container kill exactly at that point:
  after_start  the arm attempt is open and its checkpoint is not written (an interruption mid-arm);
  after_save   the arm checkpoint is written but its attempt is still open (the save -> end window of the runner).
It fires once per marker; without LEM2_TEST_FAULT nothing is patched.
"""
import json
import os
import signal

_SPEC = os.environ.get("LEM2_TEST_FAULT", "")
if _SPEC:
    _point, _nth, _marker = _SPEC.split(":", 2)
    _nth = int(_nth)
    from phase3 import armstore as _A

    _count = [0]

    def _hit(store, arm):
        _count[0] += 1
        if _count[0] != _nth:
            return
        try:
            fd = os.open(_marker + ".claim", os.O_CREAT | os.O_EXCL | os.O_WRONLY)   # one process only, ever
        except FileExistsError:
            return
        os.close(fd)
        tmp = _marker + ".tmp"
        with open(tmp, "w") as fh:
            json.dump({"pid": os.getpid(), "point": _point, "arm_file": store.path(arm).name,
                       "attempts_file": store.attempts_path(arm).name}, fh)
        os.replace(tmp, _marker)
        os.kill(os.getpid(), signal.SIGSTOP)

    if _point == "after_save":
        _orig_save = _A.ArmStore.save

        def _save(self, arm, entry):
            _orig_save(self, arm, entry)
            _hit(self, arm)

        _A.ArmStore.save = _save
    elif _point == "after_start":
        _orig_start = _A.ArmStore.start

        def _start(self, arm):
            _orig_start(self, arm)
            _hit(self, arm)

        _A.ArmStore.start = _start
    else:
        raise SystemExit(f"LEM2_TEST_FAULT: unknown point {_point!r}")
