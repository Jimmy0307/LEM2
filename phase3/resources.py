"""Per-arm and per-process-group resource measurement (Linux /proc and cgroup files; no extra dependencies).

ArmMeter: wall time, CPU time and the arm's own peak RSS. The peak is VmHWM after resetting it at arm start
(``echo 5 > /proc/self/clear_refs``); V2 recorded ``ru_maxrss`` = the lifetime peak of the whole process, which
attributes an earlier arm's memory to later arms. If the reset is not permitted the meter falls back to a sampling
thread (``hwm_reset: false`` is recorded).
"""
from __future__ import annotations

import os
import resource
import threading
import time
from pathlib import Path

PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


def _status_kb(field: str, pid="self"):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith(field + ":"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def rss_mb(pid="self"):
    kb = _status_kb("VmRSS", pid)
    return None if kb is None else kb / 1024.0


def _cpu_seconds() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


class ArmMeter:
    def __init__(self, sample_seconds: float = 0.2):
        self.sample_seconds = sample_seconds
        self._peak = 0.0
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self.hwm_reset = False
        try:
            Path("/proc/self/clear_refs").write_text("5")
            self.hwm_reset = True
        except OSError:
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()
        self.t0, self.c0, self.rss0 = time.perf_counter(), _cpu_seconds(), rss_mb()
        return self

    def _sample(self):
        while not self._stop.is_set():
            v = rss_mb()
            if v is not None:
                self._peak = max(self._peak, v)
            self._stop.wait(self.sample_seconds)

    def stop(self) -> dict:
        wall, cpu = time.perf_counter() - self.t0, _cpu_seconds() - self.c0
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
            peak = self._peak
        else:
            hwm = _status_kb("VmHWM")
            peak = None if hwm is None else hwm / 1024.0
        return {"wall_seconds": round(wall, 4), "cpu_seconds": round(cpu, 4), "arm_peak_rss_mb": peak,
                "rss_start_mb": self.rss0, "rss_end_mb": rss_mb(), "hwm_reset": self.hwm_reset}


# ------------------------------------------------------------- driver side --

def group_pids(pgid: int):
    out = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            stat = (d / "stat").read_text()
            fields = stat[stat.rindex(")") + 2:].split()
            if int(fields[2]) == pgid:
                out.append(int(d.name))
        except (OSError, ValueError, IndexError):
            continue
    return out


def group_rss_bytes(pgid: int) -> int:
    total = 0
    for pid in group_pids(pgid):
        try:
            total += int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * PAGE
        except (OSError, ValueError, IndexError):
            continue
    return total


def _cgroup_dir() -> Path:
    try:
        for line in Path("/proc/self/cgroup").read_text().splitlines():
            parts = line.split(":", 2)
            if len(parts) == 3 and parts[0] == "0":
                return Path("/sys/fs/cgroup") / parts[2].lstrip("/")
    except OSError:
        pass
    return Path("/sys/fs/cgroup")


def cgroup_memory() -> dict:
    """cgroup v2 memory.current / memory.max / memory.events (oom, oom_kill); v1 fallback; {} if unavailable."""
    out = {}
    for base in (_cgroup_dir(), Path("/sys/fs/cgroup")):
        ev = base / "memory.events"
        if ev.exists():
            try:
                out["events"] = {k: int(v) for k, v in (l.split() for l in ev.read_text().splitlines())}
                cur, mx = base / "memory.current", base / "memory.max"
                out["current_bytes"] = int(cur.read_text()) if cur.exists() else None
                m = mx.read_text().strip() if mx.exists() else "max"
                out["max_bytes"] = None if m == "max" else int(m)
                out["source"] = str(base)
                return out
            except (OSError, ValueError):
                continue
    v1 = Path("/sys/fs/cgroup/memory/memory.oom_control")
    if v1.exists():
        try:
            out["events"] = {k: int(v) for k, v in (l.split() for l in v1.read_text().splitlines()) if v.isdigit()}
            out["source"] = str(v1)
        except (OSError, ValueError):
            pass
    return out


def oom_kill_count() -> int | None:
    ev = cgroup_memory().get("events", {})
    return ev.get("oom_kill")
