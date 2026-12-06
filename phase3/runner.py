"""Phase 3 task runner: one task = (dataset, seed, protocol); inter-model parallel, checkpoint/resume, fail-closed.

Local mode (default) is SMOKE ONLY: refuses datasets above LOCAL_SMOKE_MAX_ROWS / LOCAL_SMOKE_MAX_FEATURES and
more than LOCAL_SMOKE_MAX_MODELS models. Remote mode needs LEM2_PHASE3_REMOTE=1 and --contract (its SHA-256 is
written into every checkpoint).
usage: python -m phase3.runner --out DIR --datasets A,B --seeds 1,2 --protocols 80_20,60_20_20 [--orderings ...]

V3 (Amendment A5): arm-level atomic checkpoints with attempt history (phase3.armstore), F3/F4 parity digests that
survive resume (phase3.parity), per-arm resource measurement (phase3.resources), budget-level jobs
(--budgets / --job-id / --job-log, used by phase3.scheduler), an explicit failure taxonomy and operator interrupts
(SIGTERM) that close the running arm attempt instead of looking like a crash. Scientific output per budget is the
V2 checkpoint, unchanged in content.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import signal
import traceback
from pathlib import Path
from time import perf_counter

import pandas as pd

from harness.components import feature_types
from harness.contracts import DatasetHandle

from . import config as C
from .armstore import RESOURCE_FINAL, ArmStore, InterruptedTwice, ResumeRefused, failure_class
from .controls import (BudgetDisc, ResourceBlocked, exact_cap_message, exact_global_reduct, fit_control,
                       global_input_key, make_layout, raw_clients_for)
from .evidence import evidence_frame
from .exec_config import AMENDMENT, EXECUTION_VERSION, OPTS, param_hashes
from .fast.reduct import reduct_input_key
from .parity import PARITY_ARMS, digest_parity, parity_digest
from .resources import ArmMeter
from .loader import FullSource, frozen_meta, load_cached, load_full
from .orderings import add_noise, budget_features, budgets_for, n_noise, order_features
from fedrs import discretize as dz


EVIDENCE_MODE = ["all"]


class ParityStop(RuntimeError):
    pass


class _Timeout(Exception):
    pass


class OperatorInterrupt(BaseException):
    """SIGTERM/SIGINT from the operator or the scheduler's graceful stop (never a resource or program failure)."""


def _operator_signal(signum, frame):
    raise OperatorInterrupt(signal.Signals(signum).name)


RETRY_LIMIT = [1]
ACCEPT_V2 = [False]
JOB_ID = [""]
FINAL_FAILED_ARMS = []          # arms of this process whose final status counts as a task failure (stop rule)


def _alarm(signum, frame):
    raise _Timeout()


def guarded(fn, timeout):
    """Run fn() under the frozen per-arm resource contract -> (status, result_or_None)."""
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(int(timeout))
    try:
        return "OK", fn()
    except ResourceBlocked as exc:
        return f"RESOURCE_BLOCKED: {exc}", None
    except _Timeout:
        return f"RESOURCE_BLOCKED: TIMEOUT>{timeout}s", None
    except MemoryError:
        return "RESOURCE_BLOCKED: MEMORY", None
    finally:
        signal.alarm(0)


def run_arm(control, layout, feats, cont, cat, target, timeout, global_reduct=None):
    return guarded(lambda: fit_control(control, layout, feats, cont, cat, target, global_reduct), timeout)


def stop_marker(out: Path, dataset: str) -> Path:
    return Path(out) / "STOP" / (dataset.replace(":", "__", 1) + ".json")


def check_stop(out: Path, dataset: str):
    m = stop_marker(out, dataset)
    if m.exists():
        raise ParityStop(f"{dataset}: dataset line already stopped ({json.loads(m.read_text())['reason'][:200]})")


def write_stop(out: Path, dataset: str, reason: str):
    m = stop_marker(out, dataset)
    m.parent.mkdir(parents=True, exist_ok=True)
    if not m.exists():
        tmp = m.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"dataset": dataset, "reason": reason}))
        tmp.replace(m)


def resume_skip(path: Path, run_meta: dict, out: Path, dataset: str) -> bool:
    """True if a complete, compatible checkpoint exists. Fail-closed: a checkpoint from other frozen parameters is
    refused, and a recorded parity failure stops the whole dataset line again (never skipped past on resume).
    RESOURCE_BLOCKED arms inside a complete checkpoint stay blocked by design (no automatic retry)."""
    if not path.exists():
        return False
    old = json.loads(path.read_text())
    if not old.get("complete"):
        return False
    for key in ("params_sha256", "evidence_mode", "prereg_version"):
        if old.get(key) != run_meta.get(key):
            raise RuntimeError(f"resume refused: checkpoint {path.name} has {key}={old.get(key)!r}")
    if old.get("execution_version") != run_meta.get("execution_version"):
        if not (ACCEPT_V2[0] and "execution_version" not in old):
            raise RuntimeError(f"resume refused: checkpoint {path.name} has execution_version="
                               f"{old.get('execution_version')!r} (V3 runs are separate runs; decision Q9)")
    if old.get("parity_failed"):
        write_stop(out, dataset, f"parity failure recorded in {path.name}")
        raise ParityStop(f"{dataset}: parity failure recorded in {path.name}")
    return True


def parity_record(results: dict, controls: dict, scheduled, digests: dict | None = None) -> dict:
    """Exact-parity verdicts for the frozen pairs. A pair is checked only when both arms are scheduled under this
    ordering (F3/F4 are not scheduled under RANDOM/NOISE). Scheduled on both sides but only one ran -> the two
    paths behaved differently (ASYMMETRIC_BLOCK = failure); both blocked -> NOT_EVALUATED.
    V3: the verdict comes from the stored digests (identical after a mid-budget resume); when both results are
    also in memory the V2 element-wise check runs too and both must pass."""
    digests = digests or {}
    rec = {}
    for a, b in C.EXACT_PARITY_PAIRS:
        if a not in scheduled or b not in scheduled:
            continue
        ok_a = controls.get(a, {}).get("status") == "OK"
        ok_b = controls.get(b, {}).get("status") == "OK"
        if ok_a and ok_b:
            if a in digests and b in digests:
                chk = digest_parity(digests[a], digests[b])
                if a in results and b in results:
                    ew = exact_parity(results[a], results[b])
                    chk["elementwise_check"] = ew
                    chk["pass"] = bool(chk["pass"] and ew["pass"])
                rec[f"{a}=={b}"] = chk
            else:
                rec[f"{a}=={b}"] = exact_parity(results[a], results[b])
        elif (ok_a or ok_b) and any(controls.get(x, {}).get("failure_class") in RESOURCE_FINAL for x in (a, b)):
            # V3-only process-level kill after the retry limit: an execution failure already counted as a task
            # failure, not evidence that the two computation paths differ (reported as a success-set change)
            rec[f"{a}=={b}"] = {"pass": None, "reason": "NOT_EVALUATED_EXECUTION_FAILURE: " + ", ".join(
                f"{x}={controls.get(x, {}).get('status', 'NOT_RUN')}" for x in (a, b))}
        elif ok_a or ok_b:
            rec[f"{a}=={b}"] = {"pass": False, "reason": "ASYMMETRIC_BLOCK: " + ", ".join(
                f"{x}={controls.get(x, {}).get('status', 'NOT_RUN')}" for x in (a, b))}
        else:
            rec[f"{a}=={b}"] = {"pass": None, "reason": "NOT_EVALUATED (both arms RESOURCE_BLOCKED)"}
    return rec


def exact_parity(a, b) -> dict:
    """F3/F4 vs C1: identical rules (order+keys), default class, aggregate rows and every per-row prediction."""
    checks = {"rules": [(r["conditions"], r["decision"]) for r in a.rules] == [(r["conditions"], r["decision"]) for r in b.rules],
              "default_class": a.meta["default_class"] == b.meta["default_class"],
              "discretization": a.meta["discretization"] == b.meta["discretization"],
              "rows": [{k: v for k, v in r.items()} for r in a.rows] == [{k: v for k, v in r.items()} for r in b.rows]}
    same = True
    for split in a.evidence:
        for k, v in a.evidence[split].items():
            if k.endswith("__n_matched"):
                continue
            same &= bool((pd.Series(v).astype(str).to_numpy() == pd.Series(b.evidence[split][k]).astype(str).to_numpy()).all())
    checks["per_row_predictions"] = same
    checks["pass"] = all(checks.values())
    return checks


def types_for(full: FullSource, train, feats):
    real = [f for f in feats if not f.startswith("__noise_")]
    handle = DatasetHandle(full.dataset, train, tuple(real), full.target, full.notes.get("dynamic_types", False),
                           tuple(c for c in full.continuous if c in real), tuple(c for c in full.categorical if c in real), {}, "")
    cont, cat = feature_types(handle, train)
    return cont, cat + [f for f in feats if f.startswith("__noise_")]


def run_task(full: FullSource, seed: int, protocol: str, orderings, out: Path, timeout: int, run_meta: dict,
             budgets=None):
    frame = full.frame                       # make_layout copies; the source frame is never mutated (no task copy)
    target = full.target
    base = make_layout(frame, target, seed, protocol)
    records = []
    check_stop(out, full.dataset)
    for ordering in orderings:
        cont0, cat0 = types_for(full, base.train, full.features)
        ordered, mi = order_features(ordering, full.features, seed, base.train, cont0, cat0, target)
        for label, k, status in budgets_for(len(full.features)):
            if budgets and label not in budgets:
                continue
            path = out / "checkpoints" / full.dataset.replace(":", "__", 1) / f"seed{seed:02d}__{protocol}__{ordering}__{label}.json"
            check_stop(out, full.dataset)
            if resume_skip(path, run_meta, out, full.dataset):
                _note_final_failures(path)            # a skipped budget still reports its final arm failures
                continue
            rec = {"dataset": full.dataset, "seed": seed, "protocol": protocol, "ordering": ordering, "budget": label,
                   "k": k, "budget_status": status, **run_meta, "layout": base.hashes, "row_order": base.row_order,
                   "full_prepared_sha256": full.full_prepared_sha256, "ordered_features": ordered,
                   "mi_train_nats": mi, "controls": {}, "parity": {}}
            if status == "APPLICABLE":
                rec.update(run_budget(full, base, ordering, ordered, k, seed, timeout, path, run_meta))
            rec["complete"] = True
            _atomic(path, rec)
            records.append(path)
            if rec.get("parity_failed"):
                write_stop(out, full.dataset, f"{seed} {protocol} {ordering} {label}: {rec['parity']}")
                raise ParityStop(f"{full.dataset} seed={seed} {protocol} {ordering} {label}: {rec['parity']}")
    return records


def _note_final_failures(path: Path):
    for arm, e in sorted(json.loads(path.read_text()).get("controls", {}).items()):
        if e.get("counts_as_task_failure"):
            FINAL_FAILED_ARMS.append({"arm_file": f"{path.stem}__{arm}.json", "status": e.get("status")})


def _budget_layout(full, base, ordering, feats, seed):
    keep = feats + [full.target, "__row_id__"]
    layout = base
    if ordering == "NOISE":
        m, n_tot = n_noise(len(feats)), len(full.frame)
        real = [f for f in feats if not f.startswith("__noise_")] + [full.target, "__row_id__"]
        sl = (lambda df: df[real]) if OPTS.lean_evidence else (lambda df: df)
        layout = type(base)(base.protocol, add_noise(sl(base.train), m, seed, n_tot), add_noise(sl(base.val), m, seed, n_tot),
                            add_noise(sl(base.test), m, seed, n_tot),
                            {c: add_noise(sl(v), m, seed, n_tot) for c, v in base.iid_clients.items()}, base.row_order,
                            base.hashes)
    return type(layout)(layout.protocol, layout.train[keep], layout.val[keep], layout.test[keep],
                        {c: v[keep] for c, v in layout.iid_clients.items()}, layout.row_order, layout.hashes)


def _ident(run_meta, base_hashes, feats):
    return {k: run_meta.get(k) for k in ("params_sha256", "scientific_params_sha256", "evidence_mode",
                                         "prereg_version", "execution_version")} | {
        "layout": base_hashes, "budget_features": list(feats)}


def run_budget(full, base, ordering, ordered, k, seed, timeout, path, run_meta=None):
    run_meta = run_meta or {}
    feats = budget_features(ordering, ordered, k)
    layout = _budget_layout(full, base, ordering, feats, seed)
    cont, cat = types_for(full, layout.train, feats)
    cond = dz.condition_columns(feats, cont)
    out = {"budget_features": feats, "continuous": cont, "categorical": cat, "controls": {}, "parity": {}}
    store = ArmStore(path, _ident(run_meta, base.hashes, feats), JOB_ID[0], RETRY_LIMIT[0])
    scheduled = C.CONTROLS_BY_ORDERING[ordering]
    results, digests = {}, {}
    disc_box = []

    def disc():
        if not OPTS.disc_reuse:
            return None
        if not disc_box:
            disc_box.append(BudgetDisc(layout, cont, cat, full.target))
        return disc_box[0]

    for control in scheduled:
        prev = store.load(control)
        if prev is not None:                                  # arm finished in an earlier attempt: resume
            out["controls"][control] = prev["entry"]
            if prev["entry"].get("counts_as_task_failure"):
                FINAL_FAILED_ARMS.append({"arm_file": store.path(control).name, "status": prev["entry"]["status"]})
            if "parity_digest" in prev["entry"]:
                digests[control] = prev["entry"]["parity_digest"]
            continue
        final_status, final_class = store.decide(control)
        if final_status is not None:                          # retry limit reached: recorded, never re-run
            entry = {"status": final_status, "seconds": 0.0, "peak_rss_mb": None, "failure_class": final_class,
                     "counts_as_task_failure": True, "attempts": store.summary(control)}
            store.save(control, entry)
            FINAL_FAILED_ARMS.append({"arm_file": store.path(control).name, "status": final_status})
            out["controls"][control] = entry
            continue
        store.start(control)
        meter = ArmMeter().start()
        perf, reuse = {}, {}
        try:
            entry, res = _run_one_arm(control, full, layout, feats, cont, cat, cond, timeout, disc, store,
                                      out["controls"], perf, reuse, ordering)
        except OperatorInterrupt:
            store.end(control, "INTERRUPTED", "OPERATOR_INTERRUPT")
            raise
        except BaseException as exc:
            store.end(control, f"PROGRAM_ERROR: {type(exc).__name__}", "PROGRAM_ERROR")
            raise
        entry["resources"] = meter.stop()
        entry["perf"] = perf
        if reuse:
            entry["reuse"] = reuse
        entry["failure_class"] = failure_class(entry["status"])
        if res is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            keep_ev = _keep_evidence(control, ordering)
            for split, ev in (res.evidence.items() if keep_ev else ()):
                ep = path.with_name(path.stem + f"__{control}__{split}.parquet")
                evidence_frame(ev).to_parquet(ep, index=False)
                entry.setdefault("evidence_files", {})[split] = {"file": ep.name,
                                                                 "sha256": hashlib.sha256(ep.read_bytes()).hexdigest()}
            if control in PARITY_ARMS:
                entry["parity_digest"] = digests[control] = parity_digest(res)
                results[control] = res
            elif not OPTS.lean_evidence:
                results[control] = res
            del res
        entry["attempts"] = store.summary(control)
        store.save(control, entry)
        store.end(control, entry["status"], entry["failure_class"])
        out["controls"][control] = entry
    out["parity"] = parity_record(results, out["controls"], scheduled, digests)
    out["parity_failed"] = any(v.get("pass") is False for v in out["parity"].values())
    return out


def _keep_evidence(control, ordering):
    return EVIDENCE_MODE[0] != "none" and (
        EVIDENCE_MODE[0] == "all" or (control in C.EVIDENCE_CORE["controls"] and ordering in C.EVIDENCE_CORE["orderings"]))


def _run_one_arm(control, full, layout, feats, cont, cat, cond, timeout, disc, store, done, perf, reuse, ordering):
    """One arm under the frozen per-arm resource contract. Returns (entry, ArmResult|None)."""
    t0 = perf_counter()
    g = None
    if control == "F1":
        def _global():
            msg = exact_cap_message("EXACT_GLOBAL", cond)
            if msg:
                raise ResourceBlocked("EXACT_GLOBAL_REDUCT_NOT_ATTEMPTED")
            d = disc()
            if d is not None:
                clients = d.clients("FED_IID")
            else:
                cut = dz.fit_method(C.DISCRETIZER, raw_clients_for(layout, "FED_IID"), cont, full.target, cat)
                clients = {c: dz.apply_cuts(v, cut, full.target, cat) for c, v in layout.iid_clients.items()}
            c1 = done.get("C1", {})
            c1_key = c1.get("reuse", {}).get("reduct_input_key")
            if OPTS.f1_compatible_reduct and c1.get("status") == "OK" and c1_key:
                key = global_input_key(clients, cond, full.target)
                reuse["global_input_key"] = key
                if key == c1_key:
                    reuse["global_reduct_source"] = "C1_COMPATIBLE_INPUT_KEY"
                    return tuple(c1["reducts"]["central"]["reduct"])
            reuse["global_reduct_source"] = "COMPUTED"
            return exact_global_reduct(clients, cond, full.target, OPTS, perf)[0]
        gstat, g = guarded(_global, timeout)
        if g is None:
            return {"status": f"{gstat} (global exact reduct)"}, None
    need_candidates = _keep_evidence(control, ordering) or control in PARITY_ARMS or not OPTS.lean_evidence
    status, res = guarded(lambda: fit_control(control, layout, feats, cont, cat, full.target, g, disc(), OPTS, perf,
                                              need_candidates), timeout)
    entry = {"status": status, "seconds": perf_counter() - t0,
             "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0}
    if res is not None:
        entry.update(rows=res.rows, reducts=res.reducts, meta=res.meta, rules=res.rules)
        if control == "F1":
            entry["global_reduct"] = list(g)
        if control == "C1" and OPTS.f1_compatible_reduct and "F1" in C.CONTROLS_BY_ORDERING[ordering]:
            d = disc()
            central = (d.clients("CENTRALIZED")["central"] if d is not None else None)
            if central is not None:
                reuse["reduct_input_key"] = reduct_input_key(central, cond, full.target)
    return entry, res


def _atomic(path: Path, rec: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, default=_json_default))
    tmp.replace(path)


def _json_default(o):
    import numpy as np
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (np.ndarray, tuple, set)):
        return list(o)
    raise TypeError(type(o))


def guard_local(datasets, n_models):
    if os.environ.get("LEM2_PHASE3_REMOTE") == "1":
        return
    for d in datasets:
        m = frozen_meta(d)
        if int(m["used_rows"]) > C.LOCAL_SMOKE_MAX_ROWS or int(m["original_features"]) > C.LOCAL_SMOKE_MAX_FEATURES:
            raise SystemExit(f"{d}: too large for local execution (rows {m['used_rows']}, features "
                             f"{m['original_features']}); formal runs are remote only")
    if n_models > C.LOCAL_SMOKE_MAX_MODELS:
        raise SystemExit(f"{n_models} tasks exceed the local smoke cap {C.LOCAL_SMOKE_MAX_MODELS}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--datasets", required=True)
    ap.add_argument("--seeds", default="1")
    ap.add_argument("--protocols", default="80_20,60_20_20")
    ap.add_argument("--orderings", default=",".join(C.ORDERINGS))
    ap.add_argument("--contract", default="")
    ap.add_argument("--cache", default="data_cache/phase3")
    ap.add_argument("--evidence", default="all", choices=("all", "core", "none"))
    ap.add_argument("--task-log", default="", help="per-task log path (Spark executors); default RUN_LOG.json")
    ap.add_argument("--budgets", default="", help="V3 budget-level job: only these labels (e.g. F8,FULL)")
    ap.add_argument("--job-id", default="")
    ap.add_argument("--job-log", default="", help="V3 scheduler job record (JSON)")
    ap.add_argument("--retry-limit", type=int, default=1)
    ap.add_argument("--accept-v2-checkpoints", action="store_true",
                    help="checkpoint-compatibility audit only: treat complete V2 budget checkpoints as done")
    a = ap.parse_args(argv)
    RETRY_LIMIT[0], ACCEPT_V2[0], JOB_ID[0] = a.retry_limit, a.accept_v2_checkpoints, a.job_id
    budgets = [b for b in a.budgets.split(",") if b]
    signal.signal(signal.SIGTERM, _operator_signal)
    signal.signal(signal.SIGINT, _operator_signal)
    datasets, seeds, protos = a.datasets.split(","), [int(s) for s in a.seeds.split(",")], a.protocols.split(",")
    EVIDENCE_MODE[0] = a.evidence
    remote = os.environ.get("LEM2_PHASE3_REMOTE") == "1"
    if remote and not a.contract:
        raise SystemExit("remote mode requires --contract")
    guard_local(datasets, len(datasets) * len(seeds) * len(protos))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    hashes = param_hashes()
    run_meta = {"prereg_version": C.PREREG_VERSION, "params_sha256": hashes["params_sha256"],
                "scientific_params_sha256": hashes["scientific_params_sha256"],
                "execution_version": EXECUTION_VERSION, "amendment": AMENDMENT,
                "execution": "REMOTE" if remote else "LOCAL_SMOKE", "evidence_mode": a.evidence,
                "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest() if a.contract else ""}
    mf = out / "RUN_MANIFEST.json"
    if mf.exists() and json.loads(mf.read_text())["params_sha256"] != run_meta["params_sha256"]:
        raise SystemExit("frozen parameters changed; use a new output directory")
    if mf.exists() and json.loads(mf.read_text()).get("execution_version") != EXECUTION_VERSION and not a.accept_v2_checkpoints:
        raise SystemExit(f"resume refused: {out} was written by execution version "
                         f"{json.loads(mf.read_text()).get('execution_version', 'V2')!r}; V3 results are a separate run "
                         f"(decision Q9). Use a new output directory (or --accept-v2-checkpoints for the audit only).")
    if not mf.exists():
        tmp = mf.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({**run_meta, "params": C.params(), "param_hashes": hashes,
                                   "exec_opts": OPTS.as_dict()}, indent=1, default=str))
        tmp.replace(mf)
    timeout = C.MODEL_TIMEOUT_SECONDS_REMOTE if remote else C.MODEL_TIMEOUT_SECONDS_LOCAL
    log = []
    interrupted = None
    try:
        _run_all(a, datasets, seeds, protos, budgets, out, timeout, run_meta, remote, log)
    except OperatorInterrupt as exc:
        interrupted = str(exc)
        log.append({"status": f"INTERRUPTED_OPERATOR: {exc}", "failure_class": "OPERATOR_INTERRUPT"})
    log_path = Path(a.task_log) if a.task_log else out / "RUN_LOG.json"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = log_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(log, indent=1))
    tmp.replace(log_path)
    if a.job_log:
        _write_job_log(Path(a.job_log), a.job_id, log, interrupted, out, datasets, budgets)
    print(json.dumps({"tasks": len(log), "complete": sum(r["status"] == "COMPLETE" for r in log)}))
    if interrupted:
        return 75
    return int(any(r["status"] != "COMPLETE" for r in log))


def _run_all(a, datasets, seeds, protos, budgets, out, timeout, run_meta, remote, log):
    for d in datasets:
        try:
            cached = (Path(a.cache) / "prepared" / (d.replace(":", "__", 1) + ".json")).exists()
            if remote and not cached:
                raise FileNotFoundError("remote COMPUTE stage needs a verified FETCH cache entry (no network)")
            full = load_cached(d, a.cache) if cached else load_full(d, a.cache)
        except Exception as exc:  # recorded per dataset; never silently dropped
            log.append({"dataset": d, "status": f"LOAD_FAILED: {type(exc).__name__}: {exc}"[:400],
                        "failure_class": "PROGRAM_ERROR"})
            continue
        full.notes["dynamic_types"] = bool(frozen_meta(d).get("dynamic_types"))
        for s in seeds:
            for p in protos:
                try:
                    run_task(full, s, p, a.orderings.split(","), out, timeout, run_meta, budgets)
                    log.append({"dataset": d, "seed": s, "protocol": p, "status": "COMPLETE"})
                except ParityStop as exc:
                    log.append({"dataset": d, "seed": s, "protocol": p, "status": f"PARITY_STOP: {exc}"[:600],
                                "failure_class": "PARITY_STOP"})
                    break
                except (ResumeRefused, InterruptedTwice) as exc:
                    log.append({"dataset": d, "seed": s, "protocol": p, "status": f"FAILED: {type(exc).__name__}: {exc}"[:400],
                                "failure_class": "PROGRAM_ERROR"})
                except Exception as exc:
                    log.append({"dataset": d, "seed": s, "protocol": p,
                                "status": f"FAILED: {type(exc).__name__}: {exc}"[:400], "failure_class": "PROGRAM_ERROR",
                                "trace": traceback.format_exc()[-1500:]})
            else:
                continue
            break


def _write_job_log(path, job_id, log, interrupted, out, datasets, budgets):
    """Scheduler record: status, failure class and the arms that count as task failures (stop rule)."""
    final_fail = list(FINAL_FAILED_ARMS)
    st = ("INTERRUPTED_OPERATOR" if interrupted else
          "COMPLETE" if log and all(r["status"] == "COMPLETE" for r in log) else
          next((r["status"].split(":")[0] for r in log if r["status"] != "COMPLETE"), "FAILED"))
    fc = next((r.get("failure_class") for r in log if r.get("failure_class")), None)
    rec = {"job_id": job_id, "status": st, "failure_class": fc, "log": log, "final_failed_arms": final_fail}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=1, default=str))
    tmp.replace(path)


if __name__ == "__main__":
    raise SystemExit(main())
