"""V3.1 stage-level observability: wall / CPU time and peak RSS per computation stage, per arm (opt-in).

Enabled by running the runner through this module (``python -m phase3.stage_profile <runner args>``) with
LEM2_STAGE_PROFILE_DIR set; the checkpoint audit does this by default (--no-stage-profile disables it). The profiler
only wraps functions at their existing call sites at run time (module attributes): no compute source changes, no
checkpoint field changes (records go to <dir>/<host>_<pid>.jsonl, never into checkpoints), and identical outputs
(tests/test_phase3_v31_stage_profile.py compares profiled and plain runs field by field).

Events (JSON lines, flushed at once so a kill keeps everything written before it):
  S  stage start      {stage, budget, arm, depth, t}
  E  stage end        {stage, budget, arm, wall, cpu, self_wall, rss_start_mb, rss_end_mb, peak_rss_mb, status}
                      status = OK or the exception type (e.g. _Timeout for the frozen arm timeout,
                      OperatorInterrupt for SIGTERM, MemoryError) - timing is recorded for timed-out stages too
  H  heartbeat        {stack:[{stage, budget, arm, elapsed}], rss_mb} every HEARTBEAT_S seconds while any stage
                      is open, so a SIGKILL leaves a lower bound for the stage it interrupted.
Peak RSS is sampled every SAMPLE_S seconds (plus at start / end) for every open stage; stages shorter than the
sampling interval report max(start, end).
"""
from __future__ import annotations

import json
import os
import resource
import socket
import sys
import threading
import time
from pathlib import Path

ENV = "LEM2_STAGE_PROFILE_DIR"
SAMPLE_S = float(os.environ.get("LEM2_STAGE_PROFILE_SAMPLE_S", "0.05"))
HEARTBEAT_S = float(os.environ.get("LEM2_STAGE_PROFILE_HEARTBEAT_S", "30"))
_PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096

# (module, attribute or Class.method, stage). Requested stages: data loading and layout, discretization, local
# exact reduct, global exact reduct, greedy reduct, LEM2 induction, rule-context construction, rule matching,
# conflict-policy resolution, rule-table generation, checkpoint persistence (+ scoring, arm and budget totals).
TARGETS = (
    ("phase3.runner", "load_cached", "data_loading"), ("phase3.runner", "load_full", "data_loading"),
    ("phase3.runner", "make_layout", "layout"), ("phase3.runner", "_budget_layout", "layout"),
    ("phase3.runner", "types_for", "layout"), ("phase3.runner", "order_features", "layout"),
    ("fedrs.discretize", "fit_method", "discretization"), ("fedrs.discretize", "apply_cuts", "discretization"),
    ("phase3.controls", "BudgetDisc.clients", "discretization"),
    ("phase3.fast.induce", "select_minimum_reduct_fast", "local_exact_reduct"),
    ("phase3.fast.induce", "select_minimum_reduct", "local_exact_reduct"),
    ("phase3.runner", "exact_global_reduct", "global_exact_reduct"),
    ("phase3.runner", "global_input_key", "global_exact_reduct"),
    ("phase3.controls", "greedy_pos_iter", "greedy_reduct"), ("phase3.controls", "greedy_pos", "greedy_reduct"),
    ("phase3.controls", "induce_lem2_on_reduct", "lem2_induction"),
    ("phase3.fast.induce", "induce_lem2_on_reduct", "lem2_induction"),
    ("phase3.controls", "union_rules", "rule_context"), ("phase3.controls", "build_context", "rule_context"),
    ("phase3.controls", "SupportBitsets", "rule_context"),
    ("phase3.controls", "majority_class_from_clients", "rule_context"),
    ("phase3.controls", "match_matrix", "rule_matching"), ("phase3.controls", "variant_matrix", "rule_matching"),
    ("phase3.controls", "candidate_profile", "rule_matching"),
    ("phase3.controls", "candidate_strings", "rule_matching"),
    ("phase3.controls", "resolve_policies", "conflict_resolution"),
    ("phase3.controls", "resolve_scalable", "conflict_resolution"),
    ("phase3.controls", "scores", "scoring"),
    ("phase3.controls", "rule_table", "rule_table"),
    ("phase3.runner", "_atomic", "checkpoint_persistence"),
    ("phase3.armstore", "ArmStore.save", "checkpoint_persistence"),
    ("phase3.armstore", "ArmStore._write_attempts", "checkpoint_persistence"),
    ("phase3.runner", "evidence_frame", "checkpoint_persistence"),
)
STAGES = tuple(dict.fromkeys(t[2] for t in TARGETS))


def rss_mb() -> float:
    try:
        with open("/proc/self/statm") as fh:
            return int(fh.read().split()[1]) * _PAGE / 1048576.0
    except OSError:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


class Profiler:
    def __init__(self, path: Path, sample_s=SAMPLE_S, heartbeat_s=HEARTBEAT_S):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        self.stack = []                      # frames: dict(stage, t0, c0, child, peak, rss0, budget, arm)
        self.ctx = {"budget": "", "arm": ""}
        self.lock = threading.Lock()
        self.sample_s, self.heartbeat_s = sample_s, heartbeat_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sampler, name="stage-profile", daemon=True)
        self.write({"ev": "P", "pid": os.getpid(), "host": socket.gethostname(), "argv": sys.argv[1:],
                    "sample_s": sample_s, "heartbeat_s": heartbeat_s, "t": time.time()})
        self._thread.start()

    def write(self, rec):
        os.write(self.fd, (json.dumps(rec, default=str) + "\n").encode())

    def _sampler(self):
        last_hb = time.time()
        while not self._stop.wait(self.sample_s):
            r = rss_mb()
            with self.lock:
                for f in self.stack:
                    f["peak"] = max(f["peak"], r)
                due = self.stack and time.time() - last_hb >= self.heartbeat_s
                stack = [{"stage": f["stage"], "budget": f["budget"], "arm": f["arm"],
                          "elapsed": round(time.perf_counter() - f["t0"], 3)} for f in self.stack] if due else None
            if due:
                self.write({"ev": "H", "t": time.time(), "rss_mb": round(r, 1), "stack": stack})
                last_hb = time.time()

    def enter(self, stage):
        r = rss_mb()
        f = {"stage": stage, "t0": time.perf_counter(), "c0": time.process_time(), "child": 0.0, "child_cpu": 0.0, "peak": r,
             "rss0": r, "budget": self.ctx["budget"], "arm": self.ctx["arm"]}
        with self.lock:
            self.stack.append(f)
            depth = len(self.stack)
        self.write({"ev": "S", "stage": stage, "budget": f["budget"], "arm": f["arm"], "depth": depth, "t": time.time()})
        return f

    def leave(self, f, status):
        wall, cpu, r = time.perf_counter() - f["t0"], time.process_time() - f["c0"], rss_mb()
        with self.lock:
            if self.stack and self.stack[-1] is f:
                self.stack.pop()
            elif f in self.stack:
                self.stack.remove(f)
            if self.stack:
                self.stack[-1]["child"] += wall
                self.stack[-1]["child_cpu"] += cpu
                self.stack[-1]["peak"] = max(self.stack[-1]["peak"], f["peak"], r)
        self.write({"ev": "E", "stage": f["stage"], "budget": f["budget"], "arm": f["arm"], "wall": round(wall, 6),
                    "cpu": round(cpu, 6), "self_wall": round(wall - f["child"], 6),
                    "self_cpu": round(cpu - f["child_cpu"], 6), "rss_start_mb": round(f["rss0"], 1),
                    "rss_end_mb": round(r, 1), "peak_rss_mb": round(max(f["peak"], r), 1), "status": status})

    def wrap(self, fn, stage):
        prof = self

        def wrapper(*args, **kwargs):
            f = prof.enter(stage)
            status = "OK"
            try:
                return fn(*args, **kwargs)
            except BaseException as exc:        # timeouts / interrupts are recorded, then re-raised unchanged
                status = type(exc).__name__
                raise
            finally:
                prof.leave(f, status)
        wrapper.__wrapped__ = fn
        wrapper.__name__ = getattr(fn, "__name__", stage)
        return wrapper

    def close(self):
        self._stop.set()
        self._thread.join(timeout=2)
        os.close(self.fd)


def _wrap_context(prof, runner):
    """Arm / budget context: the arm frame wraps _run_one_arm (its store carries the budget stem)."""
    one_arm, run_budget = runner._run_one_arm, runner.run_budget

    def run_one_arm(control, full, layout, feats, cont, cat, cond, timeout, disc, store, *rest, **kw):
        prev = dict(prof.ctx)
        prof.ctx.update(budget=store.stem, arm=control)
        try:
            return prof.wrap(one_arm, "arm_total")(control, full, layout, feats, cont, cat, cond, timeout, disc,
                                                    store, *rest, **kw)
        finally:
            prof.ctx.update(prev)

    def budget(full, base, ordering, ordered, k, seed, timeout, path, *rest, **kw):
        prev = dict(prof.ctx)
        prof.ctx.update(budget=Path(path).stem, arm="")
        try:
            return prof.wrap(run_budget, "budget_total")(full, base, ordering, ordered, k, seed, timeout, path,
                                                         *rest, **kw)
        finally:
            prof.ctx.update(prev)
    runner._run_one_arm, runner.run_budget = run_one_arm, budget

    from .armstore import ArmStore
    for meth in ("save", "_write_attempts"):          # arm persistence happens after the arm frame: attribute it
        inner = getattr(ArmStore, meth)

        def persisted(self, arm, payload, _inner=inner):
            prev = dict(prof.ctx)
            prof.ctx.update(budget=self.stem, arm=arm)
            try:
                return _inner(self, arm, payload)
            finally:
                prof.ctx.update(prev)
        setattr(ArmStore, meth, persisted)


def install(out_dir) -> Profiler:
    """Wrap every target in place (idempotent per process). Returns the active profiler."""
    import importlib
    global _ACTIVE
    if _ACTIVE is not None:
        return _ACTIVE
    prof = Profiler(Path(out_dir) / f"{socket.gethostname()}_{os.getpid()}.jsonl")
    for mod, attr, stage in TARGETS:
        m = importlib.import_module(mod)
        if "." in attr:
            cls, meth = attr.split(".")
            owner = getattr(m, cls)
            setattr(owner, meth, prof.wrap(getattr(owner, meth), stage))
        elif hasattr(m, attr):
            setattr(m, attr, prof.wrap(getattr(m, attr), stage))
    from . import runner
    _wrap_context(prof, runner)
    _ACTIVE = prof
    return prof


_ACTIVE = None


def main(argv=None):
    d = os.environ.get(ENV, "")
    if not d:
        raise SystemExit(f"{ENV} is not set (the profiled runner writes its stage records there)")
    prof = install(d)
    from . import runner
    try:
        return runner.main(argv)
    finally:
        prof.close()


if __name__ == "__main__":
    raise SystemExit(main())
