"""RIPPER native-default pilot (2026-11-30): shared-majority vs native RIPPER default.

Same rows, splits, clients, discretization and rules as the 72-case real pilot; only the
no-match fallback differs between the two RIPPER arms. LEM2 and PRISM run on the same pairs
for context. Ten fixed seeds (38-47), decided before any run; means only (seeds averaged
first per dataset), a fixed policy/variant for headline numbers, no test-based selection.
Not a benchmark: three small sklearn tables with the real pilot's feature budgets.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from sklearn.datasets import load_breast_cancer, load_iris, load_wine

from federated_decision_making.layer2 import FEATURE_MODES, SCENARIOS, digest, run_batch
# Run from the repository root with PYTHONPATH="$PWD" (run_batch imports experiments.*).

SEEDS = tuple(range(38, 48))
DATASETS = (("iris", load_iris, 4), ("wine_first6", load_wine, 6),
            ("breast_cancer_first6", load_breast_cancer, 6))
ARMS = (("lem2", "lem2", None), ("prism", "prism", None),
        ("ripper_shared_majority", "ripper_corrected", None),
        ("ripper_native_default", "ripper_corrected", "NATIVE_RIPPER_DEFAULT"))
HEADLINE = ("B2_TRUE_AS_FALLBACK", "STANDARD_VOTING")   # the real pilot's fixed reporting cell


def write_sources(out):
    source_dir = out / "datasets"
    source_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, loader, budget in DATASETS:
        bundle = loader()
        features = [f"f{i+1}" for i in range(budget)]
        df = pd.DataFrame(bundle.data[:, :budget], columns=features)
        df["target"] = [str(bundle.target_names[i]) for i in bundle.target]
        paths[name] = (source_dir / (name + ".csv"), features)
        df.to_csv(paths[name][0], index=False)
    return paths


def build_jobs(paths):
    jobs = []
    for name, (path, features) in paths.items():
        for seed in SEEDS:
            for _, algorithm, default in ARMS:
                for mode in FEATURE_MODES:
                    for scenario in SCENARIOS:
                        options = {"feature_mode": mode, "bins": 3, "continuous": features}
                        if default:
                            options["default_class"] = default
                        jobs.append(dict(dataset_id=name, csv=str(path), target="target",
                                         features=features, algorithm=algorithm, scenario=scenario,
                                         seed=seed, split="64_16_20", options=options))
    return jobs


def arm_of(rec):
    default = rec["case"]["options"].get("default_class")
    for arm, algorithm, d in ARMS:
        if algorithm == rec["algorithm"] and d == default:
            return arm
    raise ValueError("unknown arm")


def flatten(records):
    rows = []
    for rec in records:
        diag = rec["model_diagnostics"]
        clients = diag["local"]
        # pair_sha256 excludes algorithm/options/rules, so rule identity needs its own digest.
        rules_sha = digest([[r["conditions"], r["decision"]] for r in diag["rules"]])
        for m in rec["metrics"]:
            rows.append({"dataset": m["dataset"], "seed": m["seed"], "scenario": rec["case"]["scenario"],
                         "feature_mode": rec["feature_mode"], "arm": arm_of(rec),
                         "rule_variant": m["rule_variant"], "policy": m["selection_policy"],
                         "pair_sha256": rec["pair_sha256"], "rules_sha256": rules_sha, "rules": m["rule_count"],
                         "zero_rule_clients": sum(1 for c in clients.values() if c["rule_count"] == 0),
                         "default_class": diag["default_class"],
                         "default_source": diag["default_class_source"] if "default_class_source" in diag else "SHARED_POOLED_MAJORITY",
                         "no_match_pct": 100.0 * m["no_match_count"] / m["test_rows"],
                         "conflict_pct": m["conflict_rate_pct"], "accuracy_pct": m["accuracy_pct"],
                         "balanced_accuracy_pct": m["balanced_accuracy_pct"]})
    return pd.DataFrame(rows)


def check_pairing(df):
    """Shared vs native RIPPER: identical rules/coverage; accuracy moves only on no-match/ties."""
    key = ["dataset", "seed", "scenario", "feature_mode", "rule_variant", "policy"]
    s = df[df.arm == "ripper_shared_majority"].set_index(key)
    n = df[df.arm == "ripper_native_default"].set_index(key)
    assert len(s) == len(n) and not s.index.duplicated().any() and set(s.index) == set(n.index)
    n = n.loc[s.index]
    assert (s.pair_sha256 == n.pair_sha256).all() and (s.rules_sha256 == n.rules_sha256).all()
    assert (n.default_source == "NATIVE_RIPPER_DEFAULT").all() and (s.default_source == "SHARED_POOLED_MAJORITY").all()
    assert (s.no_match_pct == n.no_match_pct).all() and (s.conflict_pct == n.conflict_pct).all()
    bound = s.no_match_pct + s.conflict_pct + 1e-8
    assert ((n.accuracy_pct - s.accuracy_pct).abs() <= bound).all()
    pairs = df.groupby(["dataset", "seed", "scenario"]).pair_sha256.nunique()
    assert (pairs == 1).all(), "arms are not on identical rows/clients/preprocessing"
    return int(len(s))


def summarize(df):
    head = df[(df.rule_variant == HEADLINE[0]) & (df.policy == HEADLINE[1])]
    # Seeds and feature modes averaged within dataset first, then datasets averaged (means only).
    per_ds = head.groupby(["scenario", "arm", "dataset"], as_index=False)[
        ["accuracy_pct", "balanced_accuracy_pct", "no_match_pct", "conflict_pct", "rules", "zero_rule_clients"]].mean()
    overall = per_ds.groupby(["scenario", "arm"], as_index=False).mean(numeric_only=True)
    key = ["dataset", "seed", "scenario", "feature_mode"]
    native = head[head.arm == "ripper_native_default"].set_index(key).default_class.rename("native")
    shared = head[head.arm == "ripper_shared_majority"].set_index(key).default_class.rename("shared")
    both = pd.concat([native, shared], axis=1, join="inner")
    assert len(both) == len(native) == len(shared)
    return per_ds, overall, float(100 * (both.native != both.shared).mean())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs = build_jobs(write_sources(out))
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps({"api_version": "1.0", "jobs": jobs}, indent=2))
    batch = run_batch(manifest, out / "results", timeout=args.timeout)
    index = json.loads((Path(batch["exports"]) / "RUN_INDEX.json").read_text())
    records = [json.loads((out / "results" / (r["run_id"] + ".json")).read_text()) for r in index]
    df = flatten(records)
    df.to_csv(out / "ALL_ROWS.csv", index=False)
    paired = check_pairing(df)
    per_ds, overall, changed_pct = summarize(df)
    per_ds.round(3).to_csv(out / "MEANS_BY_DATASET.csv", index=False)
    overall.round(3).to_csv(out / "MEANS_OVERALL.csv", index=False)
    report = {"seeds": list(SEEDS), "expected_models": len(jobs), "success": len(records),
              "failed": batch["failed"], "failures": batch["failures"],
              "paired_ripper_rows_checked": paired, "headline_cell": list(HEADLINE),
              "fallback_class_differs_pct_of_ripper_models": round(changed_pct, 2),
              "overall": overall.round(3).to_dict(orient="records")}
    (out / "RIPPER_DEFAULT_REPORT.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in ("expected_models", "success", "failed", "paired_ripper_rows_checked",
                                             "fallback_class_differs_pct_of_ripper_models")}))
    print(overall.round(2).to_string(index=False))
    print(per_ds.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
