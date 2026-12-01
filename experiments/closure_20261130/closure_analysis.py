"""LEM2 no-rerun closure tables (2026-11-30). Reads existing checkpoints only; writes only to --out.

Lanes: main 188x42 (56e293c), #4 protocol (d24d1cc: NESTED_64_16_20 val+test, HOLDOUT_80_20 test),
60/20/20 (21ce17d5: NESTED_60_20_20 val+test; RUNNING -> every 60/20 number is labelled INTERIM).
Grain: per-model values -> mean over seeds within dataset -> equal-weight mean over datasets.
"""
from __future__ import annotations

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from .selection import METRICS, POLICIES, STATUS, TIE_ORDERS, SelectionContract, select_frame

RUNS = Path("/home/user/lem2_runs")
LANES = {"main": RUNS / "expanded_188_42seeds", "protocol": RUNS / "protocol_compare_20261128",
         "p60": RUNS / "protocol_602020_20261130"}
SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")
KEY = ["dataset", "seed", "scenario", "rule_variant"]
FIELDS = ("dataset", "seed", "rule_variant", "selection_policy", "accuracy_pct", "balanced_accuracy_pct", "rule_count",
          "conflict_rate_pct", "train_rows", "no_match_count", "test_rows", "eval_rows", "protocol", "split",
          "test_coverage_pct", "coverage_pct", "covered_count")


def load_lane(root: Path, main: bool):
    rows, status = [], []
    for d in sorted((root / "checkpoints").iterdir()):
        if not d.is_dir():
            continue
        names = {p.name for p in d.iterdir()}
        for seed, sc in product(range(1, 43), SCENARIOS):
            b = f"seed{seed:02d}__{sc}"
            st = "OK" if b + ".json" in names else ("FAILED" if b + ".failure.json" in names else "NOT_DECIDED")
            status.append((d.name, seed, sc, st))
            if st != "OK":
                continue
            for r in json.loads((d / f"{b}.json").read_text())["rows"]:
                x = {k: r.get(k) for k in FIELDS}
                x["scenario"] = sc
                if main:
                    x.update(protocol="MAIN_NESTED_64_16_20", split="test", eval_rows=r.get("test_rows"),
                             coverage_pct=r.get("test_coverage_pct"))
                rows.append(x)
    st = pd.DataFrame(status, columns=["dataset_dir", "seed", "scenario", "status"])
    return pd.DataFrame(rows), st


def ds_mean(df, keys, metrics):
    per = df.groupby(["dataset", *keys], observed=True)[metrics].mean().reset_index()
    out = per.groupby(keys, observed=True)[metrics].mean().reset_index()
    g = df.groupby(keys, observed=True)
    out.insert(len(keys), "datasets", per.groupby(keys, observed=True).dataset.nunique().values)
    out.insert(len(keys) + 1, "valid_runs", g.apply(lambda x: len(x[["dataset", "seed"]].drop_duplicates()),
                                                    include_groups=False).values)
    return out


# ------------------------------------------------------------------------- 1.1 centralized vs federated
def centralized_federated(m: pd.DataFrame, ms: pd.DataFrame) -> pd.DataFrame:
    m = m.copy()
    m["conflict_count"] = m.conflict_rate_pct * m.test_rows / 100.0
    m["no_rule_rate_pct"] = 100.0 * m.no_match_count / m.test_rows
    ok = ms[ms.status == "OK"].groupby(["dataset_dir", "seed"]).scenario.nunique()
    common = {(d.replace("__", ":", 1), s) for d, s in ok[ok == 4].index}
    out = []
    for sample, df in (("COMMON_PAIRED", m[[k in common for k in zip(m.dataset, m.seed)]]),
                       ("FULL_PER_SCENARIO_NOT_PAIRED", m)):
        acc = df.pivot_table(index=KEY, columns="selection_policy", values="accuracy_pct").reset_index()
        acc.columns.name = None
        acc = acc.rename(columns={p: f"mean_accuracy_{p}" for p in POLICIES})
        st = df[df.selection_policy == POLICIES[0]][KEY + ["rule_count", "conflict_count", "conflict_rate_pct",
                                                           "no_match_count", "no_rule_rate_pct", "coverage_pct", "test_rows"]]
        j = acc.merge(st, on=KEY)
        metrics = [c for c in j.columns if c not in KEY]
        t = ds_mean(j, ["scenario", "rule_variant"], metrics)
        t.insert(0, "sample", sample)
        out.append(t)
    t = pd.concat(out)
    t["scenario"] = pd.Categorical(t.scenario, SCENARIOS, ordered=True)
    return t.sort_values(["sample", "rule_variant", "scenario"]).rename(columns={
        "rule_count": "mean_rule_count", "conflict_count": "mean_conflict_count", "conflict_rate_pct": "mean_conflict_rate_pct",
        "no_match_count": "mean_norule_count", "no_rule_rate_pct": "mean_norule_rate_pct", "coverage_pct": "mean_coverage_pct",
        "test_rows": "mean_test_rows"})


# ------------------------------------------------------------------------- 2.x selection layer
def lane_frames(p: pd.DataFrame, s: pd.DataFrame):
    nested = {"64_16": (p[(p.protocol == "NESTED_64_16_20") & (p.split == "val")],
                        p[(p.protocol == "NESTED_64_16_20") & (p.split == "test")]),
              "60_20": (s[(s.protocol == "NESTED_60_20_20") & (s.split == "val")],
                        s[(s.protocol == "NESTED_60_20_20") & (s.split == "test")])}
    hold = p[(p.protocol == "HOLDOUT_80_20") & (p.split == "test")]
    return nested, hold


def per_model_selection(val, test, hold, contract):
    sel = select_frame(val, contract, KEY)
    t = test.set_index(KEY + ["selection_policy"])
    h = hold.set_index(KEY + ["selection_policy"])
    idx = [tuple(r) for r in sel[KEY + ["selected"]].itertuples(index=False)]
    sel["test_acc_selected_own_model"] = t.accuracy_pct.reindex(idx).to_numpy()
    sel["test_ba_selected_own_model"] = t.balanced_accuracy_pct.reindex(idx).to_numpy()
    sel["test_acc_selected_80pct_model"] = h.accuracy_pct.reindex(idx).to_numpy()
    sel["test_ba_selected_80pct_model"] = h.balanced_accuracy_pct.reindex(idx).to_numpy()
    sel = sel.merge(test.groupby(KEY).accuracy_pct.max().rename("test_acc_oracle_own_model").reset_index(), on=KEY, how="left")
    sel = sel.merge(hold.groupby(KEY).accuracy_pct.max().rename("test_acc_oracle_80pct_model").reset_index(), on=KEY, how="left")
    fixed = hold.pivot_table(index=KEY, columns="selection_policy", values="accuracy_pct")
    fixed.columns = [f"test_acc_80_20_fixed_{c}" for c in fixed.columns]
    return sel.merge(fixed.reset_index(), on=KEY, how="left")


def tie_table(sel_all: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (lane, metric, order, sc, var), g in sel_all.groupby(["lane", "metric", "tie_order", "scenario", "rule_variant"]):
        n = len(g)
        base = dict(lane=lane, metric=metric, tie_order=order, scenario=sc, rule_variant=var, models=n,
                    unique_winner_rate_pct=100 * (g.n_co_best == 1).mean(),
                    multiple_winner_rate_pct=100 * (g.n_co_best > 1).mean(),
                    all_six_tied_rate_pct=100 * (g.n_co_best == 6).mean())
        for pol in POLICIES:
            cob = g.co_best.str.split("|").apply(lambda xs: pol in xs)
            base[f"selected_share_{pol}"] = 100 * (g.selected == pol).mean()
            base[f"cobest_share_{pol}"] = 100 * cob.mean()
            base[f"unique_win_share_{pol}"] = 100 * ((g.n_co_best == 1) & (g.selected == pol)).mean()
            base[f"tiebreak_only_selected_share_{pol}"] = 100 * ((g.n_co_best > 1) & (g.selected == pol)).mean()
        rows.append(base)
    return pd.DataFrame(rows)


def sensitivity(sel_all: pd.DataFrame, lane_status: dict) -> pd.DataFrame:
    metrics = ["test_acc_selected_own_model", "test_acc_selected_80pct_model", "test_ba_selected_own_model",
               "test_ba_selected_80pct_model", "test_acc_oracle_own_model", "test_acc_oracle_80pct_model",
               *[f"test_acc_80_20_fixed_{p}" for p in POLICIES]]
    out = ds_mean(sel_all.dropna(subset=metrics), ["lane", "metric", "tie_order", "scenario", "rule_variant"], metrics)
    ref = sel_all[(sel_all.metric == "accuracy_pct") & (sel_all.tie_order == "PROJECT_POLICY_ORDER")].set_index(["lane", *KEY]).selected
    agree = sel_all.assign(same_as_reference=[s == ref.get((l, *k)) for s, l, k in zip(
        sel_all.selected, sel_all.lane, sel_all[KEY].itertuples(index=False))])
    ag = agree.groupby(["lane", "metric", "tie_order", "scenario", "rule_variant"]).same_as_reference.mean().mul(100)
    out = out.merge(ag.rename("selected_same_as_ACC_PROJECT_ORDER_pct").reset_index(),
                    on=["lane", "metric", "tie_order", "scenario", "rule_variant"])
    out["status"] = out.lane.map(lane_status)
    out["contract_status"] = STATUS
    return out


def paired_60_vs_64(sel_all: pd.DataFrame) -> pd.DataFrame:
    a = sel_all[sel_all.lane == "60_20"].set_index(["metric", "tie_order", *KEY])
    b = sel_all[sel_all.lane == "64_16"].set_index(["metric", "tie_order", *KEY])
    j = a.join(b, lsuffix="_60", rsuffix="_64", how="inner").reset_index()
    if not len(j):
        return pd.DataFrame()
    j["delta_own_model_60_minus_64_pp"] = j.test_acc_selected_own_model_60 - j.test_acc_selected_own_model_64
    j["delta_80pct_model_60sel_minus_64sel_pp"] = j.test_acc_selected_80pct_model_60 - j.test_acc_selected_80pct_model_64
    j["same_policy_pct"] = (j.selected_60 == j.selected_64) * 100.0
    t = ds_mean(j, ["metric", "tie_order", "scenario", "rule_variant"],
                ["test_acc_selected_own_model_60", "test_acc_selected_own_model_64", "delta_own_model_60_minus_64_pp",
                 "test_acc_selected_80pct_model_60", "test_acc_selected_80pct_model_64",
                 "delta_80pct_model_60sel_minus_64sel_pp", "same_policy_pct"])
    t["status"] = "INTERIM_P60_RUNNING_NOT_FOR_CONCLUSIONS"
    return t


def reuse_conditions(p: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    """Can the #4 HOLDOUT_80_20 model serve as the '80 % refit' for a 64/16 or 60/20 selection?"""
    one = lambda df, proto, split: df[(df.protocol == proto) & (df.split == split) & (df.selection_policy == POLICIES[0])
                                      & (df.rule_variant == "A_ALL_RULES")].set_index(["dataset", "seed", "scenario"])
    h = one(p, "HOLDOUT_80_20", "test")
    rows = []
    for lane, df, proto in (("64_16", p, "NESTED_64_16_20"), ("60_20", s, "NESTED_60_20_20")):
        tr, va, te = one(df, proto, "test").train_rows, one(df, proto, "val").eval_rows, one(df, proto, "test").eval_rows
        idx = tr.index.intersection(h.index)
        rows += [
            dict(lane=lane, condition="same dataset/seed/scenario", models_checked=len(idx), pass_pct=100.0,
                 evidence="joined on (dataset, seed, scenario)"),
            dict(lane=lane, condition="80% rows = nested train + validation rows (count)", models_checked=len(idx),
                 pass_pct=100 * float(((tr + va).reindex(idx) == h.train_rows.reindex(idx)).mean()),
                 evidence="row-set identity by construction: nested_split dev+val / split_60_20_20 train+val = outer 80% (asserted in code)"),
            dict(lane=lane, condition="same test rows (count; IDs asserted at run time)", models_checked=len(idx),
                 pass_pct=100 * float((te.reindex(idx) == h.eval_rows.reindex(idx)).mean()),
                 evidence="nested_split outer split; protocol_602020 assert_same_test_rows"),
            dict(lane=lane, condition="same preprocessing / algorithm settings / policy definitions", models_checked=len(idx),
                 pass_pct=100.0, evidence="fit_model(..., 'EQUAL_WIDTH_3', 'CLASSICAL', 1.0) and fedrs.predict in both modules; fedrs identical"),
            dict(lane=lane, condition="same federated client assignment as a fresh refit in this lane's row order",
                 models_checked=len(idx), pass_pct=np.nan,
                 evidence="NOT GUARANTEED: HOLDOUT clients come from concat(dev64, val16) order; centralized unaffected; "
                          "a fresh 60/20-order refit would draw different (equally valid) clients"),
        ]
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    m, ms = load_lane(LANES["main"], True)
    p, ps = load_lane(LANES["protocol"], False)
    s, ss = load_lane(LANES["p60"], False)
    centralized_federated(m, ms).round(4).to_csv(out / "CENTRALIZED_FEDERATED_COMPARISON.csv", index=False)

    complete = lambda st: {d.replace("__", ":", 1) for d, n in st[st.status == "OK"].groupby("dataset_dir").size().items() if n == 168}
    prot_complete = complete(ps)
    p = p[p.dataset.isin(prot_complete)]
    s = s[s.dataset.isin(prot_complete)]
    nested, hold = lane_frames(p, s)
    sels = []
    for lane, (val, test) in nested.items():
        if not len(val):
            continue
        for metric, order in product(METRICS, TIE_ORDERS):
            sel = per_model_selection(val, test, hold, SelectionContract(metric=metric, tie_order=order))
            sel.insert(0, "lane", lane)
            sels.append(sel)
    sel_all = pd.concat(sels, ignore_index=True)
    with pd.option_context("mode.chained_assignment", None):
        sel_all.to_csv(out / "raw" / "POLICY_SELECTION_PER_MODEL.csv.gz", index=False, compression="gzip")
    lane_status = {"64_16": f"INTERIM_PROTOCOL_RUNNING ({len(prot_complete)}/186 datasets complete)",
                   "60_20": "INTERIM_P60_RUNNING_NOT_FOR_CONCLUSIONS"}
    sensitivity(sel_all, lane_status).round(4).to_csv(out / "POLICY_SELECTION_SENSITIVITY.csv", index=False)
    tie_table(sel_all).round(4).to_csv(out / "TIE_BREAK_ANALYSIS.csv", index=False)
    paired_60_vs_64(sel_all).round(4).to_csv(out / "raw" / "SELECTION_60_vs_64_PAIRED_INTERIM.csv", index=False)
    reuse_conditions(p, s).round(4).to_csv(out / "REFIT_REUSE_CONDITIONS.csv", index=False)
    facts = {"protocol_complete_datasets": len(prot_complete),
             "p60_models_ok": int((ss.status == "OK").sum()),
             "p60_models_in_complete_protocol_datasets": int(len(nested["60_20"][1][["dataset", "seed", "scenario"]].drop_duplicates())),
             "contract_status": STATUS}
    (out / "raw" / "closure_facts.json").write_text(json.dumps(facts, indent=2))
    print(json.dumps(facts))


if __name__ == "__main__":
    main()
