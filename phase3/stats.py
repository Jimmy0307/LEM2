"""Task 8 statistics. Unit of analysis = dataset; seeds are repeated measures averaged within a dataset first.

  historical  HISTORICAL_CENTRALIZED_IID_AUDIT.csv (+ Phase 2 DATASET_PROFILE.csv) -> ASSOCIATION_ANALYSIS.csv
  results     assembled Phase 3 CSVs -> DATASET_LEVEL_SUMMARY.csv, FEATURE_SCALING_DATASET_LEVEL.csv
All associations are descriptive (Spearman with dataset-bootstrap CI; multivariable OLS on rank-standardized
covariates with HC3 errors). They are NOT causal estimates.
usage: python -m phase3.stats historical AUDIT_CSV PROFILE_CSV OUT_DIR
       python -m phase3.stats results ASSEMBLED_DIR OUT_DIR
"""
from __future__ import annotations

import hashlib
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

COVARIATES = {          # Phase 2 profile column -> analysis name (train-row profiles, seeds 1-5)
    "original_feature_count": "feature_count_original",
    "mutual_information_best_norm": "relevance_best_mi",
    "mutual_information_mean_norm": "relevance_mean_mi",
    "class_separability_U": "class_separability_U",
    "global_pos": "global_positive_region",
    "singleton_object_share": "singleton_object_ratio",
    "class_imbalance_max_min": "imbalance_max_min",
    "sample_count": "sample_size",
    "class_count": "class_count",
    "reduct_size_central": "global_reduct_size",
    "local_reduct_size_mean_IID": "local_reduct_size_iid",
    "pooled_local_pos_IID": "pooled_local_pos_iid",
}
OUTCOMES = ("gap_accuracy_central_minus_iid", "gap_balanced_accuracy_central_minus_iid", "gap_coverage_central_minus_iid",
            "gap_conflict_central_minus_iid", "gap_rule_count_central_minus_iid")
B = 2000


def t_ci(x):
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 2:
        return (float(x.mean()) if n else float("nan")), float("nan"), float("nan")
    h = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / math.sqrt(n)
    return float(x.mean()), float(x.mean() - h), float(x.mean() + h)


def wtl(x, eps=1e-9):
    x = np.asarray(x, dtype=float)
    return int((x > eps).sum()), int((np.abs(x) <= eps).sum()), int((x < -eps).sum())


def spearman_boot(x, y, rng):
    if len(x) < 5 or np.unique(x).size < 2 or np.unique(y).size < 2:
        return float("nan"), float("nan"), float("nan")
    rho = stats.spearmanr(x, y).statistic
    n, boots = len(x), []
    for _ in range(B):
        i = rng.integers(0, n, n)
        r = stats.spearmanr(x[i], y[i]).statistic
        if not np.isnan(r):
            boots.append(r)
    if not boots:
        return float(rho), float("nan"), float("nan")
    return float(rho), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def ols_hc3(X, y):
    X = np.column_stack([np.ones(len(y)), X])
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    e = y - X @ beta
    h = np.einsum("ij,jk,ik->i", X, XtX_inv, X)
    if np.any(h > 1 - 1e-8):          # a point with leverage ~1: HC3 undefined -> report no SE rather than inf/garbage
        return beta[1:], np.full(len(beta) - 1, np.nan), 1 - (e @ e) / ((y - y.mean()) @ (y - y.mean()))
    meat = (X * (e / (1 - h))[:, None] ** 2).T @ X
    se = np.sqrt(np.diag(XtX_inv @ meat @ XtX_inv))
    return beta[1:], se[1:], 1 - (e @ e) / ((y - y.mean()) @ (y - y.mean()))


def historical(audit_csv, profile_csv, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    a = pd.read_csv(audit_csv)
    prof = pd.read_csv(profile_csv)
    prof = prof[prof.status == "ELIGIBLE_PROFILED"].copy()
    for c in COVARIATES:
        prof[c] = pd.to_numeric(prof[c], errors="coerce")
    prof = prof.rename(columns=COVARIATES)[["dataset", *COVARIATES.values()]]
    rows, mv = [], []
    rng = np.random.default_rng(20261203)
    specs = [("PROTOCOL_186", "HOLDOUT_80_20"), ("PROTOCOL_186", "NESTED_60_20_20"), ("ORIGINAL_180", "NESTED_64_16_20")]
    for scope, proto in specs:
        for pol in ("STANDARD_VOTING", "VALIDATION_SELECTED"):
            sub = a[(a.scope == scope) & (a.protocol == proto) & (a.rule_variant == "A_ALL_RULES") & (a.policy == pol)]
            d = sub.merge(prof, on="dataset", how="inner")
            for outc in OUTCOMES:
                for cov in COVARIATES.values():
                    ok = d[[cov, outc]].dropna()
                    rho, lo, hi = spearman_boot(ok[cov].to_numpy(), ok[outc].to_numpy(), rng)
                    rows.append({"scope": scope, "protocol": proto, "policy": pol, "outcome": outc, "covariate": cov,
                                 "n_datasets": len(ok), "spearman_rho": rho, "rho_boot95_lo": lo, "rho_boot95_hi": hi,
                                 "interpretation": "association only (not causal)"})
            covs = [c for c in COVARIATES.values() if c not in ("relevance_mean_mi", "pooled_local_pos_iid")]
            ok = d[["gap_accuracy_central_minus_iid", *covs]].dropna()
            covs = [c for c in covs if ok[c].nunique() > 1]          # a constant covariate cannot be standardised
            X = np.column_stack([stats.rankdata(ok[c]) for c in covs])
            X = (X - X.mean(0)) / X.std(0)
            beta, se, r2 = ols_hc3(X, ok["gap_accuracy_central_minus_iid"].to_numpy())
            for c, b_, s_ in zip(covs, beta, se):
                mv.append({"scope": scope, "protocol": proto, "policy": pol, "outcome": "gap_accuracy_central_minus_iid",
                           "covariate": c, "n_datasets": len(ok), "beta_pp_per_rank_sd": b_, "se_hc3": s_,
                           "ci95_lo": b_ - 1.96 * s_, "ci95_hi": b_ + 1.96 * s_, "model_r2": r2,
                           "interpretation": "partial association adjusted for the other listed covariates (not causal)"})
    pd.DataFrame(rows).to_csv(out / "ASSOCIATION_ANALYSIS.csv", index=False)
    pd.DataFrame(mv).to_csv(out / "ASSOCIATION_MULTIVARIABLE.csv", index=False)
    print(len(rows), "bivariate rows;", len(mv), "multivariable rows")


def results(assembled, out):
    """Dataset-level summaries of Phase 3 outputs (paired within dataset x seed x protocol x ordering x budget)."""
    assembled, out = Path(assembled), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dec = pd.read_csv(assembled / "CONFLICT_ACCURACY_DECOMPOSITION.csv")
    if "gap_pp" not in dec:
        pd.DataFrame([{"status": "NO_ROWS"}]).to_csv(out / "DATASET_LEVEL_SUMMARY.csv", index=False)
        return
    keys = ["protocol", "ordering", "budget", "arm_a", "arm_b", "rule_variant", "policy"]
    contrib = [c for c in dec.columns if c.startswith("contrib_")]
    per_ds = dec.groupby(keys + ["dataset"])[["gap_pp", *contrib]].mean().reset_index()
    rows = []
    for k, g in per_ds.groupby(keys):
        m, lo, hi = t_ci(g.gap_pp)
        w, t, l = wtl(g.gap_pp)
        rec = dict(zip(keys, k), n_datasets=len(g), mean_gap_pp=m, ci95_lo=lo, ci95_hi=hi, a_wins=w, ties=t, b_wins=l,
                   dataset_set_sha=hashlib.sha256("|".join(sorted(g.dataset)).encode()).hexdigest()[:16])
        rec.update({f"mean_{c}": float(g[c].mean()) for c in contrib})
        rows.append(rec)
    pd.DataFrame(rows).to_csv(out / "DATASET_LEVEL_SUMMARY.csv", index=False)
    fs = pd.read_csv(assembled / "FEATURE_SCALING_RESULTS.csv")
    fs = fs[(fs.status == "OK") & (fs.split == "test")]
    metrics = ["accuracy_pct", "balanced_accuracy_pct", "coverage_pct", "conflict_rate_pct", "rule_count"]
    lvl = fs.groupby(["protocol", "ordering", "budget", "control", "rule_variant", "selection_policy", "dataset"])[metrics].mean()
    lvl = lvl.groupby(level=[0, 1, 2, 3, 4, 5]).agg(["mean", "count"])
    lvl.columns = ["_".join(c) for c in lvl.columns]
    dsets = fs.groupby(["protocol", "ordering", "budget", "control", "rule_variant", "selection_policy"]).dataset.agg(
        lambda x: hashlib.sha256("|".join(sorted(set(x))).encode()).hexdigest()[:16]).rename("dataset_set_sha")
    lvl = lvl.join(dsets)    # rows with different dataset_set_sha are not directly comparable
    lvl.reset_index().to_csv(out / "FEATURE_SCALING_DATASET_LEVEL.csv", index=False)
    print(len(rows), "summary rows")


if __name__ == "__main__":
    if sys.argv[1] == "historical":
        historical(*sys.argv[2:5])
    else:
        results(*sys.argv[2:4])
