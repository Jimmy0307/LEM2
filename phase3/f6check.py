"""F6 vs Frozen Baseline check -> FEATURE_BUDGET_REGISTRY rows (one per dataset).

The frozen prepared frame is rebuilt by the FROZEN loader (experiments/full_scale_20261118/sources.py) and must
reproduce SOURCE.json prepared_sha256; locally the SHA-verified cached source (harness DatasetRegistry) may be used
instead (identical content by SHA). The full-feature fixed cohort is then compared row by row.
usage: python -m phase3.f6check OUT_CSV DATASET[,DATASET...] [--registry-cache]
"""
from __future__ import annotations

import csv
import hashlib
import sys

from .loader import compare_f6, frozen_meta, load_full
from .orderings import budgets_for


def frozen_frame(dataset, use_registry):
    meta = frozen_meta(dataset)
    if use_registry:
        from harness.components import DatasetRegistry
        h = DatasetRegistry().load(dataset)
        return h.frame, list(h.features), h.target, h.prepared_sha256
    from experiments.full_scale_20261118 import sources as fz
    cohort = dataset.split(":", 1)[0]
    if cohort == "PMLB":
        s = fz.load_pmlb(meta["loader_name"])
    elif cohort == "OML51":
        s = fz.load_openml(int(dataset.split("_")[-1]), "data_cache/phase3_frozen")
    else:
        s = fz.load_uci(meta["loader_name"])
    return s.frame, list(s.features), s.target, s.prepared_sha256


def registry_row(dataset, use_registry):
    meta = frozen_meta(dataset)
    row = {"dataset": dataset, "frozen_features": len(meta["features"]), "original_features_frozen_meta": meta["original_features"]}
    try:
        full = load_full(dataset)
    except Exception as exc:
        return {**row, "load_status": f"{type(exc).__name__}: {exc}"[:300]}
    fr, ff, ft, fsha = frozen_frame(dataset, use_registry)
    if fsha != meta["prepared_sha256"]:
        return {**row, "load_status": "FROZEN_REBUILD_SHA_MISMATCH"}
    cmp = compare_f6(full, fr, ff, ft)
    budgets = budgets_for(len(full.features))
    row.update(load_status="OK", raw_sha256=full.raw_sha256, full_prepared_sha256=full.full_prepared_sha256,
               full_features=len(full.features), full_continuous=len(full.continuous),
               full_categorical=len(full.categorical),
               frozen_meta_rows=meta["used_rows"], dropped_target_missing=full.dropped["target_missing_rows"],
               dropped_continuous_missing=full.dropped["continuous_missing_rows"],
               dropped_rare_classes=str(full.dropped["rare_classes"]), **{k: v for k, v in cmp.items() if k != "dataset"},
               v1_equivalence_claim_allowed=cmp["f6_status"] == "EQUIVALENT_SEQUENCE",
               feature_list_sha256=hashlib.sha256("\x1f".join(full.features).encode()).hexdigest())
    for label, k, status in budgets:
        row[f"budget_{label}"] = status
    return row


def main(out_csv, datasets, use_registry=False):
    rows = [registry_row(d, use_registry) for d in datasets.split(",")]
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r["dataset"], r.get("load_status"), r.get("f6_status"), r.get("full_features"), r.get("fixed_cohort_rows"), r.get("frozen_rows"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--registry-cache" in sys.argv)
