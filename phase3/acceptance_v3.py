"""Phase 3 V3 acceptance (inside the container, network none, after FETCH). Formal V3 compute needs its PASS record.

Steps (fail-closed; every step must pass):
  A  scheduler acceptance run, contract granularity, light_first order
  B  same tasks, budget-level jobs, shuffled order, 3 workers        -> execution-order invariance (A == B)
  C  stop after 3 jobs, then resume to completion                    -> job-level resume (A == C)
  K  external SIGKILL of a running job while an arm attempt is open   -> breaker exit 4, diagnosis ack, resume;
     the killed arm has attempt history [KILLED_UNATTRIBUTED, OK], finished arms of that budget are not recomputed,
     and the run equals A                                            -> SIGKILL recovery + arm-level resume (A == K)
  P  F3 == C1 and F4 == C1 exact parity on every acceptance model (digest and element-wise)
  I  F3 / F4 independence: no reuse record, own reduct computation on their own client data
  H  C1 / F2 at the frozen feature list == historical V1 values (shipped HISTORICAL_REFERENCE_PILOT.csv.gz)
  D  aggregate == row-level accuracy decomposition (step D)
  V  optional (--v2-run DIR): checkpoint compatibility audit of a V2 run (phase3.checkpoint_audit, sample + resume)
Fault-injection tests (stop rule normal == resume, memory guard, OOM breaker, timeout, operator stop) run before
this module as pytest (docker/phase3/remote_run_v3.sh acceptance).
usage: python -m phase3.acceptance_v3 --contract C --manifest ACCEPTANCE_MANIFEST.csv --cache /out/cache
       --out /out/acceptance_v3 [--v2-run DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from . import assemble, checkpoint_audit, compare_runs, compare_v2_v3
from .exec_config import EXECUTION_VERSION, param_hashes

REF = Path(__file__).resolve().parent / "data" / "HISTORICAL_REFERENCE_PILOT.csv.gz"
REPO = Path(__file__).resolve().parents[1]


def _sched(common, run, *extra, wait=True):
    cmd = [sys.executable, "-m", "phase3.scheduler", *common, "--run", str(run), *extra]
    if not wait:
        return subprocess.Popen(cmd, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    print(p.stdout[-2000:], p.stderr[-2000:], flush=True)
    return p.returncode


def _same(a, b, out_json):
    rc = compare_runs.main(str(a), str(b), str(out_json))
    counts, table, succ, mism = compare_v2_v3.compare(str(a), str(b))
    ok = rc == 0 and not succ and not mism and counts["only_v2"] == 0 and counts["only_v3"] == 0 and counts["common"]
    return 0 if ok else 1


def _open_attempt(run: Path):
    for p in run.glob("checkpoints/*/arms/*.attempts.json"):
        try:
            att = json.loads(p.read_text())
        except ValueError:
            continue
        if att and att[-1]["state"] == "STARTED":
            done = [q for q in p.parent.glob(p.name.rsplit("__", 1)[0] + "__*.json") if not q.name.endswith(".attempts.json")]
            if done:
                return p, att[-1]
    return None


def sigkill_step(common, run: Path, out: Path) -> dict:
    proc = _sched(common, run, "--order", "cost_desc", "--workers", "1", "--job-unit", "budget", wait=False)
    hit, deadline = None, time.time() + 3600
    while time.time() < deadline and proc.poll() is None:
        hit = _open_attempt(run)
        if hit:
            break
        time.sleep(0.005)
    if not hit:
        proc.kill()
        return {"status": "NO_OPEN_ARM_OBSERVED"}
    stem = hit[0].name.rsplit("__", 1)[0]
    done = {q.name: q.stat().st_mtime_ns for q in hit[0].parent.glob(stem + "__*.json") if not q.name.endswith(".attempts.json")}
    os.killpg(int(hit[1]["pid"]), signal.SIGKILL)
    proc.communicate(timeout=3600)
    rec = {"killed_attempt_file": hit[0].name, "first_exit": proc.returncode}
    br_path = run / "scheduler" / "CIRCUIT_BREAKER.json"
    if proc.returncode != 4 or not br_path.exists():
        return {**rec, "status": "BREAKER_NOT_OPENED"}
    br = json.loads(br_path.read_text())
    ack = out / "K_diagnosis_ack.json"
    ack.write_text(json.dumps({"breaker_id": br["breaker_id"], "diagnosis": "acceptance: injected external SIGKILL",
                               "action": "retry once"}))
    rec["resume_exit"] = _sched(common, run, "--diagnosis-ack", str(ack), "--job-unit", "budget")
    att = json.loads(hit[0].read_text())
    rec["killed_arm_attempts"] = [a.get("failure_class") for a in att]
    rec["finished_arms_untouched"] = all((hit[0].parent / n).stat().st_mtime_ns == m for n, m in done.items())
    rec["finished_arms_before_kill"] = len(done)
    rec["status"] = "OK" if (rec["resume_exit"] == 0 and rec["killed_arm_attempts"] == ["KILLED_UNATTRIBUTED", None]
                             and rec["finished_arms_untouched"]) else "FAILED"
    return rec


def independence(run: Path) -> int:
    bad = 0
    for p in run.glob("checkpoints/*/*.json"):
        rec = json.loads(p.read_text())
        for arm in ("F3", "F4"):
            e = rec.get("controls", {}).get(arm)
            if not e or e.get("status") != "OK":
                continue
            clients = [r.get("client") for r in (e.get("perf") or {}).get("reduct", [])]
            if e.get("reuse") or not clients or "central" in clients:
                bad += 1
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--contract", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--v2-run", default="")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    common = ["--contract", a.contract, "--stage", "acceptance", "--manifest", a.manifest, "--cache", a.cache]
    steps = {}
    steps["A_run"] = _sched(common, out / "runA")
    steps["B_run"] = _sched(common, out / "runB", "--order", "shuffled", "--shuffle-seed", "7", "--workers", "3",
                            "--job-unit", "budget")
    steps["C_partial"] = _sched(common, out / "runC", "--stop-after-jobs", "3")
    steps["C_resume"] = _sched(common, out / "runC")
    steps["A_vs_B_invariance"] = _same(out / "runA", out / "runB", out / "A_vs_B.json")
    steps["A_vs_C_resume"] = _same(out / "runA", out / "runC", out / "A_vs_C.json")
    k = sigkill_step(common, out / "runK", out)
    steps["K_sigkill"] = k
    steps["A_vs_K_sigkill_recovery"] = _same(out / "runA", out / "runK", out / "A_vs_K.json") if k["status"] == "OK" else 1
    assemble.main(str(out / "runA"), str(out / "assembled"), str(REF))
    par = pd.read_csv(out / "assembled" / "EXACT_PARITY_RESULTS.csv")
    hist = pd.read_csv(out / "assembled" / "HISTORICAL_PARITY.csv")
    steps["P_exact_parity_fail_count"] = int((par["pass"].astype(str) != "True").sum()) if "pass" in par else 1
    steps["P_rows"] = int(len(par))
    steps["I_f3_f4_independence_violations"] = independence(out / "runA")
    steps["H_historical_mismatch_count"] = int((hist["status"] != "EXACT_MATCH").sum()) if "status" in hist else 1
    steps["H_historical_rows"] = int(len(hist))
    dec = pd.read_csv(out / "assembled" / "CONFLICT_ACCURACY_DECOMPOSITION.csv")
    d = dec.get("row_level_max_abs_diff")
    steps["D_aggregate_vs_row_decomposition_mismatch"] = (int(d.isna().sum() + (d > 1e-9).sum()) if d is not None else 1)
    steps["D_rows_checked"] = int(len(dec))
    if a.v2_run:
        steps["V_checkpoint_audit"] = checkpoint_audit.main([a.v2_run, str(out / "v2_audit"), "--cache", a.cache,
                                                             "--sample", "16", "--resume-test", "--contract", a.contract])
    zero = ("A_run", "B_run", "C_resume", "A_vs_B_invariance", "A_vs_C_resume", "A_vs_K_sigkill_recovery",
            "P_exact_parity_fail_count", "I_f3_f4_independence_violations", "H_historical_mismatch_count",
            "D_aggregate_vs_row_decomposition_mismatch") + (("V_checkpoint_audit",) if a.v2_run else ())
    ok = all(steps[s] == 0 for s in zero) and steps["H_historical_rows"] > 0 and steps["D_rows_checked"] > 0 \
        and steps["P_rows"] > 0 and k["status"] == "OK"
    h = param_hashes()
    rec = {"status": "ACCEPTANCE_PASS" if ok else "ACCEPTANCE_FAIL", "steps": steps,
           "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest(),
           "params_sha256": h["params_sha256"], "scientific_params_sha256": h["scientific_params_sha256"],
           "execution_version": EXECUTION_VERSION, "commit": os.environ.get("LEM2_COMMIT", ""),
           "image": os.environ.get("LEM2_PHASE3_IMAGE", ""),
           "reference_sha256": hashlib.sha256(REF.read_bytes()).hexdigest()}
    (out / "ACCEPTANCE_RECORD.json").write_text(json.dumps(rec, indent=1, default=str))
    print(json.dumps(rec, indent=1, default=str))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
