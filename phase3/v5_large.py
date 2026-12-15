"""Bounded independent experimental 50-dataset reduct-only scheduler.

This is NOT formal acceptance, a Pilot or a Full Experiment. Execution is
refused without a matching hard-capped Linux cgroup and frozen new contract.
"""
from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

from phase3.v5_reduct_only import canonical, plan_jobs, run_guarded, tree_bytes

REQUIRED = {"execution_version": "phase3-v5-large-reduct-experimental-20261215",
            "mode": "LARGE_REDUCT_EXPERIMENTAL", "status": "EXPERIMENTAL_NOT_FORMAL_ACCEPTANCE",
            "scope": {"datasets": "inventory_all", "seeds": [1], "protocols": ["80_20", "60_20_20", "64_16_20"],
                      "orderings": ["SOURCE", "MI_TRAIN", "RANDOM", "NOISE"],
                      "budgets": ["F2", "F4", "F6", "F8", "F12", "F16", "FULL"],
                      "controls": ["C1", "F1", "F2", "F3", "F4"]},
            "solver": "persistent", "max_workers": 2, "job_timeout_seconds": 3600, "job_rss_gib": 8,
            "service_memory_gib": 20, "service_cpu_cores": 2, "service_runtime_seconds": 28800,
            "job_output_gib": 2, "total_output_gib": 100, "minimum_free_disk_gib": 50,
            "thread_budget_per_worker": 1, "reuse": "NONE", "pilot_full_authorized": False}


def read_contract(path):
    data = path.read_bytes()
    contract = json.loads(data)
    if any(contract.get(k) != value for k, value in REQUIRED.items()):
        raise ValueError("independent large-reduct contract mismatch")
    return contract, hashlib.sha256(data).hexdigest()


def check_cgroup(contract):
    if not sys.platform.startswith("linux"):
        raise ValueError("large execution requires a Linux cgroup v2 service")
    lines = Path("/proc/self/cgroup").read_text().splitlines()
    names = [line[3:] for line in lines if line.startswith("0::")]
    if len(names) != 1:
        raise ValueError("cannot establish cgroup v2 membership")
    if not re.fullmatch(r"lem2-v5-reduct-[A-Za-z0-9_-]+\.service", Path(names[0]).name):
        raise ValueError("large execution requires its own named V5 service cgroup")
    root = Path("/sys/fs/cgroup").resolve()
    group = (root / names[0].lstrip("/")).resolve()
    if group != root and root not in group.parents:
        raise ValueError("invalid cgroup path")
    memory = (group / "memory.max").read_text().strip()
    cpu = (group / "cpu.max").read_text().split()
    if not valid_caps(memory, cpu, contract):
        raise ValueError("service hard memory or CPU cap absent or too high")
    return {"cgroup": names[0], "memory_max_bytes": int(memory), "cpu_quota": cpu}


def valid_caps(memory, cpu, contract):
    try:
        return (memory != "max" and 0 < int(memory) <= contract["service_memory_gib"] * 1024**3
                and len(cpu) == 2 and cpu[0] != "max" and int(cpu[1]) > 0
                and 0 < int(cpu[0]) <= contract["service_cpu_cores"] * int(cpu[1]))
    except (TypeError, ValueError):
        return False


def _output_path(path, cache, inventory):
    path, base = path.resolve(), (Path.home() / "LEM2" / "v5_runs").resolve()
    if path == base or base not in path.parents:
        raise ValueError("output must be a new child of ~/LEM2/v5_runs")
    for source in (cache.resolve(), inventory.resolve()):
        if path == source or source in path.parents or path in source.parents:
            raise ValueError("output overlaps a research input")
    return path


def _commit():
    root = Path(__file__).resolve().parents[1]
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=root, text=True).strip():
        raise ValueError("V5 checkout must be clean")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()


def make_plan(contract, contract_hash, inventory, inventory_path, cache):
    if len(inventory) != 50:
        raise ValueError("expected the complete 50-dataset inventory")
    scope = contract["scope"]
    jobs = plan_jobs(inventory, [r["dataset"] for r in inventory], scope["seeds"], scope["protocols"],
                     scope["orderings"], scope["budgets"], scope["controls"])
    cache_records = {}
    for row in inventory:
        stem = cache / "prepared" / row["dataset"].replace(":", "__", 1)
        meta = stem.with_name(stem.name + ".json")
        if not meta.is_file() or not stem.with_name(stem.name + ".pkl").is_file():
            raise FileNotFoundError(f"prepared cache missing for {row['dataset']}")
        data = meta.read_bytes()
        metadata = json.loads(data)
        if any(not re.fullmatch(r"[0-9a-fA-F]{64}", str(metadata.get(key, "")))
               for key in ("pickle_sha256", "full_prepared_sha256")):
            raise ValueError(f"prepared cache fingerprint missing for {row['dataset']}")
        if (metadata.get("fixed_cohort_rows") != int(row["rows"])
                or metadata.get("full_features") != int(row["features"])):
            raise ValueError(f"prepared cache dimensions differ from inventory: {row['dataset']}")
        cache_records[row["dataset"]] = hashlib.sha256(data).hexdigest()
    for job in jobs:
        job["cache_metadata_sha256"] = cache_records[job["dataset"]]
    jobs.sort(key=lambda j: (j["source_rows"] * (j["source_features"] + 2), j["job_id"]))
    return {"execution_version": contract["execution_version"], "contract_sha256": contract_hash,
            "inventory_sha256": hashlib.sha256(inventory_path.read_bytes()).hexdigest(), "cache": str(cache.resolve()),
            "commit": _commit(), "cache_metadata_sha256": cache_records, "jobs": jobs,
            "scope_count_before_reuse": sum(j["expected_scopes"] for j in jobs),
            "reuse": "NONE", "formal_acceptance": "NOT_GRANTED"}


@contextmanager
def exclusive_run_lock(out):
    if os.name != "posix":
        raise ValueError("large execution lock requires POSIX")
    import fcntl
    fd = os.open(out / "RUN.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("another scheduler owns this output directory") from exc
        yield
    finally:
        os.close(fd)


def execute(plan, contract, contract_path, cache, out):
    with exclusive_run_lock(out):
        return _execute_locked(plan, contract, contract_path, cache, out)


def _execute_locked(plan, contract, contract_path, cache, out):
    cgroup = check_cgroup(contract)
    settings = SimpleNamespace(cache=str(cache), timeout=contract["job_timeout_seconds"],
                               memory_budget=contract["job_rss_gib"], solver=contract["solver"], resume=True,
                               large_contract=str(contract_path.resolve()), max_output_bytes=contract["job_output_gib"] * 1024**3,
                               min_free_bytes=contract["minimum_free_disk_gib"] * 1024**3)
    summary = {"state": "RUNNING", "submitted": 0, "finished": 0, "counts": {}, "cgroup": cgroup,
               "formal_acceptance": "NOT_GRANTED"}

    def write_summary():
        tmp = out / "PROGRESS.json.tmp"
        tmp.write_text(canonical(summary), encoding="utf-8")
        os.replace(tmp, out / "PROGRESS.json")

    pending = iter(plan["jobs"])
    active, stop_reason = {}, None
    started = time.monotonic()
    sizes = {p.name: tree_bytes(p) for p in (out / "jobs").iterdir() if p.is_dir()} if (out / "jobs").exists() else {}
    total_output = sum(sizes.values())
    if total_output >= contract["total_output_gib"] * 1024**3:
        raise ValueError("total output budget already exhausted")
    if shutil.disk_usage(out).free < contract["minimum_free_disk_gib"] * 1024**3:
        raise ValueError("insufficient free disk for independent research run")
    write_summary()
    with ThreadPoolExecutor(max_workers=contract["max_workers"]) as pool:
        while True:
            if time.monotonic() - started >= contract["service_runtime_seconds"]:
                stop_reason = stop_reason or "RUNTIME_BUDGET"
            if shutil.disk_usage(out).free < contract["minimum_free_disk_gib"] * 1024**3:
                stop_reason = stop_reason or "LOW_DISK_SPACE"
            while not stop_reason and len(active) < contract["max_workers"]:
                job = next(pending, None)
                if job is None:
                    break
                future = pool.submit(run_guarded, job, settings, out, plan["contract_sha256"])
                active[future] = job
                summary["submitted"] += 1
            if not active:
                break
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                job = active.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    result = {"job_id": job["job_id"], "state": "FAILED", "error": repr(exc)}
                with (out / "JOB_EVENTS.jsonl").open("a", encoding="utf-8") as log:
                    log.write(canonical(result) + "\n")
                    log.flush()
                    os.fsync(log.fileno())
                summary["finished"] += 1
                state = result["state"]
                summary["counts"][state] = summary["counts"].get(state, 0) + 1
                size = tree_bytes(out / "jobs" / job["job_id"])
                total_output += size - sizes.get(job["job_id"], 0)
                sizes[job["job_id"]] = size
                summary["job_output_bytes"] = total_output
                if state == "FAILED":
                    stop_reason = "PROGRAM_ERROR"
                if total_output >= contract["total_output_gib"] * 1024**3:
                    stop_reason = stop_reason or "OUTPUT_BUDGET"
                write_summary()
    summary["state"] = "STOPPED_" + stop_reason if stop_reason else "ATTEMPT_FINISHED"
    write_summary()
    return 1 if stop_reason else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contract", type=Path, required=True)
    ap.add_argument("--inventory", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--prepare", action="store_true")
    args = ap.parse_args(argv)
    contract, contract_hash = read_contract(args.contract)
    out = _output_path(args.out, args.cache, args.inventory)
    with args.inventory.open(encoding="utf-8-sig", newline="") as f:
        inventory = list(csv.DictReader(f))
    plan = make_plan(contract, contract_hash, inventory, args.inventory, args.cache)
    if args.prepare:
        out.mkdir(parents=True, exist_ok=False, mode=0o700)
        with (out / "PLAN.json").open("x", encoding="utf-8") as f:
            f.write(canonical(plan))
        print(f"prepared {len(plan['jobs'])} arms, {plan['scope_count_before_reuse']} scopes before reuse")
        return 0
    if not out.is_dir() or json.loads((out / "PLAN.json").read_text(encoding="utf-8")) != plan:
        raise ValueError("prepared plan or identity mismatch")
    return execute(plan, contract, args.contract, args.cache.resolve(), out)


if __name__ == "__main__":
    raise SystemExit(main())
