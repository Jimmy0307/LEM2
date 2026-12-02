"""Resource routing and failure policy for the Spark backend (local[2] only, fixtures only).

  * refuse tables with more than reference_baseline.golden.MAX_ROWS (5,000) rows (golden.resource_gate);
  * refuse OML51:openml_1169 and OML51:openml_42732 unconditionally (never run on Spark local mode), in addition
    to every entry with status EXCLUDED_RESOURCE_LIMIT in config/DATASET_EXCLUSION_REGISTRY.json.  Dataset ids are
    checked by `admit` in every driver entry point (E4 admit_all, E5 Runner.data, measure); the backend primitives
    themselves see arrays only and enforce the row gate on every call;
  * per-test timeout 120 s, small pipeline benchmark timeout 600 s.  `Deadline` cancels Spark jobs; host-only Python
    work is not interruptible by it, so every container command is additionally wrapped in `timeout -s KILL`
    (docker/spark/run_spark.sh) as the hard backstop;
  * OOM / timeout / parity failure / collect-budget breach stop the task and leave evidence; at most ONE retry,
    and only for infrastructure faults (lost Py4J gateway, dead Python worker, connection refused).
"""
from __future__ import annotations

import json
import threading
import time
import traceback
from pathlib import Path
from typing import Callable

from reference_baseline import golden

MAX_ROWS = golden.MAX_ROWS
NEVER_ON_SPARK_LOCAL = frozenset({"OML51:openml_1169", "OML51:openml_42732"})
TEST_TIMEOUT_S = 120
BENCHMARK_TIMEOUT_S = 600
MAX_RETRIES = 1

ROOT = Path(__file__).resolve().parents[2]
EXCLUSION_REGISTRY = ROOT / "config" / "DATASET_EXCLUSION_REGISTRY.json"


class SparkRefused(RuntimeError):
    """Workload refused by resource routing before any Spark job was started."""


class TaskTimeout(RuntimeError):
    """Task exceeded its wall-clock deadline; Spark jobs were cancelled; not retried."""


class ParityFailure(AssertionError):
    """Spark result differs from the reference; stops the task; never retried."""


def registry_exclusions() -> frozenset:
    reg = json.loads(EXCLUSION_REGISTRY.read_text(encoding="utf-8"))
    return frozenset(e["dataset"] for e in reg["excluded"] if e.get("status") == "EXCLUDED_RESOURCE_LIMIT")


def admit(dataset_id: str, n_rows: int | None = None) -> None:
    """Raise SparkRefused unless the workload may run on Spark local mode."""
    if dataset_id in NEVER_ON_SPARK_LOCAL:
        raise SparkRefused(f"{dataset_id}: never runs on Spark local mode (EXCLUDED_RESOURCE_LIMIT)")
    if dataset_id in registry_exclusions():
        raise SparkRefused(f"{dataset_id}: EXCLUDED_RESOURCE_LIMIT (config/DATASET_EXCLUSION_REGISTRY.json)")
    if n_rows is not None:
        admit_rows(n_rows, dataset_id)


def admit_rows(n_rows: int, what: str = "input") -> None:
    if int(n_rows) > MAX_ROWS:
        import pandas as pd
        try:  # the reference gate itself (SystemExit) is the authority; translated into a typed refusal
            golden.resource_gate(pd.DataFrame(index=range(int(n_rows))), what)
        except SystemExit as exc:
            raise SparkRefused(str(exc)) from None
        raise SparkRefused(f"RESOURCE_GATE: {what} has {n_rows} rows > {MAX_ROWS}")


INFRA_MARKERS = ("Py4JNetworkError", "Connection refused", "Python worker exited unexpectedly",
                 "SparkContext was shut down", "BrokenPipeError", "Answer from Java side is empty")
OOM_MARKERS = ("OutOfMemoryError", "MemoryError", "Cannot allocate memory", "exit code 137")


def classify(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, (SparkRefused,)):
        return "REFUSED"
    if isinstance(exc, TaskTimeout):
        return "TIMEOUT"
    if isinstance(exc, ParityFailure):
        return "PARITY_FAIL"
    if type(exc).__name__ == "CollectBudgetExceeded":
        return "COLLECT_BUDGET"
    if any(m in text for m in OOM_MARKERS):
        return "OOM"
    if any(m in text for m in INFRA_MARKERS):
        return "INFRA"
    return "ERROR"


class Deadline:
    """Wall-clock watchdog: cancels all Spark jobs of `spark` when the deadline passes."""

    def __init__(self, spark, seconds: float, label: str):
        self.spark, self.seconds, self.label = spark, float(seconds), label
        self.fired = False
        self._timer = None

    def _fire(self):
        self.fired = True
        try:
            self.spark.sparkContext.cancelAllJobs()
        except Exception:  # noqa: BLE001 - the session may already be gone; the flag is the evidence
            pass

    def __enter__(self):
        self._timer = threading.Timer(self.seconds, self._fire)
        self._timer.daemon = True
        self._timer.start()
        return self

    def __exit__(self, et, ev, tb):
        self._timer.cancel()
        if self.fired:
            raise TaskTimeout(f"{self.label}: exceeded {self.seconds:.0f} s (Spark jobs cancelled)") from ev
        return False


def run_task(fn: Callable[[], object], label: str, spark=None, timeout_s: float = BENCHMARK_TIMEOUT_S,
             evidence: list | None = None):
    """Run fn under a deadline; retry at most once and only for INFRA faults.  Returns (status, value)."""
    attempts = 0
    while True:
        attempts += 1
        t0 = time.perf_counter()
        try:
            if spark is not None:
                with Deadline(spark, timeout_s, label):
                    val = fn()
            else:
                val = fn()
            return "OK", val
        except Exception as exc:  # noqa: BLE001 - classified and returned; deliberate stops propagate
            if type(exc).__name__ == "SimulatedAbort":
                raise
            kind = classify(exc)
            rec = {"task": label, "attempt": attempts, "kind": kind, "error": f"{type(exc).__name__}: {exc}"[:2000],
                   "elapsed_s": round(time.perf_counter() - t0, 3), "traceback": traceback.format_exc()[-4000:]}
            if evidence is not None:
                evidence.append(rec)
            if kind == "INFRA" and attempts <= MAX_RETRIES:
                continue
            return kind, rec
