"""Report data for the meeting's 80(60/20)/20 arm (2026-11-30), means only.

Pairs, on the SAME outer 20 % test rows (asserted per model at run time):
  * NESTED_60_20_20  : /home/user/lem2_runs/protocol_602020_20261130 (train 60 %, select policy on 20 % val)
  * NESTED_64_16_20  : /home/user/lem2_runs/protocol_compare_20261128 (original nested split)
  * HOLDOUT_80_20    : same protocol-comparison lane (all 80 % trains the rules)
Policy selection on validation accuracy (secondary table: balanced accuracy); ties broken by
fedrs.experiment.POLICY_ORDER, exactly as report_data.protocol_tables. Only datasets complete in BOTH
lanes are used. Seeds are averaged within a dataset first, then datasets are averaged (equal weight).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_data as rd  # noqa: E402

P60 = rd.RUNS / "protocol_602020_20261130"
SELECTION_COLS = ["nested_selected_test", "nested_oracle_test", "holdout_same_policy_test",
                  "holdout_oracle_test", "selected_is_best"]


def load(lane: Path, interim: bool):
    p60, s60 = rd.load_lane(lane, protocol=True)
    prot, sprot = rd.load_lane(rd.LANES["protocol"], protocol=True)
    if interim:  # INTERIM ONLY: any decided 60/20/20 model, paired on (dataset, seed, scenario)
        common = set(p60.dataset) & rd.complete_datasets(sprot, False)
        keys = p60[["dataset", "seed", "scenario"]].drop_duplicates()
        prot = prot.merge(keys, on=["dataset", "seed", "scenario"])
    else:
        common = rd.complete_datasets(s60, False) & rd.complete_datasets(sprot, False)
    p60, prot = p60[p60.dataset.isin(common)], prot[prot.dataset.isin(common)]
    return p60, prot, common, s60


def three_way(p60, prot):
    """Selected-policy test means for 60/20/20 and 64/16/20, and 80/20 with each arm's chosen policy."""
    t60 = rd.protocol_tables(pd.concat([p60, prot[prot.protocol == "HOLDOUT_80_20"]]), nested="NESTED_60_20_20")
    t64 = rd.protocol_tables(prot, nested="NESTED_64_16_20")
    key = ["criterion", "dataset", "seed", "scenario", "rule_variant"]
    a = t60["selection_models"].set_index(key)
    b = t64["selection_models"].set_index(key)
    m = pd.DataFrame({"sel60_test": a.nested_selected_test, "sel64_test": b.nested_selected_test,
                      "holdout_with_60_policy": a.holdout_same_policy_test,
                      "holdout_with_64_policy": b.holdout_same_policy_test,
                      "same_policy_chosen": (a.selected_policy == b.selected_policy).astype(float) * 100}).dropna().reset_index()
    m["sel60_minus_sel64_pp"] = m.sel60_test - m.sel64_test
    summary = rd.dataset_mean(m, ["criterion", "scenario", "rule_variant"],
                              ["sel60_test", "sel64_test", "sel60_minus_sel64_pp", "holdout_with_60_policy",
                               "holdout_with_64_policy", "same_policy_chosen"])
    return t60, summary


def render(t60, summary, n_common, status60):
    sc = rd.SC_ZH
    acc = summary[summary.criterion == "accuracy_pct"]
    sel = t60["selection"][t60["selection"].criterion == "accuracy_pct"]
    lines = ["# 80(60/20)/20 結果（會議 #3/#4，只放平均）", "",
             f"產生時間：{datetime.now(timezone.utc).isoformat(timespec='seconds')}；兩條線都完整的資料集：{n_common} 份。",
             f"60/20/20 線狀態：{int(status60.decided.sum())} 個模型已決定（成功 {int(status60.ok.sum())}）。", "",
             "同一個外層 20% 測試集（每個模型執行時都檢查過測試列完全相同）。策略用驗證集準確率選，平手依 POLICY_ORDER。", "",
             "## 驗證集選出的策略：60/20 vs 64/16，以及 80/20 用同一策略", "",
             "| 情境 | 規則變體 | 60/20 選出 | 64/16 選出 | 60/20 − 64/16 (pp) | 80/20 用 60/20 選的策略 | 兩者選同一策略 (%) |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for r in acc.itertuples():
        lines.append(f"| {sc[r.scenario]} | {r.rule_variant} | {r.sel60_test:.2f} | {r.sel64_test:.2f} | "
                     f"{r.sel60_minus_sel64_pp:+.2f} | {r.holdout_with_60_policy:.2f} | {r.same_policy_chosen:.1f} |")
    lines += ["", "## 60/20 選策略的效果", "",
              "| 情境 | 規則變體 | 選出 | 事後最佳 (oracle) | 80/20 同策略 | 80/20 oracle | 選中最佳 (%，平手算選中) |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for r in sel.itertuples():
        lines.append(f"| {sc[r.scenario]} | {r.rule_variant} | {r.nested_selected_test:.2f} | {r.nested_oracle_test:.2f} | "
                     f"{r.holdout_same_policy_test:.2f} | {r.holdout_oracle_test:.2f} | {r.selected_is_best:.1f} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lane", default=str(P60), help="60/20/20 run directory")
    ap.add_argument("--interim", action="store_true", help="use incomplete datasets (labelled INTERIM)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    p60, prot, common, s60 = load(Path(args.lane), args.interim)
    if not common:
        raise SystemExit("no dataset complete in both lanes yet")
    t60, summary = three_way(p60, prot)
    summary.round(4).to_csv(out / "SELECTED_60_vs_64_vs_80.csv", index=False)
    t60["selection"].round(4).to_csv(out / "SELECTION_60_20_20.csv", index=False)
    t60["selection_counts"].round(4).to_csv(out / "SELECTION_COUNTS_60_20_20.csv", index=False)
    t60["fixed_policy"].round(4).to_csv(out / "FIXED_POLICY_60_vs_80.csv", index=False)
    s60.to_csv(out / "STATUS_60_20_20.csv", index=False)
    text = render(t60, summary, len(common), s60)
    if args.interim:
        text = "> **INTERIM**：使用未完成的資料集（只取已跑完的 seed/情境），不是最終結果。\n\n" + text
    (out / "REPORT_602020.md").write_text(text, encoding="utf-8")
    print(json.dumps({"common_datasets": len(common), "p60_decided": int(s60.decided.sum())}))


if __name__ == "__main__":
    main()
