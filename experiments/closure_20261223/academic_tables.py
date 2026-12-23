"""Tables T35-T40 and figure 12 for the academic review. Input: the RAW_*.csv.gz files only. All post hoc.

  D=docs/research/closure_20261223; python -m experiments.closure_20261223.academic_tables --data $D/data --out $D/figures
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .analyze import paired, with_holm
from .config import TEST_SHARE

ROWS = ("conflict", "agree", "norule")


def gap_parts(audit: pd.DataFrame, models: pd.DataFrame) -> pd.DataFrame:
    """(Federated + majority) - (Centralized + majority), split by what the FEDERATED rules did on each test row."""
    m = models[models.model == "FEDERATED"][["dataset", "seed", "regime", "norule_pct", "conflict_pct"]]
    d = audit.merge(m, on=["dataset", "seed", "regime"], validate="one_to_one")
    share = {"conflict": d.conflict_pct, "norule": d.norule_pct, "agree": 100 - d.conflict_pct - d.norule_pct}
    acc = {"conflict": (d.conf_fed_acc, d.conf_cenmaj_acc), "agree": (d.agree_fed_acc, d.agree_cenmaj_acc),
           "norule": (d.norule_majority_acc, d.norule_cenmaj_acc)}
    out = d[["dataset", "seed", "regime"]].copy()
    for k in ROWS:
        out[k] = (share[k] / 100 * (acc[k][0] - acc[k][1])).fillna(0.0)          # NaN only when no such row exists
    out["total"] = d.fed_majority_pct - d.cen_majority_pct
    if np.abs(out[list(ROWS)].sum(axis=1) - out.total).max() > 1e-6:
        raise AssertionError("parts do not add up to the total gap")
    return out


def gap_tests(parts: pd.DataFrame) -> pd.DataFrame:
    out = []
    for reg, g in parts.groupby("regime", sort=False):
        rows = [{"regime": reg, "part": k, **paired(g.assign(v=g[k]), g.assign(v=0.0), "v", "FED+MAJ - CEN+MAJ")}
                for k in (*ROWS, "total")]
        out.append(with_holm(rows))
    return pd.concat(out)


def audit_tests(d: pd.DataFrame) -> pd.DataFrame:
    pairs = (("both_fed_acc", "both_cen_acc", "accuracy on rows BOTH models answer"),
             ("conf_fed_acc", "conf_cenmaj_acc", "accuracy on Federated conflict rows, vs Centralized+majority"),
             ("fed_pct", "majority_pct", "Federated vs always-majority classifier"),
             ("fed_majority_pct", "rf_pct", "Federated+majority vs random forest"))
    out = []
    for reg, g in d.groupby("regime", sort=False):
        rows = [{"regime": reg, **paired(g.assign(v=g[a]), g.assign(v=g[b]), "v", lab)} for a, b, lab in pairs]
        out.append(with_holm(rows))
    return pd.concat(out)


def equivalence_by_dataset(models: pd.DataFrame, margin: float = 2.0) -> pd.DataFrame:
    f = models[models.model == "FEDERATED"]
    rows = []
    for metric in ("norule_pct", "conflict_pct", "correct_pct"):
        p = f.pivot_table(index=["dataset", "seed"], columns="regime", values=metric)
        for ds, g in (p.RANDOM_PERM - p.STRATIFIED).groupby(level=0):
            half = stats.t.ppf(.95, len(g) - 1) * g.std() * np.sqrt(1 / len(g) + TEST_SHARE / (1 - TEST_SHARE))
            rows.append({"metric": metric, "dataset": ds, "random_perm": p.RANDOM_PERM[ds].mean(), "diff_pp": g.mean(),
                         "nb_ci90_low": g.mean() - half, "nb_ci90_high": g.mean() + half,
                         "inside_margin": bool(abs(g.mean()) + half < margin)})
    return pd.DataFrame(rows)


def default_class_comparison(pa: pd.DataFrame) -> pd.DataFrame:
    """Wozniak et al. (ICCS 2026) use a default class and balanced accuracy: same contrast, dataset as the unit."""
    x = pa[pa.arm == "A_PLUS_MAJORITY"]
    cen, rows = x[x.model == "CENTRAL"], []
    for reg in ("RANDOM_PERM", "DIRICHLET_0.5"):
        rows += [{"regime": reg, **paired(x[(x.model == "FEDERATED") & (x.regime == reg)], cen, k, "FED+MAJ - CEN+MAJ")}
                 for k in ("balanced_acc_pct", "macro_f1_pct", "correct_pct")]
    return pd.DataFrame(rows)


def filter_vs_combination(st: pd.DataFrame) -> pd.DataFrame:
    """How much of E1 comes from the global-confidence filter alone? Majority fallback on every arm (same footing)."""
    x, rows = st[st.model == "FEDERATED"], []
    arm = lambda reg, a: x[(x.regime == reg) & (x.arm == a)]
    for reg in ("RANDOM_PERM", "DIRICHLET_0.5"):
        rows += [{"regime": reg, **paired(arm(reg, a), arm(reg, b), "legacy_default_acc_pct", f"{a}+MAJ - {b}+MAJ")}
                 for a, b in (("D_GLOBAL_CONF", "A_BASELINE"), ("E1_MAX_CORRECT", "D_GLOBAL_CONF"))]
    return pd.DataFrame(rows)


def build(data: Path) -> dict:
    raw = lambda n: pd.read_csv(data / f"RAW_{n}.csv.gz")
    audit, models = raw("academic_audit"), raw("models")
    parts = gap_parts(audit, models)
    by = audit.drop(columns=["seed", "counts_match"]).groupby(["regime", "dataset"], sort=False).mean()
    mean = by.groupby(level=0, sort=False).mean().assign(dataset="MEAN OF 14").set_index("dataset", append=True)
    return {"T35_gap_by_row_type": gap_tests(parts),
            "T35b_gap_by_dataset": parts.drop(columns="seed").groupby(["regime", "dataset"], sort=False).mean().reset_index(),
            "T36_audit_means": pd.concat([by, mean]).reset_index(), "T37_audit_tests": audit_tests(audit),
            "T38_equivalence_by_dataset": equivalence_by_dataset(models),
            "T39_fed_vs_central_with_default_class": default_class_comparison(raw("partial_audit")),
            "T40_filter_vs_combination": filter_vs_combination(raw("strategies"))}


def figure(k, t: pd.DataFrame):
    from .figures import AQUA, BLUE, MUTED, ORANGE, REG, plt
    fig, ax = plt.subplots(figsize=(10, 4.6))
    regs = ["RANDOM_PERM", "DIRICHLET_0.5", "DIRICHLET_0.1"]
    lab = {"conflict": "Conflict 列", "agree": "Single / Consensus 列", "norule": "NoRule 列（兩邊都猜多數類別）"}
    x = t.set_index(["regime", "part"])
    for j, (part, color) in enumerate((("conflict", ORANGE), ("agree", BLUE), ("norule", AQUA))):
        r = x.loc[[(g, part) for g in regs]]
        pos = np.arange(3) + (j - 1) * .24
        ax.bar(pos, r.diff_pp, width=.2, color=color, label=lab[part])
        ax.vlines(pos, r.ci95_low, r.ci95_high, color=MUTED, lw=1.2)
        for a, v, lo, hi in zip(pos, r.diff_pp, r.ci95_low, r.ci95_high):
            ax.text(a, hi + .4 if v >= 0 else lo - .4, f"{v:+.1f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=9.5)
    ax.axhline(0, color=MUTED, lw=1)
    total = [x.loc[(g, "total"), "diff_pp"] for g in regs]
    ax.set_xticks(range(3), [f"{REG[g]}\n總差距 {v:+.1f}" for g, v in zip(regs, total)])
    ax.set_ylabel("對總差距的貢獻（百分點）")
    ax.set_ylim(-20.5, 8)
    ax.grid(axis="x", visible=False)
    ax.legend(loc="lower left", fontsize=9.5)
    fig.subplots_adjust(left=.08, right=.985, top=.9, bottom=.26)
    k.save(fig, "fig12_gap_by_row_type", "圖 12　Federated 與 Centralized 的差距發生在哪些列",
           "正值 = Federated 較好。NoRule 時兩邊都猜多數類別。14 個資料集平均；直線 = 資料集 bootstrap 95% CI。事後分析。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    t = build(Path(a.data))
    for name, df in t.items():
        df.to_csv(Path(a.data) / f"{name}.csv", index=False, float_format="%.6g", lineterminator="\n")
    from .figures import Kit
    figure(Kit(Path(a.data), Path(a.out), "academic_audit（基準模型重算，分數與正式執行一致）"), t["T35_gap_by_row_type"])


if __name__ == "__main__":
    main()
