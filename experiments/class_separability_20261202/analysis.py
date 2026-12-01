"""Class Separability study, phase 2: historical result analysis (2026-12-02). Reads existing artifacts only.

Unit of cross-dataset inference = dataset. Dataset level: seed means within dataset, bootstrap over datasets.
Seed level: dataset x seed x scenario rows with dataset fixed effects (within-dataset demeaning) and a
dataset-clustered bootstrap. Fixed RNG 20261202, 2000 resamples. All outcomes are V1 Legacy Baseline.
Method-selection features are TRAIN-ONLY (profile); outcomes use test rows only as outcomes.
Feature measures are kept separate: original_feature_count (source), active_feature_count (used; <= 6 by the
main-run source contract), reduct_size_central / local_reduct_size_mean (train-only exact minimum reduct).
"""
from __future__ import annotations

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from harness.components import load_exclusions

SC = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")
S = {"CENTRALIZED": "CEN", "FED_IID": "IID", "FED_A05": "A05", "FED_A01": "A01"}
NA = "NOT_AVAILABLE"
RUNS = Path("/home/user/lem2_runs")
MAIN = RUNS / "expanded_188_42seeds" / "checkpoints"
PROT = RUNS / "protocol_compare_20261128" / "checkpoints"
POLICIES = ("FIRST_MATCH", "SIMPLE_VOTING", "STANDARD_VOTING", "GLOBAL_STRENGTH", "POPULATION_STANDARD", "POPULATION_GLOBAL")
ORDER = ("SIMPLE_VOTING", "GLOBAL_STRENGTH", "STANDARD_VOTING", "FIRST_MATCH", "POPULATION_STANDARD", "POPULATION_GLOBAL")
RNG = np.random.default_rng(20261202)
B = 2000
FEATURES3 = ("original_feature_count", "active_feature_count", "reduct_size_central")


def z(s):
    s = pd.to_numeric(s, errors="coerce")
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd > 0 else s * 0


def spearman_ci(x, y, groups=None):
    d = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    if len(d) < 8:
        return np.nan, np.nan, np.nan, len(d)
    r = d.x.rank().corr(d.y.rank())
    idx = RNG.integers(0, len(d), (B, len(d)))
    boots = [d.iloc[i].x.rank().corr(d.iloc[i].y.rank()) for i in idx]
    lo, hi = np.nanpercentile(boots, [2.5, 97.5])
    return r, lo, hi, len(d)


def ols_cluster(df, y, terms, cluster):
    """OLS with dataset-clustered bootstrap CIs. terms: list of (name, Series). Returns dict name -> (b, lo, hi)."""
    d = pd.concat([df[[y, cluster]].reset_index(drop=True)] + [t.reset_index(drop=True).rename(n) for n, t in terms], axis=1).dropna()
    names = [n for n, _ in terms]
    if len(d) < 20:
        return None
    X = np.column_stack([np.ones(len(d))] + [d[n].to_numpy(float) for n in names])
    yv = d[y].to_numpy(float)
    beta = np.linalg.lstsq(X, yv, rcond=None)[0]
    cl = d[cluster].to_numpy()
    uniq = np.unique(cl)
    pos = {c: np.flatnonzero(cl == c) for c in uniq}
    bs = []
    for _ in range(B):
        pick = RNG.choice(uniq, len(uniq))
        ii = np.concatenate([pos[c] for c in pick])
        bs.append(np.linalg.lstsq(X[ii], yv[ii], rcond=None)[0])
    lo, hi = np.percentile(np.array(bs), [2.5, 97.5], axis=0)
    return {"n_rows": int(len(d)), "n_clusters": int(len(uniq)),
            "coef": {n: [float(beta[i]), float(lo[i]), float(hi[i])] for i, n in enumerate(["intercept"] + names)}}


def build_profile(raw: Path, replay):
    prof = pd.read_csv(raw / "PROFILE_PER_SEED_TRAIN_ONLY.csv")
    outc = pd.read_csv(raw / "OUTCOMES_PER_SEED_V1_MAIN.csv.gz")
    cen = prof[prof.scenario == "CENTRALIZED"].groupby("dataset").mean(numeric_only=True)
    fed = prof[prof.scenario != "CENTRALIZED"].groupby(["dataset", "scenario"])[["global_pos", "pooled_local_pos", "local_reduct_size_mean"]].mean()
    out = pd.DataFrame(index=cen.index)
    for a, b in (("class_count", "class_count"), ("active_feature_count", "active_features"), ("reduct_size_central", "reduct_size"),
                 ("class_imbalance_max_min", "imbalance_ratio_max_min"), ("minority_class_share", "minority_share"),
                 ("mutual_information_best_norm", "mi_norm_best"), ("mutual_information_mean_norm", "mi_norm_mean"),
                 ("class_separability_U", "separability_U"), ("global_pos", "global_pos"),
                 ("singleton_class_share", "singleton_class_share"), ("singleton_object_share", "singleton_object_share")):
        out[a] = cen[b]
    for sc in SC[1:]:
        f = fed.xs(sc, level="scenario")
        out[f"pooled_local_pos_{S[sc]}"] = f.pooled_local_pos
        out[f"local_reduct_size_mean_{S[sc]}"] = f.local_reduct_size_mean
    o = outc.groupby(["dataset", "scenario"]).mean(numeric_only=True)
    for sc in SC:
        x = o.xs(sc, level="scenario")
        for c, name in (("rule_count", "rule_count"), ("coverage_pct", "coverage_pct"), ("conflict_rate_pct", "overall_conflict_pct"),
                        ("conditional_conflict_pct", "conditional_conflict_pct"), ("candidate_recall_pct", "candidate_recall_pct"),
                        ("accuracy_STV_pct", "final_accuracy_STV_pct"), ("accuracy_six_policy_mean_pct", "final_accuracy_six_mean_pct")):
            out[f"{name}_{S[sc]}"] = x[c]
        if replay is not None:
            r = replay[(replay.scenario == sc) & (replay.rule_variant == "A_ALL_RULES") & (replay.policy == "STANDARD_VOTING")]
            out[f"conflict_accuracy_STV_pct_{S[sc]}"] = r.groupby("dataset").conflict_only_accuracy_pct.mean()
    meta = {d: json.loads((MAIN / d.replace(":", "__", 1) / "SOURCE.json").read_text()) for d in out.index}
    out.insert(0, "sample_count", [meta[d]["used_rows"] for d in out.index])
    out.insert(1, "original_feature_count", [meta[d]["original_features"] for d in out.index])
    out.insert(0, "cohort", [meta[d]["cohort"] for d in out.index])
    out.insert(0, "status", "ELIGIBLE_PROFILED")
    out["rule_length"] = NA
    out["profile_seeds"] = "1-5 (train rows only)"
    out["outcome_seeds"] = "all OK seeds of 1-42 (V1 main run, test rows)"
    return out, outc


def protocol_policy_means():
    """Per (dataset, scenario, policy): mean 64/16/20 VALIDATION and TEST accuracy (variant A), seeds averaged."""
    rows = []
    for d in sorted(PROT.iterdir()):
        for f in d.glob("seed??__*.json"):
            if f.name.endswith(".failure.json"):
                continue
            sc = f.stem.split("__", 1)[1]
            for r in json.loads(f.read_text())["rows"]:
                if r["protocol"] == "NESTED_64_16_20" and r["rule_variant"] == "A_ALL_RULES":
                    rows.append((r["dataset"], int(f.stem[4:6]), sc, r["split"], r["selection_policy"], r["accuracy_pct"]))
    df = pd.DataFrame(rows, columns=["dataset", "seed", "scenario", "split", "policy", "acc"])
    return df.pivot_table(index=["dataset", "seed", "scenario", "policy"], columns="split", values="acc").reset_index()


def preselection_lodo(pm, prof):
    """Leave-one-dataset-out: train-only separability tercile -> policy with best mean VALIDATION accuracy among the
    other datasets of that tercile and scenario; evaluated on the held-out dataset's TEST accuracy (per model, then
    seeds averaged). Compared with fixed STANDARD_VOTING and per-model validation selection (accuracy, POLICY_ORDER)."""
    order = {p: i for i, p in enumerate(ORDER)}
    m = pm.copy()
    m["_o"] = m.policy.map(order)
    v = m.sort_values(["dataset", "seed", "scenario", "val", "_o"], ascending=[True, True, True, False, True])
    persel = v.groupby(["dataset", "seed", "scenario"]).head(1).groupby(["dataset", "scenario"]).test.mean().rename("per_model_val_selection")
    dsm = pm.groupby(["dataset", "scenario", "policy"])[["val", "test"]].mean().reset_index()
    U = prof.class_separability_U
    res = []
    for held in sorted(set(dsm.dataset) & set(U.dropna().index)):
        others = U.drop(held).dropna()
        cuts = np.quantile(others, [1 / 3, 2 / 3])
        terc = lambda u: int(np.searchsorted(cuts, u, side="right"))
        ot = others.map(terc)
        t_h = terc(U[held])
        peers = set(ot[ot == t_h].index)
        for sc in SC:
            pv = dsm[(dsm.dataset.isin(peers)) & (dsm.scenario == sc)].groupby("policy").val.mean()
            if pv.empty:
                continue
            best = max(ORDER, key=lambda p: (round(pv.get(p, -1), 9), -order[p]))
            h = dsm[(dsm.dataset == held) & (dsm.scenario == sc)].set_index("policy").test
            if h.empty:
                continue
            res.append({"dataset": held, "scenario": sc, "tercile": ["LOW", "MID", "HIGH"][t_h], "preselected_policy": best,
                        "test_preselected": h[best], "test_fixed_STV": h["STANDARD_VOTING"],
                        "test_per_model_val_selection": persel.get((held, sc), np.nan), "test_oracle_policy_mean": h.max()})
    return pd.DataFrame(res)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--replay", default="")
    a = ap.parse_args()
    out_dir, raw = Path(a.dir), Path(a.dir) / "raw"
    replay = pd.read_csv(a.replay) if a.replay else None
    prof, outc = build_profile(raw, replay)
    excl = pd.DataFrame(index=sorted(load_exclusions()))
    excl["status"] = "EXCLUDED_RESOURCE_LIMIT"
    pd.concat([prof, excl]).rename_axis("dataset").reset_index().to_csv(out_dir / "DATASET_PROFILE.csv", index=False, na_rep=NA)

    fr = pd.read_csv(raw / "FEATURE_MI_PER_SEED_TRAIN_ONLY.csv")
    g = fr.groupby(["dataset", "attribute"]).agg(mi_bits_mean=("mi_bits", "mean"), in_central_reduct_share=("in_central_reduct", "mean")).reset_index()
    g["mi_rank_within_dataset"] = g.groupby("dataset").mi_bits_mean.rank(ascending=False, method="min")
    g["mi_share_of_dataset_total"] = g.mi_bits_mean / g.groupby("dataset").mi_bits_mean.transform("sum").replace(0, np.nan)
    g.to_csv(out_dir / "FEATURE_RELEVANCE_ANALYSIS.csv", index=False)

    # --- dataset-level Spearman (three feature measures kept separate) ---
    pairs = []
    for sc in SC:
        s = S[sc]
        acc, con, cov = f"final_accuracy_six_mean_pct_{s}", f"overall_conflict_pct_{s}", f"coverage_pct_{s}"
        tests = [(fm, con) for fm in FEATURES3] + [(fm, acc) for fm in FEATURES3] + [(fm, cov) for fm in FEATURES3] + [
            ("class_separability_U", acc), ("class_separability_U", con), ("global_pos", acc), ("global_pos", con),
            ("mutual_information_best_norm", acc), (con, acc), (cov, acc), (f"candidate_recall_pct_{s}", acc)]
        for xv, yv in tests:
            r, lo, hi, n = spearman_ci(prof[xv], prof[yv])
            pairs.append({"table": "SPEARMAN_DATASET_LEVEL", "scenario": sc, "x": xv, "y": yv, "rho": r, "ci95_lo": lo, "ci95_hi": hi,
                          "n_datasets": n, "status": "PRELIMINARY_CORRELATIONAL"})
    terc = pd.qcut(prof.class_separability_U.rank(method="first"), 3, labels=["LOW", "MID", "HIGH"])
    prof["separability_tercile"] = terc
    trows = []
    for sc in SC:
        s = S[sc]
        for t, grp in prof.groupby("separability_tercile", observed=True):
            trows.append({"table": "TERCILE_MEANS", "scenario": sc, "separability_tercile": t, "n_datasets": len(grp),
                          "U_min": grp.class_separability_U.min(), "U_max": grp.class_separability_U.max(),
                          **{k: grp[f"{k}_{s}"].mean() for k in ("final_accuracy_six_mean_pct", "overall_conflict_pct", "coverage_pct",
                                                                  "candidate_recall_pct", "conditional_conflict_pct", "rule_count")},
                          "active_feature_count": grp.active_feature_count.mean(), "original_feature_count": grp.original_feature_count.mean(),
                          "reduct_size_central": grp.reduct_size_central.mean()})
    pd.concat([pd.DataFrame(pairs), pd.DataFrame(trows)], ignore_index=True).round(4).to_csv(out_dir / "CLASS_SEPARABILITY_ANALYSIS.csv", index=False)
    prof.reset_index().rename(columns={"index": "dataset"}).to_csv(raw / "PROFILE_WITH_TERCILE.csv", index=False)

    # --- moderation: dataset level, per scenario, with controls ---
    mod = {}
    for sc in SC:
        s = S[sc]
        d = prof.reset_index().rename(columns={"index": "dataset"})
        terms = [("conflict_z", z(d[f"overall_conflict_pct_{s}"])), ("U_z", z(d.class_separability_U)),
                 ("conflict_x_U", z(d[f"overall_conflict_pct_{s}"]) * z(d.class_separability_U)),
                 ("coverage_z", z(d[f"coverage_pct_{s}"])), ("log_imbalance_z", z(np.log(d.class_imbalance_max_min))),
                 ("log_n_z", z(np.log(d.sample_count))), ("log_classes_z", z(np.log(d.class_count)))]
        mod[f"dataset_level_{sc}"] = ols_cluster(d, f"final_accuracy_six_mean_pct_{s}", terms, "dataset")
    # pooled over scenarios (dataset x scenario rows) with scenario dummies, clustered by dataset
    long = []
    for sc in SC:
        s = S[sc]
        x = prof[[f"final_accuracy_six_mean_pct_{s}", f"overall_conflict_pct_{s}", f"coverage_pct_{s}", "class_separability_U",
                  "class_imbalance_max_min", "sample_count", "class_count"]].copy()
        x.columns = ["acc", "conflict", "coverage", "U", "imb", "n", "k"]
        x["scenario"] = sc
        long.append(x.reset_index().rename(columns={"index": "dataset"}))
    L = pd.concat(long, ignore_index=True)
    terms = [("conflict_z", z(L.conflict)), ("U_z", z(L.U)), ("conflict_x_U", z(L.conflict) * z(L.U)), ("coverage_z", z(L.coverage)),
             ("log_imbalance_z", z(np.log(L.imb))), ("log_n_z", z(np.log(L.n))), ("log_classes_z", z(np.log(L.k)))] + \
            [(f"is_{sc}", (L.scenario == sc).astype(float)) for sc in SC[1:]]
    mod["dataset_x_scenario_pooled"] = ols_cluster(L, "acc", terms, "dataset")
    # seed level with dataset fixed effects (within-dataset demeaning), clustered bootstrap by dataset
    sl = outc.merge(prof[["class_separability_U"]], left_on="dataset", right_index=True)
    sl = sl[sl.scenario.isin(SC)].copy()
    for c in ("accuracy_six_policy_mean_pct", "conflict_rate_pct", "coverage_pct"):
        sl[c + "_dm"] = sl[c] - sl.groupby("dataset")[c].transform("mean")
    terms = [("conflict_dm", sl.conflict_rate_pct_dm / 10), ("conflict_dm_x_U_z", sl.conflict_rate_pct_dm / 10 * z(sl.class_separability_U)),
             ("coverage_dm", sl.coverage_pct_dm / 10)] + [(f"is_{sc}", (sl.scenario == sc).astype(float)) for sc in SC[1:]]
    mod["seed_level_dataset_FE"] = ols_cluster(sl, "accuracy_six_policy_mean_pct_dm", terms, "dataset")
    (raw / "moderation.json").write_text(json.dumps(mod, indent=1))

    # --- conflict-accuracy decomposition (replay sample, exact counts) ---
    dec_rows = []
    if replay is not None:
        r = replay[(replay.rule_variant == "A_ALL_RULES") & (replay.policy == "STANDARD_VOTING")].copy()
        n = r.test_rows
        r["single_correct_share"] = r.single_candidate_rows * r.single_candidate_accuracy_pct.fillna(0) / n
        r["conflict_correct_share"] = r.conflict_rows * r.conflict_only_accuracy_pct.fillna(0) / n
        r["norule_correct_share"] = r.norule_rows * r.norule_default_accuracy_pct.fillna(0) / n
        assert (r.single_correct_share + r.conflict_correct_share + r.norule_correct_share - r.overall_accuracy_pct).abs().max() < 1e-6
        per = r.groupby(["dataset", "scenario"])[["overall_accuracy_pct", "single_correct_share", "conflict_correct_share",
                                                 "norule_correct_share", "default_prediction_share_pct", "conflict_only_accuracy_pct"]].mean()
        per = per.join(prof[["class_separability_U", "separability_tercile"]], on="dataset")
        for sc in SC:
            x = per.xs(sc, level="scenario")
            for t, grp in [("ALL", x)] + list(x.groupby("separability_tercile", observed=True)):
                dec_rows.append({"scenario": sc, "separability_tercile": t, "n_datasets": len(grp),
                                 **grp.drop(columns=["class_separability_U", "separability_tercile"]).mean().to_dict()})
            if sc != "CENTRALIZED":
                keep = ["overall_accuracy_pct", "single_correct_share", "conflict_correct_share", "norule_correct_share",
                        "default_prediction_share_pct"]   # conflict_only_accuracy is undefined when a model has no conflict rows
                dd = (x[keep] - per.xs("CENTRALIZED", level="scenario")[keep]).dropna()
                dec_rows.append({"scenario": f"{sc} minus CENTRALIZED", "separability_tercile": "ALL", "n_datasets": len(dd),
                                 **dd.mean().to_dict()})
        per.reset_index().to_csv(raw / "DECOMPOSITION_PER_DATASET.csv", index=False)
    dec = pd.DataFrame(dec_rows)
    dec.insert(0, "sample", "replay: 83 datasets used_rows<=1500, seeds 1-3, variant A, STANDARD_VOTING (V1); shares are % of test rows")
    dec.round(4).to_csv(out_dir / "CONFLICT_ACCURACY_DECOMPOSITION.csv", index=False)

    # --- does train-only separability help pre-select a conflict policy? ---
    pm = protocol_policy_means()
    lodo = preselection_lodo(pm, prof)
    lodo.to_csv(raw / "PRESELECTION_LODO_PER_DATASET.csv", index=False)
    summ = lodo.groupby("scenario")[["test_preselected", "test_fixed_STV", "test_per_model_val_selection", "test_oracle_policy_mean"]].mean()
    summ["n_datasets"] = lodo.groupby("scenario").size()
    summ["preselected_minus_fixed_STV_pp"] = summ.test_preselected - summ.test_fixed_STV
    summ["preselected_minus_val_selection_pp"] = summ.test_preselected - summ.test_per_model_val_selection
    summ.round(4).to_csv(raw / "PRESELECTION_LODO_SUMMARY.csv")
    print(json.dumps({"profiled": len(prof), "excluded": len(excl), "lodo_rows": len(lodo)}))
    print(summ.round(2).to_string())


if __name__ == "__main__":
    main()
