"""Figures 1-10 from the summary CSV files (no numbers are typed in here).

  D=docs/research/closure_20261223; python -m experiments.closure_20261223.figures --data $D/data --out $D/figures
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FuncFormatter, NullFormatter

BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
RAMP = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96", "#0e3d7e"]
REG = {"RANDOM_PERM": "Random permutation", "STRATIFIED": "Stratified (舊稱 IID)", "DIRICHLET_0.5": "Dirichlet α=0.5",
       "DIRICHLET_0.1": "Dirichlet α=0.1", "UNEQUAL": "Unequal 60/30/10", "OVERLAP_BOOT": "跨 Client 有放回（負對照）"}
CAUSE = {"CERTAINTY_LIMIT": "確定性限制：任何 Client 都沒有可用的確定規則", "SELECTION_LOSS": "規則生成：確定規則存在，但 LEM2 沒有選入",
         "PRUNING_LOSS": "冗餘刪除", "AGGREGATION_LOSS": "聯邦合併", "SCHEMA_MISMATCH": "Schema 不一致"}
ARM = {"A_BASELINE": "A 基準", "B1_KEEP_REDUNDANT": "B1 不刪冗餘", "B2_RELAXED": "B2 Relaxed LEM2", "C1_KCOVER": "C1 k-cover",
       "C2_PARTIAL_MATCH": "C2 Partial matching", "D_GLOBAL_CONF": "D 全域 confidence 篩選", "E1_MAX_CORRECT": "E1 答對率優先",
       "E2_LOW_CONFLICT": "E2 低衝突優先"}
KIND = (("single_pct", "Single", BLUE), ("consensus_pct", "Consensus", AQUA), ("conflict_pct", "Conflict", ORANGE),
        ("norule_pct", "NoRule", "#9a9a9a"))

plt.rcParams.update({"font.family": ["Microsoft JhengHei", "DejaVu Sans"], "font.size": 10,
                     "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "text.color": INK, "xtick.color": MUTED,
                     "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": GRID, "grid.linewidth": .8, "axes.axisbelow": True, "svg.fonttype": "path",
                     "svg.hashsalt": "closure", "axes.unicode_minus": False, "legend.frameon": False,
                     "figure.facecolor": "white"})


class Kit:
    def __init__(self, data: Path, out: Path, version: str):
        self.data, self.out, self.version = data, out, version
        out.mkdir(parents=True, exist_ok=True)

    def t(self, name: str) -> pd.DataFrame:
        return pd.read_csv(self.data / f"{name}.csv")

    def save(self, fig, name: str, title: str, note: str):
        fig.suptitle(title, x=0.01, y=0.995, ha="left", va="top", fontsize=13, fontweight="bold")
        fig.text(0.01, 0.005, f"{note}\n資料：data/ 內的 CSV；版本：{self.version}", fontsize=8, color=MUTED, va="bottom")
        fig.savefig(self.out / f"{name}.svg", metadata={"Date": None})
        fig.savefig(self.out / f"{name}.png", dpi=170, metadata={"Software": None})
        plt.close(fig)
        print(name, flush=True)


def _legend(fig, handles: list, labels: list, y: float = 0.93, ncol: int = 4):
    fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.005, y), ncol=ncol, fontsize=9, columnspacing=1.4)


def _hstack(ax, labels, frame, parts, height=.62):
    y, left, hs = np.arange(len(labels)), np.zeros(len(labels)), []
    for col, _, color in parts:
        v = frame[col].to_numpy()
        hs.append(ax.barh(y, v, left=left, height=height, color=color, edgecolor="white", linewidth=1.5))
        for i, x in enumerate(v):
            if x >= 7:
                ax.text(left[i] + x / 2, i, f"{x:.0f}", ha="center", va="center", fontsize=8,
                        color="white" if color == BLUE else INK)
        left += v
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    return hs


def _tags(ax, xs, ys, place: dict):
    """Arm letters next to their markers; arms with (almost) the same position share one label."""
    names: dict = {}
    for arm in xs.index:
        tag = arm.split("_")[0]
        for first in names:
            fx, fy, tags = names[first]
            if abs(fx - xs[arm]) < .004 * np.ptp(xs) and abs(fy - ys[arm]) < .02 * np.ptp(ys) or \
                    (first not in place or tag not in place) and abs(fx - xs[arm]) < .05 * np.ptp(xs) \
                    and abs(fy - ys[arm]) < .09 * np.ptp(ys):
                tags.append(tag)
                break
        else:
            names[tag] = (xs[arm], ys[arm], [tag])
    for first, (x, y, tags) in names.items():
        ax.annotate(", ".join(tags), (x, y), xytext=place.get(first, (7, 7)), textcoords="offset points", fontsize=9.5,
                    fontweight="bold")


def f01(k: Kit):
    fig, ax = plt.subplots(figsize=(11, 5.4))
    ax.axis("off")
    ax.set(xlim=(0, 110), ylim=(0, 54))

    def box(x, y, w, h, text, fc="#eef5fd", ec=BLUE):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2,rounding_size=1", fc=fc, ec=ec, lw=1.2))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=8.8, linespacing=1.5)

    def arrow(a, b):
        ax.annotate("", b, a, arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 1.2})

    grey = {"fc": "#f5f5f5", "ec": "#9a9a9a"}
    box(1, 22, 14, 12, "原始資料\n14 個公開資料集", **grey)
    box(20, 36, 16, 9, "訓練 80%\n無放回分給 3 個 Client")
    box(20, 7, 16, 9, "測試 20%\n固定留在 Server", **grey)
    for i, y in enumerate((44, 34.5, 25)):
        box(42, y, 19, 7.5, f"Client {i + 1}：LEM2\n（冗餘刪除後的規則）")
        arrow((36.4, 40.5), (41.6, y + 3.7))
        arrow((61.4, y + 3.7), (66.6, 38))
    box(67, 33, 17, 10, "Server：UNION\n規則去重、記錄來源")
    box(89, 33, 19, 10, "彙整 support 計數\n（只傳次數，不傳資料列）")
    box(67, 7, 17, 10, "規則匹配\nNoRule / Single /\nConsensus / Conflict", fc="#fff2ea", ec=ORANGE)
    box(89, 7, 19, 10, "預測與評分\nNoRule 一律算錯", fc="#fff2ea", ec=ORANGE)
    box(42, 7, 19, 9, "NoRule 逐列歸因\n5 類原因", fc="#e9f9f5", ec=AQUA)
    arrow((15.4, 30), (19.6, 39))
    arrow((15.4, 26), (19.6, 12.5))
    arrow((84.4, 38), (88.6, 38))
    arrow((98.5, 32.6), (78, 17.6))
    arrow((84.4, 12), (88.6, 12))
    arrow((66.6, 12), (61.4, 12))
    ax.annotate("", (74, 6.6), (28, 6.6), arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 1.2,
                                                    "connectionstyle": "arc3,rad=0.09"})
    fig.subplots_adjust(left=.01, right=.99, top=.93, bottom=.08)
    k.save(fig, "fig01_architecture", "圖 1　Federated LEM2 研究架構", "示意圖，沒有數據。")


def f02(k: Kit):
    d = k.t("T02_partition_overall").set_index("regime").loc[list(REG)]
    e = k.t("T01_partition_by_dataset")
    fig, axs = plt.subplots(1, 3, figsize=(11, 4.4), sharey=True)
    for ax, (c, name) in zip(axs, (("norule_pct", "NoRule"), ("conflict_pct", "Conflict"), ("correct_pct", "答對率（NoRule 算錯）"))):
        for i, r in enumerate(REG):
            v = e[e.regime == r][f"{c}_mean"]
            ax.scatter(v, np.full(len(v), i), s=22, color="#c4c4c4", zorder=2, linewidths=0)
            ax.scatter(d.loc[r, c], i, s=75, color=ORANGE if r == "OVERLAP_BOOT" else BLUE, edgecolor="white", lw=2, zorder=3)
            ax.text(d.loc[r, c], i - .3, f"{d.loc[r, c]:.1f}", ha="center", fontsize=8.5)
        ax.set(title=name, xlabel="占測試列 %", xlim=(-3, 103))
        ax.title.set_fontsize(10.5)
        ax.set_yticks(range(len(REG)), list(REG.values()))
    axs[0].set_ylim(len(REG) - .5, -.7)
    fig.subplots_adjust(left=.2, right=.985, top=.85, bottom=.22, wspace=.08)
    k.save(fig, "fig02_partition", "圖 2　六種 Client 分割方法的比較",
           "大點 = 14 個資料集的平均；灰點 = 單一資料集（42 seeds 平均）。3 個 Client、LEM2 + UNION、Standard Voting。")


def f03(k: Kit):
    a = k.t("T21_models_by_dataset")
    a = a[((a.kind == "CENTRAL") | ((a.kind == "FEDERATED") & (a.regime == "RANDOM_PERM")))]
    raw = pd.read_csv(k.data / "RAW_models.csv.gz")
    raw = raw[(raw.model == "CENTRAL") | ((raw.model == "FEDERATED") & (raw.regime == "RANDOM_PERM"))]
    g = raw.groupby(["model", "dataset"])[[p[0] for p in KIND]].mean()
    order = g.loc["FEDERATED"].sort_values("norule_pct", ascending=False).index
    fig, axs = plt.subplots(1, 2, figsize=(11, 5.6), sharey=True)
    for ax, (m, name) in zip(axs, (("CENTRAL", "Centralized"), ("FEDERATED", "Federated（random permutation）"))):
        hs = _hstack(ax, order, g.loc[m].loc[order], KIND)
        ax.set(title=name, xlabel="占測試列 %", xlim=(0, 100))
        ax.title.set_fontsize(10.5)
    _legend(fig, hs, [p[1] for p in KIND], y=.945)
    fig.subplots_adjust(left=.1, right=.985, top=.83, bottom=.17, wspace=.06)
    k.save(fig, "fig03_case_types", "圖 3　測試列的四種命中情況", "42 seeds 平均；小於 7% 的區塊不標數字，完整數值見 T01、T21。")


def f04(k: Kit):
    d = k.t("T06_norule_causes_by_dataset").query("regime == 'RANDOM_PERM'")
    p = d.pivot(index="dataset", columns="cause", values="pct_of_test")
    order = p.sum(axis=1).sort_values(ascending=False).index
    use = [("CERTAINTY_LIMIT", BLUE), ("SELECTION_LOSS", ORANGE), ("PRUNING_LOSS", AQUA)]
    fig, ax = plt.subplots(figsize=(10, 5.4))
    left, hs = np.zeros(len(p)), []
    for c, col in use:
        v = p.loc[order, c].to_numpy()
        hs.append(ax.barh(range(len(p)), v, left=left, color=col, height=.62, edgecolor="white", linewidth=1))
        left += v
    for i, x in enumerate(left):
        ax.text(x + .8, i, f"{x:.1f}", va="center", fontsize=9)
    ax.set_yticks(range(len(p)), order)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set(xlabel="NoRule 占測試列 %", xlim=(0, left.max() * 1.12))
    zero = [CAUSE[c] for c in ("AGGREGATION_LOSS", "SCHEMA_MISMATCH") if p[c].sum() == 0]
    fig.legend(handles=hs, labels=[CAUSE[c] for c, _ in use], loc="lower right", bbox_to_anchor=(.98, .2), fontsize=9.5)
    fig.subplots_adjust(left=.1, right=.98, top=.92, bottom=.17)
    k.save(fig, "fig04_norule_causes", "圖 4　NoRule 的逐列歸因（Federated, random permutation）",
           f"42 seeds 合計。計數為 0、因此未畫出的原因：{'、'.join(zero) or '無'}。")


def f05(k: Kit):
    d = k.t("T08_funnel").set_index("regime")
    st = (("oracle_certain_pct", "理論上限：\n任一確定規則"), ("raw_pct", "LEM2 原始\ncomplex"), ("local_union_pct", "刪除冗餘後\n（Local）"),
          ("union_pct", "UNION 後\n（Global）"), ("unambiguous_pct", "決策一致\n（無衝突）"), ("correct_pct", "最後答對"))
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.7), sharey=True)
    for ax, r in zip(axs, ("RANDOM_PERM", "DIRICHLET_0.1")):
        v = [d.loc[r, c] for c, _ in st]
        ax.bar(range(6), v, width=.5, color=[RAMP[1]] * 4 + [ORANGE, RAMP[4]])
        for i, x in enumerate(v):
            ax.text(i, x + 1.2, f"{x:.1f}", ha="center", fontsize=9.5)
        ax.set_xticks(range(6), [s[1] for s in st], fontsize=8.2)
        ax.set(title=f"{REG[r]}（平均規則數：原始 {d.loc[r, 'raw_rules']:.0f} → Local {d.loc[r, 'local_rules']:.0f}"
                     f" → Global {d.loc[r, 'union_rules']:.0f}）", ylim=(0, 108))
        ax.title.set_fontsize(10)
        ax.grid(axis="x", visible=False)
    axs[0].set_ylabel("占測試列 %")
    fig.subplots_adjust(left=.06, right=.99, top=.86, bottom=.26, wspace=.05)
    k.save(fig, "fig05_funnel", "圖 5　從規則生成到有效決策", "14 個資料集平均。最後一段可高於前一段，因為 Standard Voting 能答對部分 Conflict 列。")


def f06(k: Kit):
    g = k.t("T16_grid_pareto").query("model_regime == 'RANDOM_PERM'")
    s = k.t("T11_strategies_overall").query("model_regime == 'RANDOM_PERM'").set_index("arm")
    fig, axs = plt.subplots(1, 2, figsize=(11, 5))
    panels = (("answered_pct", "selective_acc_pct", "有作答的比例 %", "已作答列的答對率 %",
               {"D": (-14, 7), "A": (-2, 9), "C1": (-24, -16), "B2": (-18, -17), "C2": (5, -15)}),
              ("conflict_pct", "correct_pct", "Conflict %", "答對率 %（NoRule 算錯）",
               {"D": (-4, -18), "E2": (-14, 9), "E1": (2, 9), "C2": (-4, 9), "A": (-8, -18), "B2": (-4, 9), "C1": (-4, -18)}))
    for ax, (x, y, lx, ly, place) in zip(axs, panels):
        ax.scatter(g[~g.pareto][x], g[~g.pareto][y], s=18, color="#d0d0d0", label="其他設定")
        ax.scatter(g[g.pareto][x], g[g.pareto][y], s=34, color=BLUE, edgecolor="white", lw=1, label="Pareto 前緣（三目標）")
        ax.scatter(s[x], s[y], s=80, color=ORANGE, edgecolor="white", lw=1.5, zorder=4, label="驗證集選出的策略臂")
        _tags(ax, s[x], s[y], place)
        ax.margins(.06, .09)
        ax.set(xlabel=lx, ylabel=ly)
    h, lab = axs[0].get_legend_handles_labels()
    _legend(fig, h, lab, y=.94)
    fig.subplots_adjust(left=.065, right=.985, top=.84, bottom=.21, wspace=.18)
    k.save(fig, "fig06_tradeoff", "圖 6　Coverage、Accuracy、Conflict 的取捨（random permutation）",
           "灰點與藍點 = 96 種設定的測試結果，只供描述，沒有用來選設定。臂的代號見 04_COVERAGE_OPTIMIZATION.md。14 個資料集平均。")


def f07(k: Kit):
    d = k.t("T20_models_overall")
    e1 = k.t("T11_strategies_overall").query("arm == 'E1_MAX_CORRECT'").set_index("model_regime")
    pick = lambda kd, r: d[(d.kind == kd) & (d.regime == r)].iloc[0]
    rows = [("Centralized", pick("CENTRAL", "NONE"), BLUE), ("Centralized + E1", e1.loc["CENTRAL"], BLUE)]
    for r, n in (("RANDOM_PERM", "random perm."), ("DIRICHLET_0.5", "α=0.5")):
        rows += [(f"Local-only 平均（{n}）", pick("LOCAL_MEAN", r), "#9a9a9a"), (f"Federated（{n}）", pick("FEDERATED", r), ORANGE),
                 (f"Federated + E1（{n}）", e1.loc[r], ORANGE)]
    fig, axs = plt.subplots(1, 4, figsize=(12, 4.4), sharey=True)
    for ax, (c, name) in zip(axs, (("correct_pct", "答對率（NoRule 算錯）"), ("balanced_acc_pct", "Balanced Accuracy"),
                                   ("norule_pct", "NoRule"), ("conflict_pct", "Conflict"))):
        v = [r[1][c] for r in rows]
        ax.barh(range(len(rows)), v, color=[r[2] for r in rows], height=.58)
        for i, x in enumerate(v):
            ax.text(x + 1, i, f"{x:.1f}", va="center", fontsize=9)
        ax.set_yticks(range(len(rows)), [r[0] for r in rows])
        ax.set(title=name, xlabel="%", xlim=(0, max(v) * 1.2))
        ax.title.set_fontsize(10.5)
        ax.grid(axis="y", visible=False)
    axs[0].invert_yaxis()
    fig.subplots_adjust(left=.2, right=.99, top=.86, bottom=.2, wspace=.1)
    k.save(fig, "fig07_models", "圖 7　Centralized、Local-only、Federated 的比較",
           "14 個資料集平均。Local-only 每個 Client 只有 1/3 訓練資料。E1 = 只用訓練資料選出的策略。NoRule 與 Conflict 只計完整命中；partial matching 內部的分歧見 T33。")


def f08(k: Kit):
    fig, axs = plt.subplots(1, 3, figsize=(12, 5.4), sharey=True)
    d = k.t("T18_model_by_dataset_ci")
    s = k.t("T14_strategy_by_dataset_ci")
    sets = [(d[(d.comparison == "FEDERATED - CENTRAL") & (d.metric == "norule_pct")], "NoRule：Federated − Centralized"),
            (d[(d.comparison == "FEDERATED - LOCAL_MEAN") & (d.metric == "correct_pct")], "答對率：Federated − Local 平均"),
            (s[s.comparison == "E1_MAX_CORRECT - A_BASELINE"], "答對率：E1 − A（Federated）")]
    order = sets[0][0].sort_values("diff_pp").dataset.tolist()
    for ax, (x, name) in zip(axs, sets):
        x = x.set_index("dataset").loc[order]
        y = np.arange(len(x))
        ax.hlines(y, x.nb_ci95_low, x.nb_ci95_high, color=BLUE, lw=2)
        ax.scatter(x.diff_pp, y, s=55, color=BLUE, edgecolor="white", lw=1.5, zorder=3)
        ax.axvline(0, color=MUTED, lw=1.5, ls=(0, (6, 4)))
        ax.set(title=name, xlabel="差值（百分點）")
        ax.title.set_fontsize(10.5)
        ax.set_yticks(y, order)
        ax.grid(axis="y", visible=False)
    axs[0].invert_yaxis()
    fig.subplots_adjust(left=.09, right=.99, top=.88, bottom=.18, wspace=.07)
    k.save(fig, "fig08_seed_robustness", "圖 8　各資料集的穩定性：42 seeds 的平均差與 95% 區間",
           "區間為 Nadeau–Bengio 校正（同一資料集的不同切分並不獨立）。虛線 = 沒有差異。Random permutation。")


def f09(k: Kit):
    s = k.t("T11_strategies_overall").query("model_regime == 'RANDOM_PERM'").set_index("arm").loc[list(ARM)]
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.9), sharey=True)
    for ax, (c, lab) in zip(axs, (("rules", "Global 規則數（平均）"), ("rule_len", "平均規則長度（條件數）"))):
        ax.scatter(s[c], s["match_coverage_pct"], s=80, color=BLUE, edgecolor="white", lw=1.5, zorder=3)
        _tags(ax, s[c], s["match_coverage_pct"], {"A": (-8, -18), "B1": (2, 9), "C1": (-4, 9)} if c == "rules" else
              {"A": (-22, 8), "B1": (-14, -18), "C1": (-4, 9)})
        ax.set_xlabel(lab)
        ax.margins(.12, .15)
    axs[0].set_ylabel("完整命中的比例 %")
    fig.text(.065, .885, "　".join(ARM.values()), fontsize=8.6, color=MUTED)
    fig.subplots_adjust(left=.065, right=.985, top=.86, bottom=.2, wspace=.06)
    k.save(fig, "fig09_complexity", "圖 9　規則數與規則長度對 Coverage 的關係", "Random permutation，14 個資料集平均。C2 不改規則，所以完整命中率與 A 相同。")


def f10(k: Kit):
    d = k.t("SCALING")
    col = {"canonical, centralized": "#9a9a9a", "bitset, centralized": BLUE, "bitset, slowest of 3 clients": ORANGE}
    lab = {"canonical, centralized": "Canonical（Python set），集中式", "bitset, centralized": "Bitset，集中式",
           "bitset, slowest of 3 clients": "Bitset，3 Client 中最慢者"}
    fig, axs = plt.subplots(1, 3, figsize=(12, 4.6))
    for ax, (ds, c, t) in zip(axs, (("nursery", "seconds", "nursery：執行時間（秒）"), ("krkp", "seconds", "krkp：執行時間（秒）"),
                                    ("nursery", "peak_mb", "nursery：Python 記憶體尖峰（MB）"))):
        for e, cc in col.items():
            x = d[(d.dataset == ds) & (d.engine == e)]
            ax.plot(x["rows"], x[c], color=cc, lw=2, marker="o", ms=7, mec="white", mew=1.5, label=lab[e])
            ax.annotate(f"{x[c].iloc[-1]:.2g}", (x["rows"].iloc[-1], x[c].iloc[-1]), xytext=(6, 4), textcoords="offset points",
                        fontsize=9)
        ax.set(title=t, xlabel="訓練列數（兩軸皆為對數）", xscale="log", yscale="log")
        ax.title.set_fontsize(10.5)
        ax.margins(x=.12)
        ax.set_xticks([500, 1000, 2000, 4000, 8000] if ds == "nursery" else [500, 1000, 2000, 3000])
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
            axis.set_minor_formatter(NullFormatter())
    h, names = axs[0].get_legend_handles_labels()
    _legend(fig, h, names, y=.94)
    fig.subplots_adjust(left=.05, right=.98, top=.81, bottom=.22, wspace=.2)
    k.save(fig, "fig10_scaling", "圖 10　執行時間與記憶體",
           "單一程序，3 次取最短時間。nursery 由 8,000 列到 12,960 列時間下降，兩次量測都如此，原因未查。canonical 只量到 4,000 列；同一列數下兩個引擎的規則逐條相同。記憶體以 tracemalloc 量測。")


def f11(k: Kit):
    a = k.t("T09_ablation_by_dataset")
    c = a[a.ablation.str.startswith("CENTRAL_FRAC")].assign(frac=lambda d: 100 * d.ablation.str[-4:].astype(float))
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    last = {}
    for ds, x in c.groupby("dataset"):
        x = x.sort_values("frac")
        up = x["norule_pct_mean"].iloc[-1] - x["norule_pct_mean"].iloc[0]
        color = ORANGE if up > 5 else BLUE if up < -5 else "#b0b0b0"
        ax.plot(x.frac, x["norule_pct_mean"], color=color, lw=2)
        last[ds] = x["norule_pct_mean"].iloc[-1]
    ys = -99.0
    for ds, y in sorted(last.items(), key=lambda q: q[1]):
        ys = max(y, ys + 3.6)
        ax.annotate(ds, (100, y), xytext=(104, ys), fontsize=9, va="center",
                    arrowprops={"arrowstyle": "-", "color": GRID, "lw": .8})
    ax.set(xlabel="使用的訓練資料比例 %（集中式 LEM2）", ylabel="NoRule 占測試列 %", xlim=(0, 118), ylim=(-2, 95))
    ax.set_xticks([5, 20, 33, 50, 75, 100])
    hs = [plt.Line2D([], [], color=x, lw=2) for x in (ORANGE, BLUE, "#b0b0b0")]
    _legend(fig, hs, ["資料越多，NoRule 上升逾 5 pp", "下降逾 5 pp", "變化在 5 pp 以內"], y=.945)
    fig.subplots_adjust(left=.075, right=.985, top=.86, bottom=.18)
    k.save(fig, "fig11_learning_curve", "圖 11　訓練資料越多，NoRule 不一定越低", "42 seeds 平均；比較 5% 與 100% 訓練資料。探索性分析。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    man = json.loads((Path(a.data).parent / "evidence" / "RUN_MANIFEST.json").read_text(encoding="utf-8"))
    k = Kit(Path(a.data), Path(a.out), f"commit {man['git_commit'][:8]}，code hash {man['code_hash']}")
    for f in (f01, f02, f03, f04, f05, f06, f07, f08, f09, f10, f11):
        f(k)


if __name__ == "__main__":
    main()
