"""Remote small acceptance (inside the container, network none, after FETCH). Formal compute needs its PASS record.

Steps (fail-closed; every step must pass):
  A  spark_driver acceptance run, one Spark partition per task, cost order
  B  same tasks, 2 partitions, shuffled order                          -> partition / order invariance (A == B)
  C  stop after 3 tasks, then resume to completion                      -> checkpoint resume (A == C)
  P  F3 == C1 and F4 == C1 exact parity on every acceptance model (runner gate)
  H  C1 / F2 at the frozen feature list == historical V1 values (shipped HISTORICAL_REFERENCE_PILOT.csv.gz)
Golden fixtures / Spark backend tests run before this module (docker/phase3/remote_run.sh acceptance).
usage: python -m phase3.acceptance --contract C --manifest ACCEPTANCE_MANIFEST.csv --cache /out/cache --out /out/acceptance
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import pandas as pd

from . import assemble, compare_runs, spark_driver
from .config import params_sha256

REF = Path(__file__).resolve().parent / "data" / "HISTORICAL_REFERENCE_PILOT.csv.gz"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--contract", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    common = ["--contract", a.contract, "--stage", "acceptance", "--manifest", a.manifest, "--cache", a.cache]
    steps = {}
    steps["A_run"] = spark_driver.main(common + ["--run", str(out / "runA")])
    steps["B_run"] = spark_driver.main(common + ["--run", str(out / "runB"), "--slices", "2", "--order", "shuffled",
                                                 "--shuffle-seed", "7"])
    steps["C_partial"] = spark_driver.main(common + ["--run", str(out / "runC"), "--stop-after", "3"])
    steps["C_resume"] = spark_driver.main(common + ["--run", str(out / "runC")])
    steps["A_vs_B_invariance"] = compare_runs.main(str(out / "runA"), str(out / "runB"), str(out / "A_vs_B.json"))
    steps["A_vs_C_resume"] = compare_runs.main(str(out / "runA"), str(out / "runC"), str(out / "A_vs_C.json"))
    assemble.main(str(out / "runA"), str(out / "assembled"), str(REF))
    par = pd.read_csv(out / "assembled" / "EXACT_PARITY_RESULTS.csv")
    hist = pd.read_csv(out / "assembled" / "HISTORICAL_PARITY.csv")
    steps["P_exact_parity_fail_count"] = int((par["pass"].astype(str) != "True").sum()) if "pass" in par else 1
    steps["H_historical_mismatch_count"] = int((hist["status"] != "EXACT_MATCH").sum()) if "status" in hist else 1
    steps["H_historical_rows"] = int(len(hist))
    dec = pd.read_csv(out / "assembled" / "CONFLICT_ACCURACY_DECOMPOSITION.csv")
    d = dec.get("row_level_max_abs_diff")
    steps["D_aggregate_vs_row_decomposition_mismatch"] = (int(d.isna().sum() + (d > 1e-9).sum()) if d is not None else 1)
    steps["D_rows_checked"] = int(len(dec))
    ok = (all(steps[k] == 0 for k in ("A_run", "B_run", "C_resume", "A_vs_B_invariance", "A_vs_C_resume",
                                       "P_exact_parity_fail_count", "H_historical_mismatch_count",
                                       "D_aggregate_vs_row_decomposition_mismatch"))
          and steps["H_historical_rows"] > 0 and steps["D_rows_checked"] > 0)
    rec = {"status": "ACCEPTANCE_PASS" if ok else "ACCEPTANCE_FAIL", "steps": steps,
           "contract_sha256": hashlib.sha256(Path(a.contract).read_bytes()).hexdigest(),
           "params_sha256": params_sha256(), "commit": os.environ.get("LEM2_COMMIT", ""),
           "image": os.environ.get("LEM2_PHASE3_IMAGE", ""),
           "reference_sha256": hashlib.sha256(REF.read_bytes()).hexdigest()}
    (out / "ACCEPTANCE_RECORD.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
