"""Checkpoints -> tidy CSV -> summary tables. The dataset is the statistical unit (n = 14).

  python -m experiments.closure_20261223.analyze --out docs/research/closure_20261223/data            (from RAW_*.csv.gz)
  python -m experiments.closure_20261223.analyze --out <dir> --runs <dir with *.json.gz>              (from checkpoints)
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from fedrs.stats import holm, rank_biserial

from . import config as C
from .data import GROUP_PANEL, MAIN_PANEL
from .diagnose import ORDER

BOOT, BOOT_SEED = 10000, 20261223
KEY = ["norule_pct", "conflict_pct", "effective_decision_coverage_pct", "correct_pct", "selective_acc_pct",
       "balanced_acc_pct", "macro_f1_pct", "legacy_default_acc_pct"]


def read(runs: Path, require_complete: bool = True) -> dict:
    tables: dict = defaultdict(list)
    meta = []
    for p in sorted(runs.glob("*.json.gz")):
        d = json.loads(gzip.decompress(p.read_bytes()))
        meta.append({k: d[k] for k in ("stage", "dataset", "seed", "seconds", "peak_rss_mb", "key")})
        for name, rows in d["result"].items():
            tables[name] += [{"dataset": d["dataset"], "seed": d["seed"], **r} for r in rows]
    m = pd.DataFrame(meta)
    if m["key"].nunique() != 1:
        raise RuntimeError("checkpoints come from different code versions")
    expected = len(C.SEEDS) * (2 * len(MAIN_PANEL) + len(GROUP_PANEL))
    if require_complete and len(m) != expected:
        raise RuntimeError(f"{len(m)} of {expected} cells present; refusing to summarise a partial run")
    return {**{k: pd.DataFrame(v) for k, v in tables.items()}, "cells": m}


def load_raw(folder: Path) -> dict:
    return {p.name[4:-7]: pd.read_csv(p) for p in sorted(folder.glob("RAW_*.csv.gz"))}


def boot_ci(d: np.ndarray, level: float = 0.95):
    rng = np.random.default_rng(BOOT_SEED)
    m = d[rng.integers(0, len(d), (BOOT, len(d)))].mean(axis=1)
    a = (1 - level) / 2
    return float(np.quantile(m, a)), float(np.quantile(m, 1 - a))


def paired(a: pd.DataFrame, b: pd.DataFrame, metric: str, label: str) -> dict:
    """a - b on identical (dataset, seed) cells; seeds are averaged inside a dataset before any test."""
    j = a.set_index(["dataset", "seed"])[metric].to_frame("a").join(b.set_index(["dataset", "seed"])[metric].rename("b"))
    j = j.dropna()
    d = (j["a"] - j["b"]).groupby(level=0).mean().round(8).to_numpy()        # drop float residue: ties stay ties
    p = float(stats.wilcoxon(d).pvalue) if np.any(np.abs(d) > 1e-12) else 1.0
    lo, hi = boot_ci(d)
    lo90, hi90 = boot_ci(d, 0.90)
    return {"comparison": label, "metric": metric, "n_datasets": len(d), "mean_a": j["a"].groupby(level=0).mean().mean(),
            "mean_b": j["b"].groupby(level=0).mean().mean(), "diff_pp": d.mean(), "median_diff_pp": float(np.median(d)),
            "sd_diff_pp": d.std(ddof=1), "ci95_low": lo, "ci95_high": hi, "ci90_low": lo90, "ci90_high": hi90,
            "wins": int((d > 1e-9).sum()), "losses": int((d < -1e-9).sum()), "cohen_dz": d.mean() / d.std(ddof=1)
            if d.std(ddof=1) > 0 else 0.0, "rank_biserial": rank_biserial(d), "wilcoxon_p": p}


def with_holm(rows: list) -> pd.DataFrame:
    t = pd.DataFrame(rows)
    t["holm_p"] = np.nan
    for _, idx in t.groupby("metric").groups.items():         # one family per metric inside a table
        t.loc[idx, "holm_p"] = holm(t.loc[idx, "wilcoxon_p"].tolist())
    return t


def per_dataset(a: pd.DataFrame, b: pd.DataFrame, metric: str, label: str) -> pd.DataFrame:
    """Nadeau-Bengio corrected resampled t interval for each dataset (test/train = 0.25)."""
    j = a.set_index(["dataset", "seed"])[metric].to_frame("a").join(b.set_index(["dataset", "seed"])[metric].rename("b"))
    rows = []
    for ds, g in j.dropna().groupby(level=0):
        d = (g["a"] - g["b"]).to_numpy()
        n, r = len(d), C.TEST_SHARE / (1 - C.TEST_SHARE)
        half = float(stats.t.ppf(0.975, n - 1)) * d.std(ddof=1) * math.sqrt(1 / n + r)
        rows.append({"comparison": label, "metric": metric, "dataset": ds, "n_seeds": n, "mean_a": g["a"].mean(),
                     "mean_b": g["b"].mean(), "diff_pp": d.mean(), "sd_diff_pp": d.std(ddof=1), "median_diff_pp":
                     float(np.median(d)), "nb_ci95_low": d.mean() - half, "nb_ci95_high": d.mean() + half,
                     "seeds_positive": int((d > 1e-9).sum()), "seeds_negative": int((d < -1e-9).sum())})
    return pd.DataFrame(rows)


def describe(df: pd.DataFrame, by: list, cols: list) -> pd.DataFrame:
    """Mean, SD over seeds and median, per group."""
    g = df.groupby(by, sort=False)[cols]
    out = pd.concat({"mean": g.mean(), "sd": g.std(), "median": g.median()}, axis=1)
    out.columns = [f"{c}_{s}" for s, c in out.columns]
    return out.reset_index()


def macro(df: pd.DataFrame, by: list, cols: list) -> pd.DataFrame:
    """Every dataset counts once."""
    return df.groupby(["dataset", *by], sort=False)[cols].mean().groupby(level=by, sort=False).mean().reset_index()


def shapley(sub: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (ds, seed, reg), g in sub.groupby(["dataset", "seed", "regime"]):
        for metric, empty in (("match_coverage_pct", 0.0), ("correct_pct", 0.0), ("conflict_pct", 0.0)):
            v = {"": empty, **{k: x for k, x in zip(g["subset"], g[metric])}}
            f = lambda s: v["+".join(sorted(s))]
            for c in "123":
                o = [x for x in "123" if x != c]
                phi = (f([c]) - f([])) / 3 + (f([c, o[0]]) - f([o[0]]) + f([c, o[1]]) - f([o[1]])) / 6 + \
                      (f([c, *o]) - f(o)) / 3
                rows.append({"dataset": ds, "seed": seed, "regime": reg, "client": c, "metric": metric, "shapley": phi,
                             "leave_one_out": f([c, *o]) - f(o)})
    return pd.DataFrame(rows)


def summarise(t: dict) -> dict:
    m = t["models"]
    fed = {r: m[(m.model == "FEDERATED") & (m.regime == r)] for r in C.REGIMES}
    cen = m[m.model == "CENTRAL"]
    local = m[m.model.str.startswith("LOCAL")].groupby(["dataset", "seed", "regime"])[
        [*KEY, "rules", "rule_bytes"]].mean().reset_index()
    best_local = m[m.model.str.startswith("LOCAL")].groupby(["dataset", "seed", "regime"])["correct_pct"].max().reset_index()
    out = {}
    cols = [*KEY, "single_pct", "consensus_pct", "tie_pct", "match_coverage_pct", "conflict_acc_pct", "rules", "rule_len",
            "rule_support", "rule_conf_global", "rules_conf_lt1_pct"]
    out["T01_partition_by_dataset"] = describe(pd.concat(fed.values()), ["regime", "dataset"], cols)
    out["T02_partition_overall"] = macro(pd.concat(fed.values()), ["regime"], cols)
    part = t["partition"]
    err = part["error"].notna() if "error" in part else pd.Series(False, index=part.index)
    ok = part[~err]
    out["T03_ownership_audit"] = ok.groupby("regime", sort=False).agg(
        cells=("seed", "size"), all_disjoint=("disjoint", "all"), all_complete=("union_complete", "all"),
        size_sum_ok=("size_sum_ok", "all"), shared_rows_mean=("rows_shared_by_clients", "mean"),
        never_assigned_mean=("rows_never_assigned", "mean"), label_skew_tv=("label_skew_tv", "mean"),
        single_class_clients=("single_class_clients", "mean"),
        profile_in_2plus_clients_pct=("rows_with_profile_in_2plus_clients_pct", "mean")).reset_index()
    out["T03b_infeasible_partitions"] = part[err][["dataset", "seed", "regime", "error"]] if err.any() else \
        pd.DataFrame(columns=["dataset", "seed", "regime", "error"])
    out["T04_profile_overlap_by_dataset"] = ok[ok.regime.isin(["RANDOM_PERM", "OVERLAP_BOOT"])].groupby(
        ["dataset", "regime"])["rows_with_profile_in_2plus_clients_pct"].mean().unstack().reset_index()
    rows = [paired(fed["RANDOM_PERM"], fed[r], k, f"RANDOM_PERM - {r}") for r in C.REGIMES[1:]
            for k in ("norule_pct", "conflict_pct", "effective_decision_coverage_pct", "correct_pct", "balanced_acc_pct")]
    out["T05_partition_tests"] = with_holm(rows)

    c = t["causes"]
    full = pd.MultiIndex.from_product([MAIN_PANEL, C.SEEDS, C.REGIMES, ORDER], names=["dataset", "seed", "regime", "cause"])
    flags = ["unseen_value", "profile_in_train", "central_rule_matches", "best_missed_rule_correct", "best_support_eq1"]
    cc = c.set_index(["dataset", "seed", "regime", "cause"])[["rows", *flags]].reindex(full, fill_value=0).reset_index()
    cc = cc.merge(m[m.model == "FEDERATED"][["dataset", "seed", "regime", "n_test"]], on=["dataset", "seed", "regime"])
    cc["pct_of_test"] = 100 * cc["rows"] / cc["n_test"]
    s = cc.groupby(["regime", "dataset", "cause"], sort=False)[["rows", *flags, "n_test"]].sum().reset_index()
    s["pct_of_test"] = 100 * s["rows"] / s["n_test"]
    s["pct_of_norule"] = 100 * s["rows"] / s.groupby(["regime", "dataset"])["rows"].transform("sum")
    out["T06_norule_causes_by_dataset"] = s
    o = s.groupby(["regime", "cause"], sort=False)[["rows", *flags]].sum().reset_index()
    o["pct_of_norule_pooled"] = 100 * o["rows"] / o.groupby("regime")["rows"].transform("sum")
    mac = s.groupby(["regime", "cause"], sort=False)["pct_of_test"].mean().reset_index(name="pct_of_test_macro")
    out["T07_norule_causes_overall"] = o.merge(mac, on=["regime", "cause"])
    out["T08_funnel"] = macro(t["funnel"], ["regime"], [x for x in t["funnel"].columns if x not in
                                                          ("dataset", "seed", "regime")])
    out["T08b_funnel_by_dataset"] = describe(t["funnel"], ["regime", "dataset"], [
        "oracle_certain_pct", "raw_pct", "local_union_pct", "union_pct", "unambiguous_pct", "correct_pct"])

    a = t["ablation"]
    acol = ["norule_pct", "conflict_pct", "correct_pct", "rules", "n_features", *(f"cause_{x}_pct" for x in ORDER)]
    out["T09_ablation_by_dataset"] = describe(a, ["ablation", "dataset"], acol)
    base = a[a.ablation == "BASE"]
    rows = []
    for lab in ("FIRST6_FEATURES", "FIRST6_REDUCT", "LOCAL_REDUCT", "BINS_2", "BINS_5"):
        x = a[a.ablation == lab]
        b = base[base.dataset.isin(x.dataset.unique())]
        rows += [paired(x, b, k, f"{lab} - BASE") for k in ("norule_pct", "conflict_pct", "correct_pct")]
    f6 = a[a.ablation == "FIRST6_FEATURES"]
    rows += [paired(a[a.ablation == "FIRST6_REDUCT"], f6, k, "FIRST6_REDUCT - FIRST6_FEATURES")
             for k in ("norule_pct", "conflict_pct", "correct_pct")]
    full_, third = a[a.ablation == "CENTRAL_FRAC_1.00"], a[a.ablation == "CENTRAL_FRAC_0.33"]
    rows += [paired(full_, third, k, "CENTRAL 100% - CENTRAL 33% of training rows")
             for k in ("norule_pct", "conflict_pct", "correct_pct")]
    out["T10_ablation_tests"] = with_holm(rows)

    st = t["strategies"]
    st["model_regime"] = np.where(st.model == "CENTRAL", "CENTRAL", st.regime)
    scol = [*KEY, "answered_pct", "match_coverage_pct", "rescued_pct", "rescued_acc_pct", "rules", "rule_len", "rule_bytes",
            "induction_s"]
    out["T11_strategies_overall"] = macro(st, ["model_regime", "arm"], scol)
    out["T12_strategies_by_dataset"] = describe(st, ["model_regime", "arm", "dataset"], scol)
    rows = []
    for reg in (*C.STRATEGY_REGIMES, "CENTRAL"):
        x = st[st.model_regime == reg]
        for arm in [v for v in x.arm.unique() if v != "A_BASELINE"]:
            rows += [{"regime": reg, **paired(x[x.arm == arm], x[x.arm == "A_BASELINE"], k, f"{arm} - A_BASELINE")}
                     for k in ("answered_pct", "norule_pct", "conflict_pct", "correct_pct", "selective_acc_pct",
                               "balanced_acc_pct", "macro_f1_pct", "rules", "legacy_default_acc_pct")]
    tst = pd.concat([with_holm([r for r in rows if r["regime"] == reg]) for reg in (*C.STRATEGY_REGIMES, "CENTRAL")])
    out["T13_strategy_tests"] = tst
    x = st[st.model_regime == "RANDOM_PERM"]
    out["T14_strategy_by_dataset_ci"] = pd.concat([per_dataset(x[x.arm == arm], x[x.arm == "A_BASELINE"], "correct_pct",
        f"{arm} - A_BASELINE") for arm in x.arm.unique() if arm != "A_BASELINE"])
    cf = st.assign(setting=st.variant + "|c=" + st.conf_global.astype(str) + "|p=" + st.partial.astype(str))
    out["T15_chosen_settings"] = cf[cf.arm.str.startswith(("B2", "C", "D", "E"))].groupby(
        ["model_regime", "arm", "setting"]).size().reset_index(name="times_chosen")
    g = t["grid"].assign(conf_global=lambda d: d.conf_global.fillna(0), partial=lambda d: d.partial.fillna(-1))
    g["model_regime"] = np.where(g.model == "CENTRAL", "CENTRAL", g.regime)
    pg = macro(g, ["model_regime", "variant", "conf_global", "partial"],
               ["correct_pct", "answered_pct", "match_coverage_pct", "conflict_pct", "selective_acc_pct", "rules"])
    pg["pareto"] = False
    for reg, q in pg.groupby("model_regime"):                 # maximise answered & selective accuracy, minimise conflict
        z = np.column_stack([q["answered_pct"], q["selective_acc_pct"], -q["conflict_pct"]]).round(9)
        dom = [bool(((z >= r).all(axis=1) & (z > r).any(axis=1)).any()) for r in z]
        pg.loc[q.index, "pareto"] = ~np.array(dom)
    out["T16_grid_pareto"] = pg

    rows, det = [], []
    for reg in C.REGIMES[:-1]:
        lo, f = local[local.regime == reg], fed[reg]
        for k in ("norule_pct", "conflict_pct", "correct_pct", "balanced_acc_pct", "selective_acc_pct", "macro_f1_pct",
                  "legacy_default_acc_pct"):
            rows += [{"regime": reg, **paired(f, lo, k, "FEDERATED - LOCAL_MEAN")},
                     {"regime": reg, **paired(f, cen, k, "FEDERATED - CENTRAL")}]
        rows.append({"regime": reg, **paired(f, best_local[best_local.regime == reg], "correct_pct",
                                             "FEDERATED - BEST_LOCAL (chosen on test, optimistic for local)")})
        if reg == "RANDOM_PERM":
            det += [per_dataset(f, lo, k, "FEDERATED - LOCAL_MEAN") for k in ("norule_pct", "correct_pct")]
            det += [per_dataset(f, cen, k, "FEDERATED - CENTRAL") for k in ("norule_pct", "conflict_pct", "correct_pct")]
    out["T17_model_tests"] = pd.concat([with_holm([r for r in rows if r["regime"] == reg]) for reg in C.REGIMES[:-1]])
    out["T18_model_by_dataset_ci"] = pd.concat(det)
    e = st[st.arm == "E1_MAX_CORRECT"]
    ce = e[e.model_regime == "CENTRAL"]
    out["T19_optimised_fed_vs_central"] = pd.concat([with_holm([
        {"regime": reg, **paired(e[e.model_regime == reg], ce, k, "FED E1 - CENTRAL E1")}
        for k in ("norule_pct", "conflict_pct", "correct_pct", "balanced_acc_pct", "rules")]) for reg in C.STRATEGY_REGIMES])
    allm = pd.concat([cen.assign(kind="CENTRAL", regime="NONE"), *[f.assign(kind="FEDERATED") for f in fed.values()],
                      local.assign(kind="LOCAL_MEAN")])
    out["T20_models_overall"] = macro(allm, ["kind", "regime"], [*KEY, "rules"])
    out["T21_models_by_dataset"] = describe(allm, ["kind", "regime", "dataset"], [*KEY, "rules"])
    out["T22_policies"] = macro(t["policies"], ["regime", "policy"], ["correct_pct"])
    out["T23_provenance"] = macro(t["provenance"], ["regime"], [x for x in t["provenance"].columns if x not in
                                                                  ("dataset", "seed", "regime")])
    sh = shapley(t["subsets"])
    out["T24_client_contribution"] = macro(sh, ["regime", "metric"], ["shapley", "leave_one_out"])
    out["T24b_subset_size"] = macro(t["subsets"], ["regime", "k"], ["match_coverage_pct", "norule_pct", "conflict_pct",
                                                                    "correct_pct", "balanced_acc_pct", "rules"])
    q = t["stability"]
    q = q.assign(ws=q.stability * q.n_rules, wc=q.conf_global * q.n_rules).groupby(["dataset", "support_bin"])[
        ["n_rules", "ws", "wc"]].sum().reset_index()
    q = q.assign(stability=q.ws / q.n_rules, conf_global=q.wc / q.n_rules)
    out["T25_rule_stability"] = q.groupby("support_bin").agg(datasets=("dataset", "size"), n_rules=("n_rules", "sum"),
        stability=("stability", "mean"), conf_global=("conf_global", "mean")).reindex(["1-1", "2-4", "5-9", "10+"]).reset_index()
    gcol = ["subjects_train_and_test", "subjects_in_2plus_clients", *KEY, "rules"]
    out["T26_group_aware"] = describe(t["group"], ["dataset", "protocol"], gcol)
    rows = []
    for ds, x in t["group"].groupby("dataset"):
        P = {k: v for k, v in x.groupby("protocol")}
        r0, r1, r2 = (P[k] for k in ("ROW_SPLIT+ROW_CLIENTS", "SUBJECT_SPLIT+ROW_CLIENTS", "SUBJECT_SPLIT+SUBJECT_CLIENTS"))
        rows += [per_dataset(r0, r1, k, "row split - subject split") for k in ("correct_pct", "balanced_acc_pct", "norule_pct")]
        rows += [per_dataset(r1, r2, k, "row clients - subject clients") for k in ("correct_pct", "conflict_pct", "norule_pct")]
    out["T27_group_tests"] = pd.concat(rows)
    out["T28_communication"] = macro(m[m.model == "FEDERATED"], ["regime"], ["rules", "upload_bytes", "count_round_bytes",
                                                                            "seconds"])
    out["T29_cell_cost"] = t["cells"].groupby(["stage", "dataset"])[["seconds", "peak_rss_mb"]].agg(["mean", "max"]).pipe(
        lambda d: d.set_axis([f"{a}_{b}" for a, b in d.columns], axis=1)).reset_index()
    out.update(post_hoc(t, out, fed["RANDOM_PERM"], cen, local[local.regime == "RANDOM_PERM"], st))
    return out


def post_hoc(t: dict, o: dict, fed, cen, local, st) -> dict:
    """Checks added AFTER seeing the results (01_RESEARCH_DESIGN.md section 9): robustness of the headline numbers."""
    out = {}
    rp = st[st.model_regime == "RANDOM_PERM"]
    base, c2 = rp[rp.arm == "A_BASELINE"], rp[rp.arm == "C2_PARTIAL_MATCH"]
    pairs = [("FEDERATED - CENTRAL", fed, cen, "norule_pct"), ("FEDERATED - CENTRAL", fed, cen, "correct_pct"),
             ("FEDERATED - CENTRAL", fed, cen, "legacy_default_acc_pct"), ("FEDERATED - LOCAL_MEAN", fed, local, "correct_pct"),
             ("FEDERATED - LOCAL_MEAN", fed, local, "legacy_default_acc_pct"), ("C2 - A", c2, base, "correct_pct"),
             ("C2 - (A + majority default)", c2, base.assign(correct_pct=base.legacy_default_acc_pct), "correct_pct")]
    rows = []
    for lab, a, b, k in pairs:
        for drop in ("none", *MAIN_PANEL):
            x = paired(a[a.dataset != drop], b[b.dataset != drop], k, lab)
            rows.append({"dropped_dataset": drop, **{c: x[c] for c in ("comparison", "metric", "n_datasets", "diff_pp",
                         "median_diff_pp", "ci95_low", "ci95_high", "wins", "losses", "wilcoxon_p")}})
    out["T30_leave_one_dataset_out"] = pd.DataFrame(rows)
    c = o["T06_norule_causes_by_dataset"]
    rows = []
    for reg, g in c.groupby("regime", sort=False):
        w = g.pivot(index="dataset", columns="cause", values="rows")
        for lab, x in (("all", w), ("without yeast", w.drop(index="yeast"))):
            x = x[x.sum(axis=1) > 0]
            share = x.div(x.sum(axis=1), axis=0)
            rows.append({"regime": reg, "datasets": lab, "n_with_norule": len(x), "norule_rows": int(x.to_numpy().sum()),
                         "certainty_pct_pooled": 100 * x["CERTAINTY_LIMIT"].sum() / x.to_numpy().sum(),
                         "certainty_pct_mean_of_datasets": 100 * share["CERTAINTY_LIMIT"].mean(),
                         "datasets_certainty_majority": int((share["CERTAINTY_LIMIT"] > .5).sum()),
                         "datasets_selection_majority": int((share["SELECTION_LOSS"] > .5).sum())})
    out["T31_cause_sensitivity"] = pd.DataFrame(rows)
    q = t["models"][t["models"].model.isin(["FEDERATED", "CENTRAL"])]
    e = q.assign(err_total=100 - q.correct_pct, err_norule=q.norule_pct,
                 err_conflict=q.conflict_pct * (1 - q.conflict_acc_pct.fillna(0) / 100))
    e["err_single_consensus"] = e.err_total - e.err_norule - e.err_conflict
    cols = ["err_total", "err_norule", "err_conflict", "err_single_consensus"]
    by = e.groupby(["model", "regime", "dataset"], sort=False)[cols].mean().reset_index()
    allm = by.groupby(["model", "regime"], sort=False)[cols].mean().reset_index().assign(dataset="MEAN OF 14")
    out["T32_error_sources"] = pd.concat([by, allm])
    if "partial_audit" in t:                                  # written by partial_audit.py
        u = t["partial_audit"]
        u = u.assign(model_regime=np.where(u.model == "CENTRAL", "CENTRAL", u.regime))
        cols = ["correct_pct", "balanced_acc_pct", "macro_f1_pct", "conflict_pct", "rescued_pct", "partial_conflict_pct",
                "conflict_incl_partial_pct"]
        out["T33_partial_audit"] = macro(u, ["model_regime", "arm"], cols)
        rows = []
        for reg, x in u.groupby("model_regime", sort=False):
            arm = {k: v for k, v in x.groupby("arm")}
            for a_, b_ in (("C2_PARTIAL_MATCH", "A_BASELINE"), ("E1_MAX_CORRECT", "A_BASELINE"), ("E2_LOW_CONFLICT", "A_BASELINE"),
                           ("C2_PARTIAL_MATCH", "A_PLUS_MAJORITY"), ("E1_MAX_CORRECT", "A_PLUS_MAJORITY"),
                           ("E2_LOW_CONFLICT", "A_PLUS_MAJORITY")):
                rows += [{"regime": reg, **paired(arm[a_], arm[b_], k, f"{a_} - {b_}")} for k in
                         ("correct_pct", "balanced_acc_pct", "macro_f1_pct", "conflict_incl_partial_pct")]
        out["T34_partial_audit_tests"] = pd.concat([with_holm([q for q in rows if q["regime"] == reg])
                                                    for reg in u.model_regime.unique()])
    return out


def hypotheses(o: dict) -> pd.DataFrame:
    """Decision rules copied from 01_RESEARCH_DESIGN.md section 7."""
    p = o["T05_partition_tests"].set_index(["comparison", "metric"])
    rows = []
    for h, r in (("H1a", "STRATIFIED"), ("H1b", "OVERLAP_BOOT")):
        x = p.loc[(f"RANDOM_PERM - {r}", "norule_pct")]
        rows.append((h, bool(x.ci90_low > -2 and x.ci90_high < 2),
                     f"NoRule diff {x.diff_pp:+.2f} pp, 90% CI [{x.ci90_low:.2f}, {x.ci90_high:.2f}]"))
    for k in ("norule_pct", "conflict_pct"):
        x = p.loc[("RANDOM_PERM - DIRICHLET_0.1", k)]
        rows.append((f"H1c {k}", bool(x.holm_p < .05), f"diff {x.diff_pp:+.2f} pp, Holm p {x.holm_p:.4f}"))
    c = o["T07_norule_causes_overall"].query("regime == 'RANDOM_PERM'").set_index("cause")
    rows.append(("H2", bool(c.pct_of_norule_pooled["CERTAINTY_LIMIT"] > 50 and c.rows["AGGREGATION_LOSS"] == 0),
                 "; ".join(f"{k} {v:.1f}%" for k, v in c.pct_of_norule_pooled.items())))
    s = o["T13_strategy_tests"].query("regime == 'RANDOM_PERM'").set_index(["comparison", "metric"])
    for comp in s.index.get_level_values(0).unique():
        a, b = s.loc[(comp, "correct_pct")], s.loc[(comp, "conflict_pct")]
        rows.append((f"H3 {comp.split(' ')[0]}", bool(a.diff_pp > 0 and a.holm_p < .05 and b.ci95_high <= 2),
                     f"correct {a.diff_pp:+.2f} pp (Holm p {a.holm_p:.4f}); conflict {b.diff_pp:+.2f} pp, "
                     f"95% CI high {b.ci95_high:.2f}"))
    if "T34_partial_audit_tests" in o:
        z = o["T34_partial_audit_tests"].query("regime == 'RANDOM_PERM'").set_index(["comparison", "metric"])
        b = z.loc[("C2_PARTIAL_MATCH - A_BASELINE", "conflict_incl_partial_pct")]
        rows.append(("H3 C2 (post hoc: conflict incl. partial matches)", bool(b.ci95_high <= 2),
                     f"conflict incl. partial {b.diff_pp:+.2f} pp, 95% CI high {b.ci95_high:.2f}"))
    q = o["T17_model_tests"].query("regime == 'RANDOM_PERM'").set_index(["comparison", "metric"])
    x = q.loc[("FEDERATED - LOCAL_MEAN", "correct_pct")]
    rows.append(("H4a", bool(x.diff_pp > 0 and x.holm_p < .05), f"correct {x.diff_pp:+.2f} pp, Holm p {x.holm_p:.4f}"))
    a, b = q.loc[("FEDERATED - CENTRAL", "norule_pct")], q.loc[("FEDERATED - CENTRAL", "conflict_pct")]
    rows.append(("H4b", bool(a.diff_pp < 0 and b.diff_pp > 0 and max(a.holm_p, b.holm_p) < .05),
                 f"NoRule {a.diff_pp:+.2f} pp (p {a.holm_p:.4f}); Conflict {b.diff_pp:+.2f} pp (p {b.holm_p:.4f})"))
    return pd.DataFrame(rows, columns=["hypothesis", "supported", "evidence"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", help="checkpoint folder; omit to rebuild from the RAW_*.csv.gz already in --out")
    ap.add_argument("--out", required=True)
    ap.add_argument("--partial", action="store_true", help="debug only: allow an incomplete run")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.runs:                                                # tidy per-seed data, enough to rebuild every table
        for name, df in read(Path(a.runs), not a.partial).items():
            df.to_csv(out / f"RAW_{name}.csv.gz", index=False, float_format="%.12g", lineterminator="\n",
                      compression={"method": "gzip", "mtime": 0})
    t = load_raw(out)
    o = summarise(t)
    o["T00_hypotheses"] = hypotheses(o)
    for name, df in sorted(o.items()):
        df.to_csv(out / f"{name}.csv", index=False, float_format="%.6g", lineterminator="\n")
    with pd.ExcelWriter(out / "ALL_TABLES.xlsx") as w:
        for name, df in sorted(o.items()):
            df.to_excel(w, sheet_name=name[:31], index=False)
    print(o["T00_hypotheses"].to_string(max_colwidth=200))


if __name__ == "__main__":
    main()
