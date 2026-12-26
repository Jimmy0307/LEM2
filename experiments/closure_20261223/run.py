"""Resumable runner. One gzip JSON per (stage, dataset, seed), written atomically; finished cells are never recomputed.

  python -m experiments.closure_20261223.run --seeds confirm --workers 10
Checkpoints are keyed by a hash of the study code + SOURCES.json; a different hash refuses to mix.
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import gzip
import hashlib
import json
import platform
import subprocess
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import psutil

from . import config as C
from .data import GROUP_PANEL, MAIN_PANEL

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCIENCE = ("config.py", "data.py", "partition.py", "lem2x.py", "predict.py", "diagnose.py", "study.py", "SOURCES.json")
UPSTREAM = ("roughset/core.py", "roughset/federated.py", "roughset/preprocessing.py", "roughset/reduct.py",
            "v4/lem2_bitset.py", "fedrs/predict.py", "phase3/fast/predict.py")
MIN_FREE_RAM_PER_WORKER, MIN_FREE_DISK = 350e6, 2e9   # pilot: peak 210 MB per worker


def code_hash() -> str:
    h = hashlib.sha256()
    for p in [HERE / s for s in SCIENCE] + [ROOT / u for u in UPSTREAM]:
        h.update(p.name.encode() + p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _json(o):
    if isinstance(o, np.generic):
        return o.item()
    raise TypeError(type(o))


def work(stage: str, name: str, seed: int, path: str, key: str):
    from . import study
    t0 = perf_counter()
    try:
        res = {"main": study.main_cell, "ablation": study.ablation_cell, "group": study.group_cell}[stage](name, seed)
        payload = {"key": key, "stage": stage, "dataset": name, "seed": seed, "seconds": perf_counter() - t0,
                   "peak_rss_mb": getattr(psutil.Process().memory_info(), "peak_wset",
                                          psutil.Process().memory_info().rss) / 1e6, "result": res}
        tmp = Path(path + f".{os.getpid()}.tmp")
        tmp.write_bytes(gzip.compress(json.dumps(payload, default=_json).encode(), 6, mtime=0))
        os.replace(tmp, path)
        return None
    except Exception:
        return {"stage": stage, "dataset": name, "seed": seed, "error": traceback.format_exc()}


def precheck(out: Path, workers: int) -> int:
    free, disk = psutil.virtual_memory().available, psutil.disk_usage(str(out)).free
    if disk < MIN_FREE_DISK:
        raise SystemExit(f"only {disk / 1e9:.1f} GB disk free")
    cap = max(1, min(workers, int(free * 0.6 / MIN_FREE_RAM_PER_WORKER), (os.cpu_count() or 2) - 4))
    print(f"free RAM {free / 1e9:.1f} GB, disk {disk / 1e9:.0f} GB, workers {cap} (requested {workers})", flush=True)
    return cap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", choices=("pilot", "confirm"), required=True)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--stages", default="main,ablation,group")
    ap.add_argument("--datasets", default="")
    a = ap.parse_args()
    key = code_hash()
    out = Path(a.out) / a.seeds / key
    out.mkdir(parents=True, exist_ok=True)
    seeds = C.PILOT_SEEDS if a.seeds == "pilot" else C.SEEDS
    only = set(a.datasets.split(",")) - {""}
    todo, done = [], 0
    for stage in a.stages.split(","):
        for name in (GROUP_PANEL if stage == "group" else MAIN_PANEL):
            if only and name not in only:
                continue
            for s in seeds:
                p = out / f"{stage}__{name}__{s}.json.gz"
                if p.exists():
                    done += 1
                else:
                    todo.append((stage, name, s, str(p), key))
    big = {"nursery": 0, "diabetes130": 1, "german": 2, "mushroom": 3, "cmc": 4, "krkp": 5}
    todo.sort(key=lambda x: (x[2], big.get(x[1], 9)))
    workers = precheck(out, a.workers)
    man = {"code_hash": key, "git_commit": git("rev-parse", "HEAD"),
           "git_dirty_study_code": bool(git("status", "--porcelain", "--", "experiments/closure_20261223", *UPSTREAM)),
           "command": " ".join(sys.argv), "python": sys.version, "platform": platform.platform(),
           "numpy": np.__version__, "pandas": pd.__version__, "workers": workers, "cells": len(todo) + done,
           "resumed": done}
    print(json.dumps(man), flush=True)
    failures, t0 = [], perf_counter()
    with ProcessPoolExecutor(workers) as ex:
        futs = [ex.submit(work, *x) for x in todo]
        for i, f in enumerate(as_completed(futs), 1):
            if (r := f.result()):
                failures.append(r)
                print("FAILED", r["stage"], r["dataset"], r["seed"], r["error"][-600:], flush=True)
            if i % 50 == 0 or i == len(todo):
                print(f"{i}/{len(todo)} cells, {len(failures)} failed, {perf_counter() - t0:.0f}s", flush=True)
    man.update(wall_seconds=perf_counter() - t0, failed=len(failures))
    n = len(list(out.glob("RUN_MANIFEST_*.json")))
    (out / f"RUN_MANIFEST_{n:02d}.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    (out / f"FAILURES_{n:02d}.json").write_text(json.dumps(failures, indent=1), encoding="utf-8")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
