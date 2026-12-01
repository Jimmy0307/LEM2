"""Figures for the class separability study (dataset-level points; V1 main-run outcomes; train-only separability).

Ordinal tercile ramp (validated: dataviz validate_palette.js --ordinal, light surface, all checks pass):
LOW #84b9f3, MID #338ced, HIGH #1757ac. Text inks #191919 / #666666; recessive grid.
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

D = Path(sys.argv[1])
P = pd.read_csv(D / "raw" / "PROFILE_WITH_TERCILE.csv")
OUT = D / "figures"
OUT.mkdir(exist_ok=True)
COL = {"LOW": "#84b9f3", "MID": "#338ced", "HIGH": "#1757ac"}
SC = [("CEN", "Centralized"), ("IID", "Fed IID"), ("A05", "Fed α=0.5"), ("A01", "Fed α=0.1")]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.edgecolor": GRID, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "font.family": ["Microsoft JhengHei", "DejaVu Sans"]})


def legend(fig):
    """Figure-level legend below the panels so it never covers data."""
    handles = [plt.Line2D([], [], marker="o", linestyle="", markersize=6, color=COL[t], label=f"{t} separability (train-only U)")
               for t in ("LOW", "MID", "HIGH")]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=8.5)


def scatter(xcol, ycol, xlabel, ylabel, name, title):
    fig, axes = plt.subplots(1, 4, figsize=(13, 3.4), sharey=True)
    for ax, (s, lab) in zip(axes, SC):
        for t in ("LOW", "MID", "HIGH"):
            g = P[P.separability_tercile == t]
            ax.scatter(g[xcol.format(s=s)], g[ycol.format(s=s)], s=14, color=COL[t], edgecolor="white", linewidth=0.6, zorder=3)
        ax.set_title(lab, fontsize=10, color=INK)
        ax.set_xlabel(xlabel)
    axes[0].set_ylabel(ylabel)
    legend(fig)
    fig.suptitle(title, x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=[0, 0.07, 1, 1])
    fig.savefig(OUT / name, dpi=160)
    plt.close(fig)


scatter("overall_conflict_pct_{s}", "final_accuracy_six_mean_pct_{s}", "Overall conflict rate (%)", "Mean accuracy, six policies (%)",
        "fig1_conflict_vs_accuracy_by_separability.png",
        "Conflict vs accuracy by class separability tercile (each point = one dataset, 42-seed mean, V1)")
scatter("coverage_pct_{s}", "final_accuracy_six_mean_pct_{s}", "Test coverage (%)", "Mean accuracy, six policies (%)",
        "fig2_coverage_vs_accuracy_by_separability.png",
        "Coverage vs accuracy by class separability tercile (each point = one dataset, V1)")

fig, axes = plt.subplots(2, 4, figsize=(13, 5.6), sharex=True)
for j, (s, lab) in enumerate(SC):
    for t in ("LOW", "MID", "HIGH"):
        g = P[P.separability_tercile == t].groupby("active_feature_count")
        m = g[[f"overall_conflict_pct_{s}", f"final_accuracy_six_mean_pct_{s}"]].mean()
        n = g.size()
        keep = n[n >= 3].index        # show only feature counts with >= 3 datasets in the tercile
        axes[0, j].plot(keep, m.loc[keep, f"overall_conflict_pct_{s}"], color=COL[t], linewidth=2, marker="o", markersize=4)
        axes[1, j].plot(keep, m.loc[keep, f"final_accuracy_six_mean_pct_{s}"], color=COL[t], linewidth=2, marker="o", markersize=4)
    axes[0, j].set_title(lab, fontsize=10, color=INK)
    axes[1, j].set_xlabel("Active (used) feature count")
    for ax in axes[:, j]:
        ax.set_xticks(range(1, 7))
        ax.set_xlim(0.7, 6.3)
axes[0, 0].set_ylabel("Conflict rate (%)")
axes[1, 0].set_ylabel("Mean accuracy (%)")
legend(fig)
fig.suptitle("Active feature count (natural variation, not a controlled ladder) by separability tercile; cells with < 3 datasets hidden",
             x=0.01, ha="left", fontsize=11, color=INK)
fig.tight_layout(rect=[0, 0.05, 1, 1])
fig.savefig(OUT / "fig3_active_features_by_separability.png", dpi=160)
plt.close(fig)
print("figures ->", OUT)
