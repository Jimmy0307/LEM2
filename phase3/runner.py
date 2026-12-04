"""Phase 3 task runner: one task = (dataset, seed, protocol); inter-model parallel, checkpoint/resume, fail-closed.

Local mode (default) is SMOKE ONLY: refuses datasets above LOCAL_SMOKE_MAX_ROWS / LOCAL_SMOKE_MAX_FEATURES and
more than LOCAL_SMOKE_MAX_MODELS models. Remote mode needs LEM2_PHASE3_REMOTE=1 and --contract (its SHA-256 is
written into every checkpoint).
usage: python -m phase3.runner --out DIR --datasets A,B --seeds 1,2 --protocols 80_20,60_20_20 [--orderings ...]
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
from .controls import ResourceBlocked, exact_global_reduct, fit_control, make_layout, raw_clients_for
from .evidence import evidence_frame
from .loader import FullSource, frozen_meta, load_cached, load_full
from .orderings import add_noise, budget_features, budgets_for, n_noise, order_features
from fedrs import discretize as dz


EVIDENCE_MODE = ["all"]


class ParityStop(RuntimeError):
    pass


class _Timeout(Exception):
    pass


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
    if old.get("parity_failed"):
        write_stop(out, dataset, f"parity failure recorded in {path.name}")
        raise ParityStop(f"{dataset}: parity failure recorded in {path.name}")
    return True


def parity_record(results: dict, controls: dict, scheduled) -> dict:
    """Exact-parity verdicts for the frozen pairs. A pair is checked only when both arms are scheduled under this
    ordering (F3/F4 are not scheduled under RANDOM/NOISE). Scheduled on both sides but only one ran -> the two
    paths behaved differently (ASYMMETRIC_BLOCK = failure); both blocked -> NOT_EVALUATED."""
    rec = {}
    for a, b in C.EXACT_PARITY_PAIRS:
        if a not in scheduled or b not in scheduled:
            continue
        if a in results and b in results:
            rec[f"{a}=={b}"] = exact_parity(results[a], results[b])
        elif a in results or b in results:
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


def run_task(full: FullSource, seed: int, protocol: str, orderings, out: Path, timeout: int, run_meta: dict):
    frame = full.frame.copy()
    target = full.target
    base = make_layout(frame, target, seed, protocol)
    records = []
    check_stop(out, full.dataset)
    for ordering in orderings:
        cont0, cat0 = types_for(full, base.train, full.features)
        ordered, mi = order_features(ordering, full.features, seed, base.train, cont0, cat0, target)
        for label, k, status in budgets_for(len(full.features)):
            path = out / "checkpoints" / full.dataset.replace(":", "__", 1) / f"seed{seed:02d}__{protocol}__{ordering}__{label}.json"
            check_stop(out, full.dataset)
            if resume_skip(path, run_meta, out, full.dataset):
                continue
            rec = {"dataset": full.dataset, "seed": seed, "protocol": protocol, "ordering": ordering, "budget": label,
                   "k": k, "budget_status": status, **run_meta, "layout": base.hashes, "row_order": base.row_order,
                   "full_prepared_sha256": full.full_prepared_sha256, "ordered_features": ordered,
                   "mi_train_nats": mi, "controls": {}, "parity": {}}
            if status == "APPLICABLE":
                rec.update(run_budget(full, base, ordering, ordered, k, seed, timeout, path))
            rec["complete"] = True
            _atomic(path, rec)
            records.append(path)
            if rec.get("parity_failed"):
                write_stop(out, full.dataset, f"{seed} {protocol} {ordering} {label}: {rec['parity']}")
                raise ParityStop(f"{full.dataset} seed={seed} {protocol} {ordering} {label}: {rec['parity']}")
    return records


def run_budget(full, base, ordering, ordered, k, seed, timeout, path):
    feats = budget_features(ordering, ordered, k)
    layout = base
    if ordering == "NOISE":
        m, n_tot = n_noise(k), len(full.frame)
        layout = type(base)(base.protocol, add_noise(base.train, m, seed, n_tot), add_noise(base.val, m, seed, n_tot),
                            add_noise(base.test, m, seed, n_tot),
                            {c: add_noise(v, m, seed, n_tot) for c, v in base.iid_clients.items()}, base.row_order, base.hashes)
    keep = feats + [full.target, "__row_id__"]
    layout = type(layout)(layout.protocol, layout.train[keep], layout.val[keep], layout.test[keep],
                          {c: v[keep] for c, v in layout.iid_clients.items()}, layout.row_order, layout.hashes)
    cont, cat = types_for(full, layout.train, feats)
    out = {"budget_features": feats, "continuous": cont, "categorical": cat, "controls": {}, "parity": {}}
    results = {}
    for control in C.CONTROLS_BY_ORDERING[ordering]:
        g = None
        if control == "F1":
            def _global():
                cond = dz.condition_columns(feats, cont)
                cut = dz.fit_method(C.DISCRETIZER, raw_clients_for(layout, "FED_IID"), cont, full.target, cat)
                disc = {c: dz.apply_cuts(v, cut, full.target, cat) for c, v in layout.iid_clients.items()}
                return exact_global_reduct(disc, cond, full.target)[0]
            gstat, g = guarded(_global, timeout)
            if g is None:
                out["controls"][control] = {"status": f"{gstat} (global exact reduct)"}
                continue
        t0 = perf_counter()
        status, res = run_arm(control, layout, feats, cont, cat, full.target, timeout, g)
        entry = {"status": status, "seconds": perf_counter() - t0,
                 "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0}
        if res is not None:
            results[control] = res
            entry.update(rows=res.rows, reducts=res.reducts, meta=res.meta, rules=res.rules)
            if control == "F1":
                entry["global_reduct"] = list(g)
            path.parent.mkdir(parents=True, exist_ok=True)
            keep_ev = EVIDENCE_MODE[0] != "none" and (
                EVIDENCE_MODE[0] == "all" or (control in C.EVIDENCE_CORE["controls"] and ordering in C.EVIDENCE_CORE["orderings"]))
            for split, ev in (res.evidence.items() if keep_ev else ()):
                ep = path.with_name(path.stem + f"__{control}__{split}.parquet")
                evidence_frame(ev).to_parquet(ep, index=False)
                entry.setdefault("evidence_files", {})[split] = {"file": ep.name,
                                                                 "sha256": hashlib.sha256(ep.read_bytes()).hexdigest()}
        out["controls"][control] = entry
    out["parity"] = parity_record(results, out["controls"], C.CONTROLS_BY_ORDERING[ordering])
    out["parity_failed"] = any(v.get("pass") is False for v in out["parity"].values())
    return out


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
    a = ap.parse_args(argv)
    datasets, seeds, protos = a.datasets.split(","), [int(s) for s in a.seeds.split(",")], a.protocols.split(",")
    EVIDENCE_MODE[0] = a.evidence
    remote = os.environ.get("LEM2_PHASE3_REMOTE") == "1"
    if remote and not a.contract:
        raise SystemExit("remote mode requires --contract")
    guard_local(datasets, len(datasets) * len(seeds) * len(protos))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    run_meta = {"prereg_version": C.PREREG_VERSION, "params_sha256": C.params_sha256(),
                "execution": "REMOTE" if remote else "LOCAL_SMOKE", "evidence_mode": a.evidence,
                "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest() if a.contract else ""}
    mf = out / "RUN_MANIFEST.json"
    if mf.exists() and json.loads(mf.read_text())["params_sha256"] != run_meta["params_sha256"]:
        raise SystemExit("frozen parameters changed; use a new output directory")
    if not mf.exists():
        tmp = mf.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({**run_meta, "params": C.params()}, indent=1, default=str))
        tmp.replace(mf)
    timeout = C.MODEL_TIMEOUT_SECONDS_REMOTE if remote else C.MODEL_TIMEOUT_SECONDS_LOCAL
    log = []
    for d in datasets:
        try:
            cached = (Path(a.cache) / "prepared" / (d.replace(":", "__", 1) + ".json")).exists()
            if remote and not cached:
                raise FileNotFoundError("remote COMPUTE stage needs a verified FETCH cache entry (no network)")
            full = load_cached(d, a.cache) if cached else load_full(d, a.cache)
        except Exception as exc:  # recorded per dataset; never silently dropped
            log.append({"dataset": d, "status": f"LOAD_FAILED: {type(exc).__name__}: {exc}"[:400]})
            continue
        full.notes["dynamic_types"] = bool(frozen_meta(d).get("dynamic_types"))
        for s in seeds:
            for p in protos:
                try:
                    run_task(full, s, p, a.orderings.split(","), out, timeout, run_meta)
                    log.append({"dataset": d, "seed": s, "protocol": p, "status": "COMPLETE"})
                except ParityStop as exc:
                    log.append({"dataset": d, "seed": s, "protocol": p, "status": f"PARITY_STOP: {exc}"[:600]})
                    break
                except Exception as exc:
                    log.append({"dataset": d, "seed": s, "protocol": p,
                                "status": f"FAILED: {type(exc).__name__}: {exc}"[:400], "trace": traceback.format_exc()[-1500:]})
            else:
                continue
            break
    log_path = Path(a.task_log) if a.task_log else out / "RUN_LOG.json"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = log_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(log, indent=1))
    tmp.replace(log_path)
    print(json.dumps({"tasks": len(log), "complete": sum(r["status"] == "COMPLETE" for r in log)}))
    return int(any(r["status"] != "COMPLETE" for r in log))


if __name__ == "__main__":
    raise SystemExit(main())
