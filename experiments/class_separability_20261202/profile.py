"""Class Separability study, phase 1: dataset profiling (2026-12-02). Independent module; frozen core unchanged.

Characteristics are computed on TRAINING ROWS ONLY (the 64 % development split of fedrs.experiment.nested_split,
i.e. exactly the rows the main 188x42 LEM2 models were trained on), with the same client assignment, feature
typing and EQUAL_WIDTH_3 discretisation (cuts fitted on the training clients). Test labels are never read here.
Seeds 1-5 are pre-declared for these characteristics (stable dataset properties; cost bounded).
Outcome variables (accuracy, coverage, conflict, ...) are read from the frozen V1 main-run checkpoints (42 seeds).
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from fedrs import discretize as dz
from fedrs.experiment import nested_split
from fedrs.induce import beta_positive_mask
from harness.components import DatasetRegistry, feature_types, load_exclusions, partition
from roughset.reduct import select_minimum_reduct

SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")
SHORT = {"CENTRALIZED": "CEN", "FED_IID": "IID", "FED_A05": "A05", "FED_A01": "A01"}
MAIN = Path("/home/user/lem2_runs/expanded_188_42seeds/checkpoints")
NA = "NOT_AVAILABLE"


def entropy(counts) -> float:
    c = np.asarray([v for v in counts if v > 0], dtype=float)
    p = c / c.sum()
    return float(-(p * np.log2(p)).sum())


def cond_entropy(df: pd.DataFrame, cols, target) -> float:
    """H(Y | X_cols) in bits on the training rows."""
    if not cols:
        return entropy(df[target].value_counts().values)
    n = len(df)
    h = 0.0
    for _, g in df.groupby(list(cols), observed=True, sort=False)[target]:
        h += len(g) / n * entropy(g.value_counts().values)
    return h


def train_characteristics(train: pd.DataFrame, cond, target) -> dict:
    counts = train[target].astype(str).value_counts()
    hy = entropy(counts.values)
    mi = {c: hy - cond_entropy(train, [c], target) for c in cond}
    sizes = train.groupby(list(cond), observed=True, sort=False).size() if cond else pd.Series([len(train)])
    red = select_minimum_reduct(train, list(cond), target) if cond else None
    return {
        "class_count": int(len(counts)), "imbalance_ratio_max_min": float(counts.max() / counts.min()),
        "minority_share": float(counts.min() / counts.sum()),
        "class_entropy_norm": float(hy / math.log2(len(counts))) if len(counts) > 1 else 0.0,
        "mi_bits": mi, "mi_norm_best": float(max(mi.values()) / hy) if hy > 0 and mi else 0.0,
        "mi_norm_mean": float(np.mean(list(mi.values())) / hy) if hy > 0 and mi else 0.0,
        # class separability (train-only): uncertainty coefficient U(Y|X) = 1 - H(Y|X)/H(Y) on all active attributes
        "separability_U": float(1 - cond_entropy(train, list(cond), target) / hy) if hy > 0 else 1.0,
        "global_pos": float(beta_positive_mask(train, list(cond), target, 1.0).mean()) if cond else NA,
        "singleton_class_share": float((sizes == 1).mean()), "singleton_object_share": float((sizes == 1).sum() / len(train)),
        "equivalence_classes": int(len(sizes)),
        "reduct_size": int(red.minimum_reduct_size) if red else 0,
        "reduct": list(red.selected_reduct) if red else [],
    }


def profile_dataset(h, seeds):
    rows, frel = [], []
    for seed in seeds:
        dev, _, _ = nested_split(h.frame, h.target, seed)
        cont, cat = feature_types(h, dev)
        cond = dz.condition_columns(h.features, cont)
        for sc in SCENARIOS:
            raw = partition(dev, h.target, seed, sc)
            cuts = dz.fit_method("EQUAL_WIDTH_3", raw, cont, h.target, cat)
            clients = {k: dz.apply_cuts(v, cuts, h.target, cat) for k, v in raw.items()}
            pooled = pd.concat(list(clients.values()), ignore_index=True)
            r = {"dataset": h.dataset_id, "seed": seed, "scenario": sc, "train_rows": len(pooled),
                 "active_features": len(cond)}
            if sc == "CENTRALIZED":
                ch = train_characteristics(pooled, cond, h.target)
                for c, v in ch.pop("mi_bits").items():
                    frel.append({"dataset": h.dataset_id, "seed": seed, "attribute": c, "mi_bits": v,
                                 "in_central_reduct": c in ch["reduct"]})
                ch.pop("reduct")
                r.update(ch)
            else:
                r["global_pos"] = float(beta_positive_mask(pooled, list(cond), h.target, 1.0).mean()) if cond else NA
                local = [beta_positive_mask(df, list(cond), h.target, 1.0).sum() for df in clients.values()] if cond else []
                r["pooled_local_pos"] = float(sum(local) / len(pooled)) if cond else NA
                r["local_reduct_size_mean"] = float(np.mean([select_minimum_reduct(df, list(cond), h.target).minimum_reduct_size
                                                             for df in clients.values()])) if cond else 0.0
                r["client_class_count_mean"] = float(np.mean([df[h.target].nunique() for df in clients.values()]))
            rows.append(r)
    return rows, frel


def outcomes_from_checkpoints(dataset: str) -> pd.DataFrame:
    """V1 main-run test outcomes, variant A; all OK seeds. Returns one row per (seed, scenario)."""
    d = MAIN / dataset.replace(":", "__", 1)
    out = []
    for f in d.glob("seed??__*.json"):
        if f.name.endswith(".failure.json"):
            continue
        sc = f.stem.split("__", 1)[1]
        rows = [r for r in json.loads(f.read_text())["rows"] if r["rule_variant"] == "A_ALL_RULES"]
        stv = next(r for r in rows if r["selection_policy"] == "STANDARD_VOTING")
        cov = stv["covered_count"]
        out.append({"seed": int(f.stem[4:6]), "scenario": sc, "rule_count": stv["rule_count"],
                    "coverage_pct": stv["test_coverage_pct"], "conflict_rate_pct": stv["conflict_rate_pct"],
                    "conditional_conflict_pct": 100 * stv["conflict_rate_pct"] / stv["test_coverage_pct"] if cov else np.nan,
                    "candidate_recall_pct": 100 * stv["true_in_candidate_count"] / cov if cov else np.nan,
                    "accuracy_STV_pct": stv["accuracy_pct"],
                    "accuracy_six_policy_mean_pct": float(np.mean([r["accuracy_pct"] for r in rows]))})
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", default="1,2,3,4,5")
    ap.add_argument("--datasets-file", default="/home/user/lem2_runs/protocol_compare_20261128/DATASETS.txt")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    seeds = [int(s) for s in a.seeds.split(",")]
    ids = Path(a.datasets_file).read_text().strip().split(",")
    reg, rows, frel, outc = DatasetRegistry(), [], [], []
    for i, ds in enumerate(ids, 1):
        h = reg.load(ds)
        r, f = profile_dataset(h, seeds)
        rows += r
        frel += f
        o = outcomes_from_checkpoints(ds)
        o.insert(0, "dataset", ds)
        outc.append(o)
        print(f"{i}/{len(ids)} {ds}", flush=True)
    pd.DataFrame(rows).to_csv(out / "PROFILE_PER_SEED_TRAIN_ONLY.csv", index=False)
    pd.DataFrame(frel).to_csv(out / "FEATURE_MI_PER_SEED_TRAIN_ONLY.csv", index=False)
    pd.concat(outc).to_csv(out / "OUTCOMES_PER_SEED_V1_MAIN.csv.gz", index=False, compression="gzip")
    (out / "PROFILE_RUN.json").write_text(json.dumps({"seeds": seeds, "datasets": len(ids),
                                                     "excluded": sorted(load_exclusions())}, indent=1))
    print("DONE")


if __name__ == "__main__":
    main()
