"""Ship the historical V1 values needed for the remote historical-parity gate (no row data, metrics only).

usage: python -m phase3.build_hist_reference MANIFEST_CSV /home/user/lem2_runs SEEDS(e.g. 1-10)
Writes phase3/data/HISTORICAL_REFERENCE_PILOT.csv.gz: CENTRALIZED / FED_IID rows of #4 (HOLDOUT_80_20,
NESTED_64_16_20) and the 60/20/20 run (NESTED_60_20_20) for the DATASET50 manifest and the given seeds.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent / "data" / "HISTORICAL_REFERENCE_PILOT.csv.gz"
RUNS = {"protocol_compare_20261128": {"HOLDOUT_80_20": "80_20", "NESTED_64_16_20": "64_16_20"},
        "protocol_602020_20261130": {"NESTED_60_20_20": "60_20_20"}}
FIELDS = ("accuracy_pct", "balanced_accuracy_pct", "conflict_rate_pct", "candidate_coverage_pct", "no_match_count",
          "rule_count")


def main(manifest, root, seeds):
    lo, hi = (int(x) for x in seeds.split("-"))
    ds = [r["dataset"] for r in csv.DictReader(open(manifest, encoding="utf-8"))]
    rows = []
    for d in ds:
        for run, labels in RUNS.items():
            ddir = Path(root) / run / "checkpoints" / d.replace(":", "__", 1)
            for seed in range(lo, hi + 1):
                for scen, ctl in (("CENTRALIZED", "C1"), ("FED_IID", "F2")):
                    f = ddir / f"seed{seed:02d}__{scen}.json"
                    if not f.exists():
                        continue
                    for r in json.loads(f.read_text())["rows"]:
                        lab = r.get("protocol") or r.get("split_mode")
                        if lab not in labels:
                            continue
                        rows.append({"dataset": d, "seed": seed, "protocol": labels[lab], "control": ctl,
                                     "historical_run": run, "split": r.get("split", "test"), "rule_variant": r["rule_variant"],
                                     "selection_policy": r["selection_policy"], **{k: r[k] for k in FIELDS}})
    df = pd.DataFrame(rows)
    df.to_csv(OUT, index=False, compression={"method": "gzip", "mtime": 0}, float_format="%.17g")
    print(len(df), "rows ->", OUT)


if __name__ == "__main__":
    main(*sys.argv[1:4])
