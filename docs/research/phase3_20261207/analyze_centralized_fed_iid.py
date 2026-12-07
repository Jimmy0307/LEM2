#!/usr/bin/env python3
"""Rebuild the descriptive Centralized vs Fed IID review from archived CSVs.

This script reads prior outputs only. It does not fit models or launch runs.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


SCENARIOS = ["CENTRALIZED", "FED_IID"]
FEATURES = [
    ("sklearn_wine_first6", 6, "Wine"),
    ("sklearn_wine", 13, "Wine"),
    ("sklearn_breast_cancer_first6", 6, "Breast cancer"),
    ("sklearn_breast_cancer_first12", 12, "Breast cancer"),
    ("sklearn_breast_cancer_all30", 30, "Breast cancer"),
]
COLORS = {"CENTRALIZED": "#315A7D", "FED_IID": "#D46A4C"}
LABELS = {"CENTRALIZED": "Centralized", "FED_IID": "Fed IID"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def as_numeric(frame: pd.DataFrame, columns: list[str]) -> None:
    for column in columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")


def load_analysis(input_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, str]]:
    input_files = {
        "conflict": input_dir / "CONFLICT_DECOMPOSITION.csv",
        "feature": input_dir / "FEATURE_SCALING_RESULTS_PER_SEED.csv",
        "pair_audit": input_dir / "FEATURE_BUDGET_PAIR_AUDIT.csv",
    }
    hashes = {name: sha256(path) for name, path in input_files.items()}

    conflict = pd.read_csv(input_files["conflict"])
    metric_cols = [
        "Overall_Accuracy_pct", "Overall_Conflict_Rate_pct",
        "Conditional_Conflict_Rate_pct", "Coverage_pct", "NoRule_Rate_pct",
        "Conflict_Only_Accuracy_pct", "NoRule_Default_Accuracy_pct",
        "Rule_Covered_Accuracy_pct",
    ]
    as_numeric(conflict, metric_cols)
    replay = conflict[
        conflict["Policy"].eq("STANDARD_VOTING")
        & conflict["Variant"].eq("A_ALL_RULES")
        & conflict["Scenario"].isin(SCENARIOS)
    ].copy()

    # This replay export did not record the split protocol, source commit, or row hashes.
    if len(replay) != 83 * 3 * 2:
        raise ValueError(f"Expected 498 replay rows, found {len(replay)}")
    counts = replay.groupby(["Dataset", "Seed", "Scenario"]).size()
    if not counts.eq(1).all():
        raise ValueError("Replay is not unique by Dataset × Seed × Scenario")
    wide = replay.pivot(index=["Dataset", "Seed"], columns="Scenario", values="Overall_Accuracy_pct")
    if len(wide) != 249 or wide[SCENARIOS].isna().any().any():
        raise ValueError("Expected 249 complete Dataset × Seed pairs")
    wide["FED_MINUS_CENTRAL_PP"] = wide["FED_IID"] - wide["CENTRALIZED"]
    pairs = {
        "n_pairs": len(wide),
        "fed_higher": int((wide["FED_MINUS_CENTRAL_PP"] > 1e-12).sum()),
        "central_higher": int((wide["FED_MINUS_CENTRAL_PP"] < -1e-12).sum()),
        "ties": int((wide["FED_MINUS_CENTRAL_PP"].abs() <= 1e-12).sum()),
        "mean_accuracy_delta_pp": float(wide["FED_MINUS_CENTRAL_PP"].mean()),
    }

    features = pd.read_csv(input_files["feature"])
    as_numeric(features, [
        "Seed", "Feature_Budget", "Test_Rows", "Accuracy_pct",
        "Overall_Conflict_Rate_pct", "Test_Coverage_pct", "NoRule_Rate_pct",
        "Rule_Count",
    ])
    feature_rows: list[pd.DataFrame] = []
    for dataset, budget, label in FEATURES:
        rows = features[
            features["Dataset"].eq(dataset)
            & features["Seed"].eq(38)
            & features["Policy"].eq("STANDARD_VOTING")
            & features["Variant"].eq("A_ALL_RULES")
            & features["Feature_Set"].eq(f"ALL_FEATURES_{budget}")
            & features["Scenario"].isin(SCENARIOS)
        ].copy()
        if set(rows["Scenario"]) != set(SCENARIOS) or len(rows) != 2:
            raise ValueError(f"Missing unique feature pilot pair: {dataset} F{budget}")
        rows["Dataset_Label"] = label
        rows["Conditional_Conflict_Rate_pct"] = (
            rows["Overall_Conflict_Rate_pct"] / rows["Test_Coverage_pct"] * 100
        )
        feature_rows.append(rows)
    feature_data = pd.concat(feature_rows, ignore_index=True)

    audit = pd.read_csv(input_files["pair_audit"])
    audit = audit[
        audit["Seed"].astype(str).eq("38")
        & audit["Scenario"].isin(SCENARIOS)
        & audit["Policy"].eq("ALL_SIX_POLICIES")
        & audit["Variant"].eq("A_ALL_RULES_AND_B2")
        & audit["Dataset_Pair"].isin([
            "WINE_F6_TO_F13", "BREAST_CANCER_F6_TO_F12", "BREAST_CANCER_F6_TO_F30",
        ])
    ]
    if audit.empty:
        raise ValueError("Feature-pair audit rows are missing")
    if not audit["Split_Row_Hashes_Equal"].astype(str).str.lower().eq("true").all():
        raise ValueError("Feature pilot split row hashes do not match")
    if not audit["Client_Partition_Hash_Equal"].astype(str).str.lower().eq("true").all():
        raise ValueError("Feature pilot client partition hashes do not match")

    return replay, wide.reset_index(), feature_data, {**hashes, **pairs}


def write_summary_csv(replay: pd.DataFrame, pairs: pd.DataFrame, feature_data: pd.DataFrame, out_path: Path) -> None:
    aggregate_metrics = [
        "Overall_Accuracy_pct", "Coverage_pct", "Overall_Conflict_Rate_pct",
        "Conditional_Conflict_Rate_pct", "NoRule_Rate_pct",
        "Conflict_Only_Accuracy_pct", "NoRule_Default_Accuracy_pct",
        "Rule_Covered_Accuracy_pct",
    ]
    summary_rows = []
    for scenario, group in replay.groupby("Scenario", sort=False):
        row = {"Record_Type": "83_dataset_replay_mean", "Scenario": scenario}
        row["Observations"] = len(group)
        for metric in aggregate_metrics:
            row[metric] = group[metric].mean()
        summary_rows.append(row)
    pair_delta = pairs["FED_IID"] - pairs["CENTRALIZED"]
    summary_rows.append({
        "Record_Type": "paired_accuracy_direction",
        "Scenario": "FED_IID_MINUS_CENTRALIZED",
        "Observations": len(pair_delta),
        "Mean_Accuracy_Delta_pp": pair_delta.mean(),
        "Fed_Higher_Pairs": int((pair_delta > 1e-12).sum()),
        "Central_Higher_Pairs": int((pair_delta < -1e-12).sum()),
        "Tied_Pairs": int((pair_delta.abs() <= 1e-12).sum()),
    })
    for _, row in feature_data.iterrows():
        summary_rows.append({
            "Record_Type": "seed38_feature_pilot",
            "Scenario": row["Scenario"],
            "Dataset": row["Dataset"],
            "Feature_Budget": int(row["Feature_Budget"]),
            "Test_Rows": int(row["Test_Rows"]),
            "Accuracy_pct": row["Accuracy_pct"],
            "Overall_Conflict_Rate_pct": row["Overall_Conflict_Rate_pct"],
            "Conditional_Conflict_Rate_pct": row["Conditional_Conflict_Rate_pct"],
            "Coverage_pct": row["Test_Coverage_pct"],
            "NoRule_Rate_pct": row["NoRule_Rate_pct"],
            "Rule_Count": int(row["Rule_Count"]),
        })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(summary_rows).to_csv(out_path, index=False, float_format="%.6f")


def draw_figure(replay: pd.DataFrame, pairs: pd.DataFrame, feature_data: pd.DataFrame, svg_path: Path, png_path: Path) -> None:
    plt.rcParams.update({
        "font.family": ["Microsoft JhengHei", "Arial", "DejaVu Sans"],
        "font.size": 10,
        "axes.titlesize": 13,
        "axes.labelsize": 10,
        "svg.fonttype": "none",
    })
    fig = plt.figure(figsize=(15, 10), facecolor="#F8F7F2")
    grid = fig.add_gridspec(2, 2, height_ratios=[0.82, 1.18], hspace=0.40, wspace=0.30)
    fig.suptitle("集中式 vs Fed IID：勝負、覆蓋與 Feature Pilot", fontsize=20, fontweight="bold", color="#173247", y=0.98)

    ax = fig.add_subplot(grid[0, 0])
    means = replay.groupby("Scenario")["Overall_Accuracy_pct"].mean()
    bars = ax.bar(
        [0, 1], [means["CENTRALIZED"], means["FED_IID"]],
        color=[COLORS[s] for s in SCENARIOS], width=0.62, zorder=3,
    )
    ax.set_xticks([0, 1], ["集中式", "Fed IID"])
    ax.set_ylabel("Mean test accuracy (%)")
    ax.set_ylim(0, 100)
    ax.set_title("A  83 資料集 × 3 seeds：249 組描述性配對", loc="left", fontweight="bold")
    ax.grid(axis="y", alpha=0.22, zorder=0)
    for bar, scenario in zip(bars, SCENARIOS):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 2, f"{bar.get_height():.2f}%", ha="center", fontweight="bold")
    delta = means["FED_IID"] - means["CENTRALIZED"]
    paired_delta = pairs["FED_IID"] - pairs["CENTRALIZED"]
    fed_higher = int((paired_delta > 1e-12).sum())
    central_higher = int((paired_delta < -1e-12).sum())
    ties = int((paired_delta.abs() <= 1e-12).sum())
    ax.text(
        0.5, 0.12,
        f"Fed IID − 集中式 = {delta:+.2f} pp\n配對方向：Fed 高 {fed_higher} · 集中式高 {central_higher} · 平手 {ties}",
        transform=ax.transAxes, ha="center", va="center",
        bbox={"boxstyle": "round,pad=0.55", "facecolor": "white", "edgecolor": "#CFD8DE"},
    )

    ax = fig.add_subplot(grid[0, 1])
    metric_info = [
        ("Coverage_pct", "Coverage"),
        ("Overall_Conflict_Rate_pct", "Overall conflict"),
        ("Conditional_Conflict_Rate_pct", "Conflict among covered"),
        ("NoRule_Rate_pct", "NoRule / default"),
    ]
    y = np.arange(len(metric_info))
    height = 0.32
    for offset, scenario in zip([-height/2, height/2], SCENARIOS):
        values = [replay.loc[replay["Scenario"].eq(scenario), m].mean() for m, _ in metric_info]
        ax.barh(y + offset, values, height=height, color=COLORS[scenario], label=LABELS[scenario], zorder=3)
        for yi, value in zip(y + offset, values):
            ax.text(value + 1.0, yi, f"{value:.1f}", va="center", fontsize=9)
    ax.set_yticks(y, [label for _, label in metric_info])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Mean of dataset × seed rates (%)")
    ax.set_title("B  為什麼平均 Accuracy 方向可能不同？", loc="left", fontweight="bold")
    ax.grid(axis="x", alpha=0.22, zorder=0)
    ax.legend(frameon=False, loc="lower right")

    ax = fig.add_subplot(grid[1, :])
    ax.axis("off")
    ax.set_title("C  Feature count pilot：固定 seed 38、同一 split 與 client partition；小樣本描述性結果",
                 loc="left", fontweight="bold", pad=14)
    table_rows = []
    for dataset, budget, name in FEATURES:
        rowset = feature_data[
            feature_data["Dataset"].eq(dataset)
            & feature_data["Feature_Budget"].eq(budget)
        ]
        vals = {r["Scenario"]: r for _, r in rowset.iterrows()}
        def cell(s: str) -> str:
            r = vals[s]
            return (
                f'{r["Accuracy_pct"]:.1f}%  /  '
                f'{r["Overall_Conflict_Rate_pct"]:.1f}%  /  '
                f'{r["Test_Coverage_pct"]:.1f}%'
            )
        table_rows.append([name, f"F{budget}", cell("CENTRALIZED"), cell("FED_IID")])
    table = ax.table(
        cellText=table_rows,
        colLabels=["Dataset", "Features", "Centralized  Acc / conflict / coverage", "Fed IID  Acc / conflict / coverage"],
        colWidths=[0.20, 0.12, 0.34, 0.34],
        cellLoc="center", loc="upper center", bbox=[0.02, 0.25, 0.96, 0.66],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    for (r, c), cell in table.get_celld().items():
        cell.set_edgecolor("#D8E0E5")
        if r == 0:
            cell.set_facecolor("#173247")
            cell.set_text_props(color="white", weight="bold")
        elif r % 2:
            cell.set_facecolor("#FFFFFF")
        else:
            cell.set_facecolor("#EEF2F2")
    ax.text(
        0.03, 0.12,
        "讀法：Breast cancer F6 的 Fed IID overall conflict 低（4.42%），但 coverage 也只有 75.22%；"
        "只看 covered rows，conditional conflict 為 5.88%。增加到 F12 後 coverage = 100%，overall / conditional conflict 都是 17.70%。",
        transform=ax.transAxes, ha="left", va="center", wrap=True, fontsize=10, color="#283D4A",
    )
    ax.text(
        0.03, 0.02,
        "Pilot 僅兩個資料集、每個較大 feature arm 只有 seed 38；feature 為原始欄位前綴。不能外推為普遍趨勢或因果結論。",
        transform=ax.transAxes, ha="left", va="center", fontsize=9, color="#657681",
    )

    for axis in fig.axes:
        for spine in axis.spines.values():
            spine.set_color("#D8E0E5")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(svg_path, format="svg", bbox_inches="tight", facecolor=fig.get_facecolor())
    fig.savefig(png_path, format="png", dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True, help="Folder containing the archived sprint CSVs")
    parser.add_argument("--summary-csv", type=Path, required=True)
    parser.add_argument("--figure-dir", type=Path, required=True)
    args = parser.parse_args()
    replay, pairs, feature_data, info = load_analysis(args.input_dir)
    write_summary_csv(replay, pairs, feature_data, args.summary_csv)
    draw_figure(
        replay, pairs, feature_data,
        args.figure_dir / "centralized_fed_iid_review.svg",
        args.figure_dir / "centralized_fed_iid_review.png",
    )
    print(f"replay rows: {len(replay)}; dataset-seed pairs: {info['n_pairs']}")
    print(
        f"Fed higher={info['fed_higher']}, Central higher={info['central_higher']}, "
        f"ties={info['ties']}, mean Fed-Central={info['mean_accuracy_delta_pp']:.6f} pp"
    )
    for name in ["conflict", "feature", "pair_audit"]:
        print(f"sha256 {name}: {info[name]}")
    print(f"wrote {args.summary_csv}")
    print(f"wrote {args.figure_dir / 'centralized_fed_iid_review.svg'}")
    print(f"wrote {args.figure_dir / 'centralized_fed_iid_review.png'}")


if __name__ == "__main__":
    main()
