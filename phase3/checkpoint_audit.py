"""Checkpoint compatibility audit (acceptance gate 13; decisions Q2 / Q9). Never modifies the audited run.

For a V2 run directory (e.g. the archived V2 pilot, read-only):
  1. inventory  every budget checkpoint: parse status, complete flag, params SHA, prereg, evidence mode,
                execution version, arm statuses, parity flags; temp / partial files; STOP markers; RUN_MANIFEST.
                The checkpoint count reported is the ACTUAL count on disk (decision Q2), per dataset.
  2. identity   V3 compatibility verdict per file: same params_sha256 / prereg / evidence mode -> COMPATIBLE_V2
                (resumable by V3 only with --accept-v2-checkpoints; formal V3 results are a separate run, Q9).
  3. recompute  optional (--cache, --sample N): recompute N sampled complete budgets with the V3 runner in a scratch
                directory and compare field by field with the V2 file (phase3.compare_v2_v3 on the sampled set).
  4. resume     optional (--resume-test): copy the sampled V2 checkpoints into a scratch run, remove one, and check
                (a) V3 default refuses to resume over V2 checkpoints, (b) --accept-v2-checkpoints completes the
                missing budget only, and the result equals the V2 file field by field.
usage: python -m phase3.checkpoint_audit RUN_V2 OUT [--cache CACHE --sample N --seed S --resume-test --contract CONTRACT]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .exec_config import EXECUTION_VERSION, param_hashes
from . import config as C


def _sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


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


def recompute(run: Path, out: Path, cache: str, sample, repo: Path, evidence: str, contract=""):
    from .compare_v2_v3 import compare
    scratch_v2, scratch_v3 = out / "sample_v2", out / "sample_v3"
    for d in (scratch_v2, scratch_v3):
        shutil.rmtree(d, ignore_errors=True)
    results = []
    for index, r in enumerate(sample, 1):
        print(json.dumps({"audit_sample_started": index, "sampled": len(sample), "file": r["file"]}), flush=True)
        rec = json.loads((run / r["file"]).read_text())
        dst = scratch_v2 / r["file"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(run / r["file"], dst)
        for ev in (run / r["file"]).parent.glob(Path(r["file"]).stem + "__*.parquet"):
            shutil.copy2(ev, dst.parent / ev.name)
        rc, log = _run([sys.executable, "-m", "phase3.runner", "--out", str(scratch_v3), "--datasets", rec["dataset"],
                        "--seeds", str(rec["seed"]), "--protocols", rec["protocol"], "--orderings", rec["ordering"],
                        "--budgets", rec["budget"], "--cache", cache, "--evidence", evidence] + contract_args(contract),
                       repo, contract=contract)
        results.append({"file": r["file"], "v3_rc": rc, "log_tail": log[-1000:] if rc else ""})
        progress = {"completed_samples": index, "total_samples": len(sample), "runs": results}
        tmp = out / "RECOMPUTE_PROGRESS.tmp"
        tmp.write_text(json.dumps(progress, indent=1))
        tmp.replace(out / "RECOMPUTE_PROGRESS.json")
        print(json.dumps({"audit_sample_finished": index, **results[-1]}), flush=True)
    counts, table, succ, mism = compare(str(scratch_v2), str(scratch_v3))
    return {"sampled": len(sample), "runner_failures": sum(1 for x in results if x["v3_rc"]),
            "compare": dict(counts), "fields_compared": sum(t["compared"] for t in table),
            "field_differences": sum(t["different"] for t in table), "success_set_changes": succ,
            "mismatches": mism[:50], "runs": results}


def resume_test(run: Path, out: Path, cache: str, sample, repo: Path, evidence: str, contract=""):
    """Resume over V2 checkpoints: refused by default, completes only the missing budget with the audit flag."""
    from .compare_v2_v3 import compare
    src = out / "sample_v2"
    by_task = defaultdict(list)
    for r in sample:
        rec = json.loads((src / r["file"]).read_text())
        by_task[(rec["dataset"], rec["seed"], rec["protocol"], rec["ordering"])].append((r["file"], rec["budget"]))
    key, files = max(by_task.items(), key=lambda kv: len(kv[1]))
    ds, seed, proto, ordering = key
    res = {"task": list(key), "budgets": [b for _f, b in files]}
    for mode in ("default", "accept"):
        d = out / f"resume_{mode}"
        shutil.rmtree(d, ignore_errors=True)
        for f, _b in files:
            (d / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / f, d / f)
            for ev in (src / f).parent.glob(Path(f).stem + "__*.parquet"):
                shutil.copy2(ev, (d / f).parent / ev.name)
        if (run / "RUN_MANIFEST.json").exists():
            shutil.copy2(run / "RUN_MANIFEST.json", d / "RUN_MANIFEST.json")
        removed = files[-1][0]
        (d / removed).unlink()
        mt = {f: (d / f).stat().st_mtime_ns for f, _b in files[:-1]}
        cmd = [sys.executable, "-m", "phase3.runner", "--out", str(d), "--datasets", ds, "--seeds", str(seed),
               "--protocols", proto, "--orderings", ordering, "--budgets", ",".join(b for _f, b in files),
               "--cache", cache, "--evidence", evidence] + (["--accept-v2-checkpoints"] if mode == "accept" else [])
        rc, log = _run(cmd + contract_args(contract), repo, contract=contract)
        runlog = json.loads((d / "RUN_LOG.json").read_text()) if (d / "RUN_LOG.json").exists() else []
        refused = "resume refused" in log or any("resume refused" in r.get("status", "") for r in runlog)
        untouched = all((d / f).stat().st_mtime_ns == m for f, m in mt.items())
        res[mode] = {"rc": rc, "refused": refused, "v2_files_untouched": untouched,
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
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("out")
    ap.add_argument("--cache", default="")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--resume-test", action="store_true")
    ap.add_argument("--contract", default="", help="explicit V3 contract for remote audit recompute/resume; preserves local smoke guards otherwise")
    a = ap.parse_args(argv)
    if a.contract:
        validate_contract(a.contract)
    run, out = Path(a.run).resolve(), Path(a.out).resolve()
    if out == run or run in out.parents or out in run.parents:
        raise SystemExit("OUT must be disjoint from the audited run directory (neither inside nor containing it)")
    out.mkdir(parents=True, exist_ok=True)
    rows, per_ds, temps, stops, manifest = inventory(run)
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
           "audit_execution": "REMOTE" if a.contract else "LOCAL_SMOKE",
           "audit_commit": os.environ.get("LEM2_COMMIT", ""),
           "audit_contract_sha256": _sha(Path(a.contract)) if a.contract else ""}
    if a.sample and a.cache:
        repo = Path(__file__).resolve().parents[1]
        pool = [r for r in rows if r.get("verdict") == "COMPATIBLE_V2"]
        sample = random.Random(a.seed).sample(pool, min(a.sample, len(pool)))
        ev = Counter(r["evidence_mode"] for r in sample).most_common(1)[0][0] if sample else "none"
        rep["recompute"] = recompute(run, out, a.cache, sample, repo, ev, contract=a.contract)
        if a.resume_test and sample:
            rep["resume"] = resume_test(run, out, a.cache, sample, repo, ev, contract=a.contract)
    ok = verdicts.get("UNREADABLE", 0) == 0 and verdicts.get("INCOMPATIBLE_PARAMS", 0) == 0
    if "recompute" in rep:
        ok = ok and rep["recompute"]["runner_failures"] == 0 \
            and rep["recompute"]["compare"].get("common", 0) == rep["recompute"]["sampled"] \
            and not rep["recompute"]["compare"].get("only_v2", 0) \
            and not rep["recompute"]["compare"].get("only_v3", 0) \
            and rep["recompute"]["field_differences"] == 0 \
            and not rep["recompute"]["mismatches"]
    if "resume" in rep:
        ok = ok and rep["resume"]["pass"]
    rep["status"] = "COMPATIBLE" if ok else "NOT_COMPATIBLE"
    (out / "CHECKPOINT_AUDIT.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: rep[k] for k in ("status", "checkpoint_files", "verdicts")}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
