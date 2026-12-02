"""Figures 4-6 for the class separability study, drawn ONLY from existing analysis artifacts (no recomputation).

fig4: exact accuracy decomposition (replay sample) - CONFLICT_ACCURACY_DECOMPOSITION.csv
fig5: Conflict x Separability interaction coefficients with 95% cluster-bootstrap CIs - raw/moderation.json
fig6: policy pre-selection by train-only separability vs fixed STV vs per-model validation selection
      - raw/PRESELECTION_LODO_SUMMARY.csv
Categorical slots 1-3 of the reference palette (blue #257de0, orange #f47230, aqua #00b894; validated set);
values are labelled directly (relief rule for the low-contrast aqua).
"""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

D = Path(sys.argv[1])
OUT = D / "figures"
B, O, A = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.edgecolor": GRID, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "font.family": ["Microsoft JhengHei", "DejaVu Sans"]})
SC = [("CENTRALIZED", "Centralized"), ("FED_IID", "Fed IID"), ("FED_A05", "Fed α=0.5"), ("FED_A01", "Fed α=0.1")]

# ---- fig4: stacked decomposition (shares of test rows), ALL datasets of the replay sample
d = pd.read_csv(D / "CONFLICT_ACCURACY_DECOMPOSITION.csv")
d = d[d.separability_tercile == "ALL"].set_index("scenario")
fig, ax = plt.subplots(figsize=(8.5, 3.6))
y = range(len(SC))
left = [0.0] * len(SC)
for col, lab, c in (("single_correct_share", "Single-candidate rows, correct", B), ("conflict_correct_share", "Conflict rows, correct", O),
                    ("norule_correct_share", "No-rule (default) rows, correct", A)):
    vals = [d.loc[s, col] for s, _ in SC]
    ax.barh(list(y), vals, left=left, color=c, height=0.55, edgecolor="white", linewidth=2, label=lab)
    for i, (v, l0) in enumerate(zip(vals, left)):
        if v >= 4:
            ax.text(l0 + v / 2, i, f"{v:.1f}", ha="center", va="center", fontsize=8.5, color=INK)
    left = [a + b for a, b in zip(left, vals)]
for i, tot in enumerate(left):
    ax.text(tot + 0.8, i, f"= {tot:.1f}%", va="center", fontsize=9, color=INK)
ax.set_yticks(list(y), [lab for _, lab in SC])
ax.invert_yaxis()
ax.set_xlim(0, 80)
ax.set_xlabel("Share of test rows correctly predicted (%), STANDARD_VOTING, variant A")
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.45, -0.42), ncol=3, fontsize=8.5)
fig.suptitle("Where accuracy comes from (exact counts; replay sample: 83 datasets ≤1,500 rows, seeds 1–3, V1)", x=0.01, ha="left", fontsize=11)
fig.tight_layout()
fig.savefig(OUT / "fig4_accuracy_decomposition.png", dpi=160)
plt.close(fig)

# ---- fig5: interaction coefficients with 95% CI (single series)
m = json.loads((D / "raw" / "moderation.json").read_text())
items = [("dataset_level_CENTRALIZED", "Dataset level: Centralized", "conflict_x_U"),
         ("dataset_level_FED_IID", "Dataset level: Fed IID", "conflict_x_U"),
         ("dataset_level_FED_A05", "Dataset level: Fed α=0.5", "conflict_x_U"),
         ("dataset_level_FED_A01", "Dataset level: Fed α=0.1", "conflict_x_U"),
         ("dataset_x_scenario_pooled", "Pooled (dataset × scenario)", "conflict_x_U"),
         ("seed_level_dataset_FE", "Seed level, within dataset (FE)", "conflict_dm_x_U_z")]
fig, ax = plt.subplots(figsize=(8.5, 3.6))
for i, (k, lab, term) in enumerate(items):
    b, lo, hi = m[k]["coef"][term]
    ax.plot([lo, hi], [i, i], color=B, linewidth=2)
    ax.plot([b], [i], "o", color=B, markersize=8, markeredgecolor="white", markeredgewidth=1.5)
    ax.text(hi + 0.3, i, f"{b:+.2f} [{lo:+.2f}, {hi:+.2f}]", va="center", fontsize=8.5, color=INK)
ax.axvline(0, color=INK2, linewidth=1)
ax.set_yticks(range(len(items)), [lab for _, lab, _ in items])
ax.invert_yaxis()
ax.set_xlim(-5, 15)
ax.set_xlabel("Conflict × Separability coefficient on accuracy (pp per SD; seed level: per 10 pp conflict × SD of U)")
fig.suptitle("Interaction is level-dependent: positive between datasets (3 scenarios), negative at α=0.1 and within datasets",
             x=0.01, ha="left", fontsize=11)
fig.tight_layout()
fig.savefig(OUT / "fig5_interaction_coefficients.png", dpi=160)
plt.close(fig)

# ---- fig6: pre-selection comparison (dot plot, 3 series)
s = pd.read_csv(D / "raw" / "PRESELECTION_LODO_SUMMARY.csv").set_index("scenario")
fig, ax = plt.subplots(figsize=(8.5, 3.4))
series = (("test_fixed_STV", "Fixed STANDARD_VOTING", O, -0.26), ("test_preselected", "Pre-selected by train-only separability (LODO)", A, 0.0),
          ("test_per_model_val_selection", "Per-model validation selection", B, 0.26))
for col, lab, c, off in series:
    xs = [s.loc[k, col] for k, _ in SC]
    ax.scatter(xs, [i + off for i in range(len(SC))], color=c, s=60, edgecolor="white", linewidth=1.5, zorder=3, label=lab)
    for i, v in enumerate(xs):
        ax.text(v + 0.15, i + off, f"{v:.2f}", va="center", fontsize=8, color=INK)
ax.set_yticks(range(len(SC)), [lab for _, lab in SC])
ax.invert_yaxis()
ax.set_xlabel("Test accuracy (%), 64/16/20, variant A, 186 datasets (seed means)")
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.45, -0.5), ncol=3, fontsize=8.5)
fig.suptitle("Can separability pre-select a conflict policy? Better than fixed STV in Non-IID, worse than validation selection",
             x=0.01, ha="left", fontsize=11)
fig.tight_layout()
fig.savefig(OUT / "fig6_policy_preselection.png", dpi=160)
plt.close(fig)
print("figures 4-6 ->", OUT)
