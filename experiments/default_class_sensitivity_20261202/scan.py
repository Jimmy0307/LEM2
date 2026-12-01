"""Scan every eligible model (186 datasets x 42 seeds x 4 scenarios x 3 protocols) for default-class ties.

No induction: only split -> client assignment -> label counts (target column only, train rows only).
Output per model: top-tie size and the default class under V1 / V2a / V2b / V2, plus change flags.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from harness.components import DatasetRegistry, SplitManager, partition
from harness.contracts import DatasetHandle

from .defaults import VARIANTS, top_tie_size

PROTOCOL_LANES = {"64_16_20": "main 188x42 + #4 NESTED", "80_20": "#4 HOLDOUT", "60_20_20": "60/20/20"}
SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")


def slim(h: DatasetHandle) -> DatasetHandle:
    return DatasetHandle(h.dataset_id, h.frame[[h.target]].copy(), (), h.target, h.dynamic_types, (), (), {}, h.prepared_sha256)


def scan_dataset(h: DatasetHandle, seeds):
    rows, sm = [], SplitManager()
    for seed in seeds:
        for proto in PROTOCOL_LANES:
            train = sm.split(h, seed, proto).train
            for sc in SCENARIOS:
                clients = partition(train, h.target, seed, sc)
                d = {k: str(f(clients, h.target)) for k, f in VARIANTS.items()}
                rows.append({"dataset": h.dataset_id, "seed": seed, "protocol": proto, "scenario": sc,
                             "train_rows": len(train), "top_tie_size": top_tie_size(clients, h.target),
                             **{f"default_{k}": v for k, v in d.items()},
                             **{f"changed_{k}": d[k] != d["V1"] for k in d if k != "V1"}})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--datasets-file", default="/home/user/lem2_runs/protocol_compare_20261128/DATASETS.txt")
    ap.add_argument("--seeds", default=",".join(str(s) for s in range(1, 43)))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ids = Path(a.datasets_file).read_text().strip().split(",")
    seeds = [int(s) for s in a.seeds.split(",")]
    reg, rows = DatasetRegistry(), []
    for i, ds in enumerate(ids, 1):
        rows += scan_dataset(slim(reg.load(ds)), seeds)
        print(f"{i}/{len(ids)} {ds}", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(out / "DEFAULT_CLASS_TIE_SCAN.csv.gz", index=False, compression="gzip")
    summ = df.groupby(["protocol", "scenario"]).agg(
        models=("dataset", "size"), tie_models=("top_tie_size", lambda s: int((s > 1).sum())),
        changed_V2a=("changed_V2a_tiebreak_only", "sum"), changed_V2b=("changed_V2b_type_only", "sum"),
        changed_V2=("changed_V2_both", "sum")).reset_index()
    summ.to_csv(out / "DEFAULT_CLASS_TIE_SUMMARY.csv", index=False)
    aff = df[df.changed_V2_both | df.changed_V2a_tiebreak_only | df.changed_V2b_type_only]
    aff.to_csv(out / "DEFAULT_CLASS_AFFECTED_MODELS.csv", index=False)
    print(summ.to_string(index=False))
    print(json.dumps({"models": len(df), "affected_models": len(aff), "affected_datasets": int(aff.dataset.nunique())}))


if __name__ == "__main__":
    main()
