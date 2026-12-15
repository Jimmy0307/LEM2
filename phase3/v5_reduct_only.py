"""Experimental, local-smoke-only Phase 3 reduct planner and isolated runner.

No downloads; no Census writes; one worker. Output is NOT a formal acceptance.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

VERSION = "phase3-v5-reduct-only-local-smoke-1"
EXACT = {"C1", "F1", "F2", "F3", "F4"}
GREEDY = {"C1G", "F2G"}
NONE = {"C0", "F0"}
ALL = EXACT | GREEDY | NONE
ORDER_CONTROLS = {"SOURCE": ALL, "MI_TRAIN": ALL, "RANDOM": {"C1", "F2", "C1G", "F2G"},
                  "NOISE": {"C1", "F2", "C1G", "F2G"}}
BUDGETS = ("F2", "F4", "F6", "F8", "F12", "F16", "FULL")
PROTOCOLS = {"80_20", "60_20_20", "64_16_20"}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def csv_values(value):
    return list(dict.fromkeys(x.strip() for x in value.split(",") if x.strip()))


def plan_jobs(inventory, datasets, seeds, protocols, orderings, budgets, controls):
    """Plan arms and scopes, without guessing whether any inputs are identical."""
    table = {row["dataset"]: row for row in inventory}
    if not all((datasets, seeds, protocols, orderings, budgets, controls)):
        raise ValueError("all plan dimensions must be nonempty")
    if len(table) != len(inventory) or any(x not in table for x in datasets):
        raise ValueError("inventory has duplicate datasets or requested dataset is missing")
    if not set(protocols) <= PROTOCOLS or not set(orderings) <= set(ORDER_CONTROLS):
        raise ValueError("unknown protocol or ordering")
    if not set(budgets) <= set(BUDGETS) or not set(controls) <= ALL or any(x < 1 for x in seeds):
        raise ValueError("unknown budget/control or invalid seed")
    jobs = []
    for dataset in datasets:
        row = table[dataset]
        width, rows = int(row["features"]), int(row["rows"])
        for seed in seeds:
            for protocol in protocols:
                for ordering in orderings:
                    for budget in budgets:
                        k = width if budget == "FULL" else int(budget[1:])
                        if budget != "FULL" and k >= width:
                            continue
                        for control in controls:
                            if control not in ORDER_CONTROLS[ordering] or control in NONE:
                                continue
                            job = {"dataset": dataset, "seed": seed, "protocol": protocol, "ordering": ordering,
                                   "budget": budget, "features": k, "source_features": width, "source_rows": rows,
                                   "control": control, "kind": "GREEDY" if control in GREEDY else "EXACT",
                                   "expected_scopes": 3 if control in ("F2", "F2G") else 1}
                            job["job_id"] = digest(job)
                            jobs.append(job)
    return jobs


def _protected_output(out, cache, inventory):
    out = out.resolve()
    protected = [Path(cache).resolve(), Path(inventory).resolve()]
    spark_base = Path.home() / "LEM2" / "candidates"
    protected.append(spark_base.resolve())
    for source in protected:
        if out == source or source in out.parents or out in source.parents:
            raise ValueError(f"output overlaps protected input: {source}")


def worker(job, cache, output, contract_hash, resume, solver="v4", timeout=600, execution_mode="LOCAL_SMOKE_EXPERIMENTAL"):
    # Linux runner dependencies include the Unix resource module; this worker
    # deliberately imports them only after the planner's admission checks.
    started = time.monotonic()
    if os.name == "nt":
        # Historical imports require this Unix module, but this reduct-only path
        # does not call it; resource monitoring is performed by the parent.
        import types
        sys.modules.setdefault("resource", types.ModuleType("resource"))
    import pandas as pd
    from harness.components import feature_types
    from harness.contracts import DatasetHandle
    from phase3 import config as C
    from phase3.controls import Layout, make_layout
    from phase3.loader import load_cached
    from phase3.orderings import add_noise, budget_features, n_noise, order_features
    from phase3.v5_reduct_checkpoint import compute_checkpoint
    from phase3.v5_persistent_exact import search as persistent_search
    from phase3.v5_scopes import prepare_control
    from phase3.v5_greedy_checkpoint import compute_greedy

    meta_path = Path(cache) / "prepared" / (job["dataset"].replace(":", "__", 1) + ".json")
    expected_metadata = job.get("cache_metadata_sha256")
    if expected_metadata and hashlib.sha256(meta_path.read_bytes()).hexdigest() != expected_metadata:
        raise ValueError("prepared cache metadata changed since plan")
    full = load_cached(job["dataset"], cache)
    if expected_metadata and hashlib.sha256(meta_path.read_bytes()).hexdigest() != expected_metadata:
        raise ValueError("prepared cache metadata changed during loading")
    if len(full.frame) != job["source_rows"] or len(full.features) != job["source_features"]:
        raise ValueError("inventory differs from verified prepared cache")
    if execution_mode not in {"LOCAL_SMOKE_EXPERIMENTAL", "LARGE_REDUCT_EXPERIMENTAL"}:
        raise ValueError("unknown execution mode")
    if execution_mode == "LOCAL_SMOKE_EXPERIMENTAL" and (len(full.frame) > C.LOCAL_SMOKE_MAX_ROWS or len(full.features) > C.LOCAL_SMOKE_MAX_FEATURES):
        raise ValueError("local smoke guard")
    base = make_layout(full.frame, full.target, job["seed"], job["protocol"])

    def types(train, features):
        real = [x for x in features if not x.startswith("__noise_")]
        handle = DatasetHandle(full.dataset, train, tuple(real), full.target, full.notes.get("dynamic_types", False),
                               tuple(x for x in full.continuous if x in real),
                               tuple(x for x in full.categorical if x in real), {}, "")
        continuous, categorical = feature_types(handle, train)
        return continuous, categorical + [x for x in features if x.startswith("__noise_")]

    cont0, cat0 = types(base.train, full.features)
    ordered, _ = order_features(job["ordering"], full.features, job["seed"], base.train, cont0, cat0, full.target)
    features = budget_features(job["ordering"], ordered, job["features"])
    layout = base
    if job["ordering"] == "NOISE":
        real = [f for f in features if not f.startswith("__noise_")] + [full.target, "__row_id__"]
        def noise(df):
            return add_noise(df[real], n_noise(len(features)), job["seed"], len(full.frame))
        layout = Layout(base.protocol, noise(base.train), noise(base.val), noise(base.test),
                        {k: noise(v) for k, v in base.iid_clients.items()}, base.row_order, base.hashes)
    keep = features + [full.target, "__row_id__"]
    layout = Layout(layout.protocol, layout.train[keep], layout.val[keep], layout.test[keep],
                    {k: v[keep] for k, v in layout.iid_clients.items()}, layout.row_order, layout.hashes)
    continuous, categorical = types(layout.train, features)
    cond, cut, scopes = prepare_control(layout, features, continuous, categorical, full.target, job["control"])
    if len(scopes) != job["expected_scopes"]:
        raise ValueError("unexpected number of client scopes")
    output.mkdir(parents=True, exist_ok=True)
    for scope, frame in scopes.items():
        row_ids = frame["__row_id__"].astype(int).tolist()
        context = {"dataset_fingerprint": full.full_prepared_sha256,
                   "training_scope": {"control": job["control"], "scope": scope},
                   "row_identity": digest(row_ids),
                   "discretization": {"method": cut.method, "cuts": {k: list(v) for k, v in cut.cuts.items()},
                                      "labels": {k: list(v) for k, v in cut.labels.items()},
                                      "original_features": features, "condition_features": cond},
                   "scientific_parameters": {"job": job, "contract_sha256": contract_hash,
                                             "execution_version": ("phase3-v5-large-reduct-experimental-20261215"
                                                                   if execution_mode == "LARGE_REDUCT_EXPERIMENTAL" else VERSION),
                                             "layout": base.hashes}}
        suffix = ".sqlite" if job["kind"] == "EXACT" and solver == "persistent" else ".json"
        path = output / (digest(scope) + suffix)
        if job["kind"] == "EXACT":
            if solver == "persistent":
                remaining = max(0.001, timeout * 0.9 - (time.monotonic() - started))
                result = persistent_search(frame, cond, full.target, path, context, resume=resume and path.exists(),
                                           max_seconds=remaining)
                if not result["enumeration_complete"]:
                    print(canonical({k: result[k] for k in ("state", "reason", "known_solutions", "subsets_checked")}))
                    return result["state"]
            else:
                compute_checkpoint(frame, cond, full.target, path, context, resume=resume and path.exists())
        else:
            compute_greedy(frame, cond, full.target, path, context, resume=resume and path.exists())
    return "COMPLETE"


def run_guarded(job, args, out, contract_hash):
    from phase3.v5_monitor import process_tree_rss
    work = out / "jobs" / job["job_id"]
    work.mkdir(parents=True, exist_ok=True)
    spec = work / "job.json"
    if spec.exists():
        if json.loads(spec.read_text(encoding="utf-8")) != job:
            raise ValueError("job identity mismatch")
    else:
        spec.write_text(canonical(job), encoding="utf-8")
    cmd = [sys.executable, "-m", "phase3.v5_reduct_only", "--internal-job", str(spec), "--cache", args.cache,
           "--out", str(work / "scopes"), "--internal-contract-hash", contract_hash,
           "--solver", args.solver, "--timeout", str(args.timeout)]
    if getattr(args, "large_contract", None):
        cmd += ["--internal-large-contract", str(args.large_contract)]
    if args.resume:
        cmd.append("--resume")
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
    with (work / "worker.log").open("ab") as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=log, env=env, start_new_session=(os.name == "posix"))
        start = time.monotonic()
        state, reason = None, None
        try:
            while proc.poll() is None:
                if time.monotonic() - start > args.timeout:
                    state, reason = "REDUCT_TIMEOUT", "WALL_TIME_BUDGET"
                else:
                    try:
                        rss = process_tree_rss(proc.pid)
                        if rss > args.memory_budget * 1024**3:
                            state, reason = "REDUCT_RESOURCE_BLOCKED", "RSS_BUDGET"
                    except (OSError, RuntimeError):
                        # If the process is still alive but cannot be measured,
                        # the memory budget cannot be enforced: fail closed.
                        if proc.poll() is None:
                            state, reason = "REDUCT_RESOURCE_BLOCKED", "RSS_UNAVAILABLE"
                    size_limit = getattr(args, "max_output_bytes", 0)
                    if size_limit and tree_bytes(work) > size_limit:
                        state, reason = "REDUCT_RESOURCE_BLOCKED", "OUTPUT_SIZE_BUDGET"
                    minimum_free = getattr(args, "min_free_bytes", 0)
                    if minimum_free and shutil.disk_usage(work).free < minimum_free:
                        state, reason = "REDUCT_RESOURCE_BLOCKED", "LOW_DISK_SPACE"
                if state:
                    stop_worker(proc)
                    break
                time.sleep(0.1)
            code = proc.wait()
        finally:
            if proc.poll() is None:
                stop_worker(proc)
                proc.wait()
    return {"job_id": job["job_id"], "state": state or {0: "COMPLETE", 10: "REDUCT_SEARCHING",
                                                           11: "REDUCT_ENUMERATION_PARTIAL"}.get(code, "FAILED"),
            "reason": reason, "exit_code": code, "wall_seconds": round(time.monotonic() - start, 3)}


def tree_bytes(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except FileNotFoundError:
                continue
    return total


def stop_worker(proc):
    """Stop only the isolated process group created for this job."""
    if proc.poll() is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        proc.kill()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--datasets", default="")
    ap.add_argument("--seeds", default="1")
    ap.add_argument("--protocols", default="80_20,60_20_20,64_16_20")
    ap.add_argument("--orderings", default="SOURCE,MI_TRAIN,RANDOM,NOISE")
    ap.add_argument("--budgets", default=",".join(BUDGETS))
    ap.add_argument("--controls", default="C1,F1,F2,F3,F4")
    ap.add_argument("--inventory", default=str(Path(__file__).resolve().parents[1] / "docs/research/v5/DATASET_COMPLEXITY_INVENTORY.csv"))
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--contract")
    ap.add_argument("--solver", choices=["v4", "persistent"], default="v4")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--memory-budget", type=float, default=2, help="GiB; sampled RSS guard")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--internal-job", help=argparse.SUPPRESS)
    ap.add_argument("--internal-contract-hash", default="", help=argparse.SUPPRESS)
    ap.add_argument("--internal-large-contract", default="", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.internal_job:
        mode = "LOCAL_SMOKE_EXPERIMENTAL"
        if args.internal_large_contract:
            from phase3.v5_large import check_cgroup, read_contract
            contract, actual_hash = read_contract(Path(args.internal_large_contract))
            if actual_hash != args.internal_contract_hash or args.solver != "persistent" or args.timeout > contract["job_timeout_seconds"]:
                raise ValueError("large-worker contract mismatch")
            check_cgroup(contract)
            mode = contract["mode"]
        state = worker(json.loads(Path(args.internal_job).read_text(encoding="utf-8")), args.cache, Path(args.out),
                       args.internal_contract_hash, args.resume, args.solver, args.timeout, mode)
        return {"COMPLETE": 0, "REDUCT_SEARCHING": 10, "REDUCT_ENUMERATION_PARTIAL": 11}[state]
    if not args.datasets or not args.contract:
        ap.error("--datasets and an independent --contract are required")
    if args.workers != 1 or not (0 < args.timeout <= 600) or not (0 < args.memory_budget <= 2):
        ap.error("local smoke requires 1 worker, timeout <=600s and memory <=2 GiB")
    contract_bytes = Path(args.contract).read_bytes()
    contract = json.loads(contract_bytes)
    required = {"execution_version": VERSION, "mode": "LOCAL_SMOKE_EXPERIMENTAL", "formal_acceptance": "NOT_GRANTED",
                "max_rows": 2000, "max_original_features": 24, "max_jobs": 400, "max_workers": 1,
                "max_seconds_per_job": 600, "max_rss_gib": 2}
    if any(contract.get(k) != v for k, v in required.items()):
        ap.error("unsupported contract; formal or Census contracts cannot be used")
    _protected_output(Path(args.out), args.cache, args.inventory)
    with Path(args.inventory).open(encoding="utf-8-sig", newline="") as f:
        inventory = list(csv.DictReader(f))
    datasets = [row["dataset"] for row in inventory] if args.datasets.lower() == "all" else csv_values(args.datasets)
    jobs = plan_jobs(inventory, datasets, [int(x) for x in csv_values(args.seeds)],
                     csv_values(args.protocols), csv_values(args.orderings), csv_values(args.budgets),
                     csv_values(args.controls))
    plan = {"version": VERSION, "contract_sha256": hashlib.sha256(contract_bytes).hexdigest(),
            "inventory_sha256": hashlib.sha256(Path(args.inventory).read_bytes()).hexdigest(),
            "jobs": jobs, "scope_count_before_reuse": sum(j["expected_scopes"] for j in jobs),
            "reuse": "NONE", "formal_acceptance": "NOT_GRANTED", "cache": str(Path(args.cache).resolve()),
            "timeout_seconds": args.timeout, "memory_budget_gib": args.memory_budget, "solver": args.solver}
    out = Path(args.out)
    if out.exists() and not args.resume:
        raise FileExistsError(out)
    out.mkdir(parents=True, exist_ok=True)
    plan_path = out / "PLAN.json"
    if plan_path.exists():
        if not args.resume or json.loads(plan_path.read_text(encoding="utf-8")) != plan:
            raise ValueError("existing plan differs; resume refused")
    else:
        plan_path.write_text(canonical(plan), encoding="utf-8")
    print(f"planned {len(jobs)} control jobs, {plan['scope_count_before_reuse']} scopes before reuse")
    if args.plan_only:
        return
    if len(jobs) > 400:
        raise ValueError("local smoke guard: more than 400 jobs")
    results = []
    for job in jobs:
        if job["source_rows"] > 2000 or job["source_features"] > 24:
            results.append({"job_id": job["job_id"], "state": "REDUCT_RESOURCE_BLOCKED", "reason": "LOCAL_SMOKE_GUARD"})
        else:
            results.append(run_guarded(job, args, out, plan["contract_sha256"]))
    (out / "RUN_STATUS.json").write_text(canonical({"results": results, "formal_acceptance": "NOT_GRANTED"}), encoding="utf-8")
    return 0 if all(x["state"] == "COMPLETE" for x in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
