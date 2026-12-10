"""Checkpoint compatibility audit (acceptance gate 13; decisions Q2 / Q9). Never modifies the audited run.

For a V2 run directory (e.g. the archived V2 pilot, read-only):
  1. inventory  every budget checkpoint: parse status, complete flag, params SHA, prereg, evidence mode,
                execution version, arm statuses, parity flags; temp / partial files; STOP markers; RUN_MANIFEST.
                The checkpoint count reported is the ACTUAL count on disk (decision Q2), per dataset.
  2. identity   V3 compatibility verdict per file: same params_sha256 / prereg / evidence mode -> COMPATIBLE_V2
                (resumable by V3 only with --accept-v2-checkpoints; formal V3 results are a separate run, Q9).
  3. recompute  optional (--cache, --sample N): recompute N sampled complete budgets with the V3 runner and compare
                field by field with the V2 file (phase3.compare_v2_v3 on the sampled set).
  4. resume     optional (--resume-test): copy the sampled V2 checkpoints into a scratch run, leave one out, and check
                (a) V3 default refuses to resume over V2 checkpoints, (b) --accept-v2-checkpoints completes the
                missing budget only, and the result equals the V2 file field by field.

V3.1 (non-destructive, resumable; see phase3.audit_state for the state layout and the compatibility rules R1-R5):
  * nothing is deleted: sample_v2 / sample_v3 / resume_* are reused across invocations; the sample is frozen in
    AUDIT_SAMPLE_MANIFEST.json and verified on every invocation (never resampled or replaced);
  * finished budgets and finished arms (OK or finalized RESOURCE_BLOCKED, e.g. TIMEOUT) are never recomputed or
    retried; an incomplete budget resumes at its first unfinished arm; attempt histories are append-only;
  * recomputation runs as budget-level jobs of the V3 scheduler (phase3.audit_exec): --workers 1 (default) is
    sequential, --workers N is bounded by the contract memory tiers / budget; outputs are identical either way;
  * per-budget comparison evidence is persisted as soon as a budget completes; the report separates completion,
    scientific success, parity and resource failures; exit 0 COMPATIBLE, 1 NOT_COMPATIBLE (comparison difference,
    V3 parity stop or integrity failure), 2 refused (a compatibility rule failed; checked before anything is
    written), 5 INCOMPLETE (resume later with the same command), 6 BLOCKED (a budget job FAILED, e.g. a program or
    I/O error: diagnose, then resume with --requeue-failed-jobs --requeue-diagnosis FILE naming the approved jobs),
    4 circuit breaker open, 75 operator stop;
  * a verified batch deadline (launcher record, phase3.batch_deadline) does not consume an arm retry (decision D3);
  * --status-only computes nothing: it still takes the OUT lock, appends START / END to the ledger, freezes the
    sample on first use, copies the sampled V2 files and rewrites the reports (previous ones archived first).
usage: python -m phase3.checkpoint_audit RUN_V2 OUT [--cache CACHE --sample N --seed S --resume-test --contract CONTRACT
       --workers N --memory-budget-gib G --legacy-producer-commit SHA --no-stage-profile --status-only
       --requeue-failed-jobs --requeue-diagnosis FILE]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from . import audit_state as S
from .exec_config import EXECUTION_VERSION, param_hashes
from . import config as C

EXIT_INCOMPLETE = 5
EXIT_BLOCKED = 6
DEFAULT_CONTRACT = Path(__file__).resolve().parent / "remote" / "REMOTE_EXPERIMENT_CONTRACT_V3.json"


def _sha(p: Path):
    return S.sha_file(p)


def inventory(run: Path):
    hashes = param_hashes()
    rows, per_ds = [], defaultdict(Counter)
    for p in sorted(run.glob("checkpoints/*/*.json")):
        ds = p.parent.name
        r = {"file": p.relative_to(run).as_posix(), "dataset_dir": ds, "bytes": p.stat().st_size}
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError) as exc:
            r.update(parse="ERROR", verdict="UNREADABLE", detail=str(exc)[:200])
            rows.append(r)
            per_ds[ds]["unreadable"] += 1
            continue
        st = Counter(("OK" if e.get("status") == "OK" else str(e.get("status", "")).split(":")[0])
                     for e in rec.get("controls", {}).values())
        r.update(parse="OK", complete=bool(rec.get("complete")), params_sha256=rec.get("params_sha256"),
                 prereg_version=rec.get("prereg_version"), evidence_mode=rec.get("evidence_mode"),
                 execution_version=rec.get("execution_version", "V2"), budget_status=rec.get("budget_status"),
                 parity_failed=bool(rec.get("parity_failed")), arms=sum(st.values()), arms_ok=st.get("OK", 0),
                 arm_status_counts=json.dumps(dict(st), sort_keys=True))
        same = rec.get("params_sha256") == hashes["params_sha256"] and rec.get("prereg_version") == C.PREREG_VERSION
        if not rec.get("complete"):
            r["verdict"] = "INCOMPLETE"
        elif not same:
            r["verdict"] = "INCOMPATIBLE_PARAMS"
        elif rec.get("execution_version") == EXECUTION_VERSION:
            r["verdict"] = "V3"
        else:
            r["verdict"] = "COMPATIBLE_V2"
        rows.append(r)
        per_ds[ds][r["verdict"]] += 1
    temps = [p.relative_to(run).as_posix() for p in run.glob("checkpoints/**/*.tmp")]
    stops = [p.name for p in run.glob("STOP/*.json")]
    mf = run / "RUN_MANIFEST.json"
    manifest = json.loads(mf.read_text()) if mf.exists() else {}
    return rows, per_ds, temps, stops, manifest


def _run(cmd, cwd, *, contract=""):
    # Only an explicit, validated contract enables remote audit execution. A leaked
    # parent environment must never bypass the normal local smoke guard.
    env = {**os.environ, "PYTHONHASHSEED": "0", "LEM2_PHASE3_REMOTE": "1" if contract else "0"}
    if contract:
        spec = validate_contract(contract)
        env.update({k: str(v) for k, v in spec["scheduler"]["thread_env"].items()})
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env)
    return p.returncode, (p.stdout + p.stderr)[-3000:]


def validate_contract(path):
    spec = json.loads(Path(path).read_text())
    hashes = param_hashes()
    expected = {"params_sha256": hashes["params_sha256"],
                "scientific_params_sha256": hashes["scientific_params_sha256"],
                "resource_limits_sha256": hashes["resource_limits_sha256"],
                "execution_version": EXECUTION_VERSION}
    if any(spec.get(k) != value for k, value in expected.items()):
        raise ValueError("audit contract does not match this execution version and frozen parameter hashes")
    if spec["limits"]["arm_timeout_seconds"] != C.MODEL_TIMEOUT_SECONDS_REMOTE:
        raise ValueError("audit contract arm timeout differs from frozen remote timeout")
    return spec


def contract_args(contract):
    return ["--contract", str(Path(contract).resolve())] if contract else []


def recompute(run: Path, out: Path, cache: str, sample, repo: Path, evidence: str, contract="", *, manifest=None,
              workers=1, memory_budget_gib=None, profile=True, attempt_id="", order="light_first",
              stop_after_jobs=0, diagnosis_ack="", requeue_approval=None):
    """Recompute the sampled budgets that are not finished yet (never deletes; resumes partial budgets)."""
    from .audit_exec import job_tail, run_budgets
    from .compare_v2_v3 import compare
    manifest = manifest or S.manifest_for(run, [r["file"] for r in sample], evidence=evidence)
    S.stage_v2_copies(run, out, manifest)
    cpath = contract or str(DEFAULT_CONTRACT)
    ex = run_budgets(out, manifest, cpath, json.loads(Path(cpath).read_text()), cache, workers=workers,
                     memory_budget_gib=memory_budget_gib, profile=profile, remote=bool(contract),
                     attempt_id=attempt_id, order=order, stop_after_jobs=stop_after_jobs, diagnosis_ack=diagnosis_ack,
                     requeue_approval=requeue_approval)
    v3 = out / "sample_v3"
    runs = []
    for e in manifest["budgets"]:
        from .audit_exec import audit_job_id
        jid = audit_job_id(e)
        j = ex["jobs"][jid]
        last = next((at for at in reversed(j.get("attempts", [])) if "returncode" in at), {})
        rc = last.get("returncode")
        failed = j["state"] in ("FAILED", "PARITY_STOP")
        runs.append({"file": e["file"], "job_state": j["state"], "v3_rc": rc,
                     "log_tail": job_tail(v3, jid) if failed else ""})
    states = S.budget_states(v3, manifest)
    evidence_recs = [S.persist_budget_evidence(out, e, attempt_id) for e, s in zip(manifest["budgets"], states)
                     if s["state"] == "COMPLETE"]
    counts, table, succ, mism = compare(str(out / "sample_v2"), str(v3))
    done = sum(1 for s in states if s["state"] == "COMPLETE")
    terminal = sum(1 for r in runs if r["job_state"] in ("COMPLETE", "FAILED", "PARITY_STOP"))
    S.atomic_json(out / "RECOMPUTE_PROGRESS.json", {"attempt_id": attempt_id, "completed_samples": terminal,
                                                    "complete_budgets": done, "total_samples": len(runs), "runs": runs})
    return {"sampled": len(manifest["budgets"]), "runner_failures": sum(1 for r in runs if r["job_state"] in
                                                                         ("FAILED", "PARITY_STOP")),
            "failed_jobs": sum(1 for r in runs if r["job_state"] == "FAILED"),
            "parity_stops": sum(1 for r in runs if r["job_state"] == "PARITY_STOP"),
            "non_resumable_budgets": sum(1 for r in runs if r["job_state"] in ("PARITY_STOP", "SKIPPED_STOPPED_LINE")),
            "requeued_jobs": ex.get("requeued", []),
            "complete_budgets": done, "pending_budgets": len(states) - done,
            "compare": dict(counts), "fields_compared": sum(t["compared"] for t in table),
            "field_differences": sum(t["different"] for t in table), "success_set_changes": succ,
            "mismatches": mism[:50], "runs": runs, "scheduler_exit": ex["scheduler_exit"],
            "execution_policy": ex["policy"], "runner_module": ex["runner_module"],
            "evidence_records": len([r for r in evidence_recs if r]),
            "job_failure_classes": dict(_job_classes(ex["jobs"]))}


def _job_classes(jobs):
    from .audit_exec import job_failure_classes
    return job_failure_classes(jobs)


def _copy_if_absent(src: Path, dst: Path):
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def resume_test(run: Path, out: Path, cache: str, sample, repo: Path, evidence: str, contract=""):
    """Resume over V2 checkpoints: refused by default, completes only the missing budget with the audit flag.
    V3.1: the scratch runs are kept and reused (a finished accept-mode budget is not recomputed)."""
    from .compare_v2_v3 import compare
    src = out / "sample_v2"
    by_task = defaultdict(list)
    for r in sample:
        rec = json.loads((src / r["file"]).read_text())
        by_task[(rec["dataset"], rec["seed"], rec["protocol"], rec["ordering"])].append((r["file"], rec["budget"]))
    key, files = max(by_task.items(), key=lambda kv: len(kv[1]))
    ds, seed, proto, ordering = key
    res = {"task": list(key), "budgets": [b for _f, b in files]}
    removed = files[-1][0]
    for mode in ("default", "accept"):
        d = out / f"resume_{mode}"
        reused = d.exists()
        for f, _b in files[:-1]:
            _copy_if_absent(src / f, d / f)
            if S.sha_file(d / f) != S.sha_file(src / f):
                raise S.AuditRefused(f"resume_{mode}/{f} differs from its sample_v2 source")
            for ev in (src / f).parent.glob(Path(f).stem + "__*.parquet"):
                _copy_if_absent(ev, (d / f).parent / ev.name)
        if (run / "RUN_MANIFEST.json").exists():
            _copy_if_absent(run / "RUN_MANIFEST.json", d / "RUN_MANIFEST.json")
        mt = {f: (d / f).stat().st_mtime_ns for f, _b in files[:-1]}
        cmd = [sys.executable, "-m", "phase3.runner", "--out", str(d), "--datasets", ds, "--seeds", str(seed),
               "--protocols", proto, "--orderings", ordering, "--budgets", ",".join(b for _f, b in files),
               "--cache", cache, "--evidence", evidence] + (["--accept-v2-checkpoints"] if mode == "accept" else [])
        rc, log = _run(cmd + contract_args(contract), repo, contract=contract)
        runlog = json.loads((d / "RUN_LOG.json").read_text()) if (d / "RUN_LOG.json").exists() else []
        refused = "resume refused" in log or any("resume refused" in r.get("status", "") for r in runlog)
        untouched = all((d / f).stat().st_mtime_ns == m for f, m in mt.items())
        res[mode] = {"rc": rc, "refused": refused, "v2_files_untouched": untouched, "scratch_reused": reused,
                     "missing_recomputed": (d / removed).exists(), "log_tail": log[-1000:] if rc else ""}
        if mode == "accept" and (d / removed).exists():
            counts, table, succ, mism = compare(str(src), str(d))
            res[mode].update(fields_compared=sum(t["compared"] for t in table),
                             field_differences=sum(t["different"] for t in table), mismatches=mism[:20],
                             success_set_changes=succ)
    res["pass"] = bool(res["default"]["refused"] and res["default"]["rc"] != 0 and not res["default"]["missing_recomputed"]
                       and res["default"]["v2_files_untouched"] and res["accept"]["rc"] == 0
                       and res["accept"]["missing_recomputed"] and res["accept"]["v2_files_untouched"]
                       and res["accept"].get("field_differences", 1) == 0 and not res["accept"].get("mismatches"))
    S.atomic_json(out / "RESUME_TEST.json", res)
    return res


def _parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("out")
    ap.add_argument("--cache", default="")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--resume-test", action="store_true")
    ap.add_argument("--contract", default="", help="explicit V3 contract for remote audit recompute/resume; preserves local smoke guards otherwise")
    ap.add_argument("--workers", type=int, default=1, help="V3.1: concurrent budget jobs (bounded by memory tiers)")
    ap.add_argument("--memory-budget-gib", type=float, default=None, help="V3.1: lower than the contract budget only")
    ap.add_argument("--order", default="light_first", choices=("light_first", "cost_desc", "shuffled"))
    ap.add_argument("--legacy-producer-commit", default="", help="V3.1: commit that wrote a pre-V3.1 audit OUT (R3)")
    ap.add_argument("--no-stage-profile", action="store_true", help="V3.1: run the plain runner (no stage records)")
    ap.add_argument("--status-only", action="store_true", help="V3.1: report the state on disk; compute nothing")
    ap.add_argument("--diagnosis-ack", default="", help="V3.1: acknowledge an open scheduler circuit breaker")
    ap.add_argument("--stop-after-jobs", type=int, default=0, help="tests only: launch at most N budget jobs")
    ap.add_argument("--requeue-failed-jobs", action="store_true",
                    help="V3.1 operator decision after diagnosis: the approved FAILED budget jobs become PENDING again "
                         "(recorded; finalized arms are never retried; PARITY_STOP is never re-queued)")
    ap.add_argument("--requeue-diagnosis", default="",
                    help="V3.1 (D4): JSON {diagnosis, approved_by, jobs: [...]}, required by --requeue-failed-jobs")
    return ap


def main(argv=None):
    ap = _parser()
    a = ap.parse_args(argv)
    if a.workers < 1:
        ap.error("--workers must be >= 1")
    if a.contract:
        validate_contract(a.contract)
    run, out = Path(a.run).resolve(), Path(a.out).resolve()
    if out == run or run in out.parents or out in run.parents:
        raise SystemExit("OUT must be disjoint from the audited run directory (neither inside nor containing it)")
    out.mkdir(parents=True, exist_ok=True)
    try:
        with S.AuditLock(out):
            return _audit(a, run, out)
    except S.AuditRefused as exc:
        print(exc.msg, file=sys.stderr)
        return S.EXIT_REFUSED


def _audit(a, run: Path, out: Path):
    repo = Path(__file__).resolve().parents[1]
    fingerprint = S.compute_fingerprint(repo)
    remote = bool(a.contract)
    cpath = a.contract or str(DEFAULT_CONTRACT)
    contract_sha = _sha(Path(cpath))
    legacy = S.legacy_state(out)
    attempt_id = S.start_attempt(out, {"commit": S.code_commit(repo), "compute_fingerprint": fingerprint,
                                       "contract_sha256": contract_sha, "execution": "REMOTE" if remote else "LOCAL_SMOKE",
                                       "workers": a.workers, "status_only": a.status_only, "legacy_out": legacy,
                                       "requeue_failed_jobs": a.requeue_failed_jobs, "argv": sys.argv[1:]})
    status, rep = "ERROR", {}
    try:
        ctx = SimpleNamespace(a=a, run=run, out=out, repo=repo, fingerprint=fingerprint, remote=remote, cpath=cpath,
                              contract_sha=contract_sha, legacy=legacy, attempt_id=attempt_id)
        rep = _audit_body(ctx)
        status = rep["status"]
        return _exit_code(rep)
    except S.AuditRefused as exc:
        status = "REFUSED"
        rep = {"refusal": exc.msg}
        raise
    finally:
        S.append_ledger(out, {"event": "END", "attempt_id": attempt_id, "utc": S.now(), "status": status,
                              "refusal": rep.get("refusal"),
                              "statistics": rep.get("statistics", {}).get("completion")})


def _exit_code(rep):
    if rep["status"] == "COMPATIBLE":
        return 0
    if rep["status"] == "NOT_COMPATIBLE":
        return 1
    if rep["status"] == "BLOCKED":
        return EXIT_BLOCKED
    rc = rep.get("recompute", {}).get("scheduler_exit")
    return rc if rc in (4, 75) else EXIT_INCOMPLETE


def _preflight(c, rows):
    """Every compatibility check (R1-R5, legacy adoption, memory policy). Raises AuditRefused; writes nothing."""
    a, out = c.a, c.out
    fresh = S.derive_sample(c.run, rows, a.seed, a.sample)
    adoption = {"legacy_out": c.legacy, "rules": "R1-R5 (phase3.audit_state)"}
    if c.legacy:
        adoption["legacy_progress_files"] = len(S.check_legacy_progress(out, fresh))
        adoption["legacy_producer"] = S.check_producer(a.legacy_producer_commit, c.fingerprint)
    bad_fp = sorted(fp for fp in S.producer_fingerprints(out) if not S.fingerprint_compatible(fp, c.fingerprint))
    adoption["declared_equivalences_used"] = sorted(
        S.DECLARED_EQUIVALENCES[fp]["change"] for fp in S.producer_fingerprints(out) | (
            {S.KNOWN_PRODUCER_FINGERPRINTS[adoption["legacy_producer"]]} if adoption.get("legacy_producer") else set())
        if fp != c.fingerprint and fp in S.DECLARED_EQUIVALENCES)
    if bad_fp:
        raise S.AuditRefused(f"earlier computing invocations ran with another compute fingerprint {bad_fp} (R3)")
    man = S.verify_sample(out, fresh)
    run_meta = S.expected_run_meta(c.contract_sha, c.remote, man["evidence_mode"])
    adoption["v3_state"] = S.check_v3_state(out / "sample_v3", man, run_meta)
    S.check_v2_sources(c.run, out, man)
    if a.requeue_failed_jobs or a.requeue_diagnosis:
        from .audit_exec import check_requeue_approval
        if not a.requeue_failed_jobs or a.status_only:
            raise S.AuditRefused("--requeue-diagnosis is only used together with --requeue-failed-jobs (not status-only)")
        adoption["requeue_approval"] = check_requeue_approval(a.requeue_diagnosis, out, man)
    if not a.status_only:
        from .audit_exec import audit_contract
        audit_contract(json.loads(Path(c.cpath).read_text()), man["evidence_mode"], a.workers, a.memory_budget_gib)
    return fresh, man, adoption


def _audit_body(c):
    a, run, out = c.a, c.run, c.out
    rows, per_ds, temps, stops, manifest = inventory(run)
    pre = _preflight(c, rows) if a.sample and a.cache else None
    archived = S.archive_reports(out, c.attempt_id)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(out / "CHECKPOINT_INVENTORY.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols or ["file"])
        w.writeheader()
        w.writerows(rows)
    verdicts = Counter(r["verdict"] for r in rows)
    rep = {"run": str(run), "audit_code_execution_version": EXECUTION_VERSION, "params_sha256": param_hashes()["params_sha256"],
           "checkpoint_files": len(rows), "verdicts": dict(verdicts),
           "complete_budget_checkpoints": sum(1 for r in rows if r.get("complete")),
           "per_dataset": {k: dict(v) for k, v in sorted(per_ds.items())}, "temp_files": temps, "stop_markers": stops,
           "run_manifest": {k: manifest.get(k) for k in ("params_sha256", "prereg_version", "evidence_mode",
                                                         "execution", "contract_sha256", "execution_version")},
           "arm_files_v3": len(list(run.glob("checkpoints/*/arms/*.json"))),
           "audit_execution": "REMOTE" if c.remote else "LOCAL_SMOKE",
           "audit_commit": S.code_commit(c.repo), "audit_contract_sha256": c.contract_sha if a.contract else "",
           "audit_version": "V3.1", "attempt_id": c.attempt_id, "compute_fingerprint": c.fingerprint,
           "archived_previous_reports": archived}
    if pre is not None:
        _sampled(c, rep, *pre)
    rep["status"] = _status(rep, verdicts)
    (out / "CHECKPOINT_AUDIT.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: rep.get(k) for k in ("status", "checkpoint_files", "verdicts")}))
    return rep


def _sampled(c, rep, fresh, man, adoption):
    a, run, out, attempt_id = c.a, c.run, c.out, c.attempt_id
    if c.legacy and not (out / S.LEGACY_INVENTORY).exists():
        S.atomic_json(out / S.LEGACY_INVENTORY, {"attempt_id": attempt_id, "utc": S.now(),
                                                 "files": S.tree_inventory(out, ("sample_v2", "sample_v3",
                                                                                 "resume_default", "resume_accept")),
                                                 "progress": json.loads((out / "RECOMPUTE_PROGRESS.json").read_text())
                                                 if (out / "RECOMPUTE_PROGRESS.json").exists() else None})
    man = S.load_or_freeze_sample(out, fresh, attempt_id)
    v3 = out / "sample_v3"
    S.stage_v2_copies(run, out, man)
    before = S.integrity_snapshot(v3) if v3.exists() else {"checkpoints": {}, "attempts": {}}
    rep["sample"] = {"seed": man["sample_seed"], "size": len(man["budgets"]), "pool_size": man["pool_size"],
                     "evidence_mode": man["evidence_mode"], "frozen_utc": man.get("frozen_utc")}
    rep["adoption"] = adoption
    sample = [{"file": e["file"]} for e in man["budgets"]]
    if a.status_only:
        rep["recompute"] = _status_only(out, man, attempt_id)
    else:
        S.append_ledger(out, {"event": "COMPUTE_BEGIN", "attempt_id": attempt_id, "utc": S.now(),
                              "compute_fingerprint": c.fingerprint})
        if c.legacy or (out / S.LEGACY_INVENTORY).exists():
            from . import batch_deadline as BD
            adoption["reconciled_legacy_attempts"] = S.reconcile_legacy_attempts(out)
            adoption["batch_deadline_closed_attempts"] = S.close_legacy_deadline_attempts(out, BD.read_log())
        rep["recompute"] = recompute(run, out, a.cache, sample, c.repo, man["evidence_mode"], contract=a.contract,
                                     manifest=man, workers=a.workers, memory_budget_gib=a.memory_budget_gib,
                                     profile=not a.no_stage_profile, attempt_id=attempt_id, order=a.order,
                                     stop_after_jobs=a.stop_after_jobs, diagnosis_ack=a.diagnosis_ack,
                                     requeue_approval=adoption.get("requeue_approval"))
    after = S.integrity_snapshot(v3) if v3.exists() else {"checkpoints": {}, "attempts": {}}
    integ = {**S.verify_integrity(before, after), "attempt_id": attempt_id}
    S.atomic_json(out / S.INTEGRITY, integ)
    rep["integrity"] = integ
    states = S.budget_states(v3, man)
    evid = [json.loads(p.read_text()) for e in man["budgets"] for p in [S.evidence_path(out, e)] if p.exists()]
    rep["budget_states"] = [{k: s[k] for k in ("budget_id", "state", "arms_expected", "arms_recorded")} for s in states]
    rep["statistics"] = S.statistics(states, evid, Counter(rep["recompute"].get("job_failure_classes", {})))
    if a.resume_test and sample:
        rc = rep["recompute"]
        if rc.get("pending_budgets", 0) == 0 and rc.get("scheduler_exit", 0) not in (4, 75):
            rep["resume"] = resume_test(run, out, a.cache, sample, c.repo, man["evidence_mode"], contract=a.contract)
        else:
            rep["resume"] = {"pass": None, "deferred": "recompute incomplete; the resume test runs after the sample"}


def _status_only(out, man, attempt_id):
    from .compare_v2_v3 import compare
    v3 = out / "sample_v3"
    states = S.budget_states(v3, man)
    for e, s in zip(man["budgets"], states):
        if s["state"] == "COMPLETE":
            S.persist_budget_evidence(out, e, attempt_id)
    counts, table, succ, mism = compare(str(out / "sample_v2"), str(v3)) if v3.exists() else (Counter(), [], [], [])
    done = sum(1 for s in states if s["state"] == "COMPLETE")
    return {"sampled": len(states), "runner_failures": 0, "complete_budgets": done, "pending_budgets": len(states) - done,
            "compare": dict(counts), "fields_compared": sum(t["compared"] for t in table),
            "field_differences": sum(t["different"] for t in table), "success_set_changes": succ,
            "mismatches": mism[:50], "runs": [], "scheduler_exit": None, "status_only": True}


def _status(rep, verdicts):
    ok = verdicts.get("UNREADABLE", 0) == 0 and verdicts.get("INCOMPATIBLE_PARAMS", 0) == 0
    rc = rep.get("recompute")
    if rc is not None:
        if rc.get("parity_stops") or rc["field_differences"] or rc["mismatches"] or \
                not rep.get("integrity", {}).get("pass", True):
            return "NOT_COMPATIBLE"
        if rc.get("failed_jobs"):
            return "BLOCKED"                  # operator decision: --requeue-failed-jobs after diagnosis
        if rc.get("pending_budgets", 0):
            return "INCOMPLETE"
        ok = ok and rc["compare"].get("common", 0) == rc["sampled"] and not rc["compare"].get("only_v2", 0) \
            and not rc["compare"].get("only_v3", 0)
    if "resume" in rep:
        if rep["resume"].get("pass") is None:
            return "INCOMPLETE" if ok else "NOT_COMPATIBLE"
        ok = ok and rep["resume"]["pass"]
    return "COMPATIBLE" if ok else "NOT_COMPATIBLE"


if __name__ == "__main__":
    raise SystemExit(main())
