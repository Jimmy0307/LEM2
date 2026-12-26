# 06 統計驗證（RQ5）

**執行量**：1,260 cells（14 資料集 × 42 seeds × 2 種實驗 + 2 個群組資料集 × 42 seeds），0 失敗，全部來自同一份程式碼（code hash `c6620f2a7f1d82d5`）。沒有混用任何歷史研究的數字。

## 1. 方法

- **統計單位是資料集（n = 14）**：先在資料集內平均 42 seeds，再做 Wilcoxon signed-rank。不把逐筆預測或 seeds 當成獨立樣本。
- 每張表內，同一指標的所有比較做 Holm 校正；不同表、不同分割各自校正，沒有跨全部表格校正。
- 95% CI：對資料集做 10,000 次 bootstrap。n = 14 時這種區間偏窄。
- 單一資料集：Nadeau–Bengio 校正區間。
- 效果量：每張檢定表都有平均差、中位數差、SD、Cohen's dz、rank-biserial、勝負數。
- 14 個資料集是立意挑選，推論範圍限於這類資料。

## 2. 事前假說的判定

| 假說 | 判定 | 證據 |
|---|---|---|
| H1a | 支持 | NoRule diff -0.03 pp, 90% CI [-0.18, 0.11] |
| H1b | 支持 | NoRule diff +0.15 pp, 90% CI [-0.05, 0.36] |
| H1c norule_pct | 支持 | diff +6.37 pp, Holm p 0.0231 |
| H1c conflict_pct | 支持 | diff -40.87 pp, Holm p 0.0006 |
| H2 | 支持 | SCHEMA_MISMATCH 0.0%; AGGREGATION_LOSS 0.0%; PRUNING_LOSS 1.0%; SELECTION_LOSS 9.2%; CERTAINTY_LIMIT 89.7% |
| H3 B1_KEEP_REDUNDANT | 不支持 | correct +0.02 pp (Holm p 1.0000); conflict +0.82 pp, 95% CI high 1.19 |
| H3 B2_RELAXED | 不支持 | correct +1.63 pp (Holm p 1.0000); conflict +9.70 pp, 95% CI high 12.87 |
| H3 C1_KCOVER | 不支持 | correct +0.02 pp (Holm p 1.0000); conflict +13.41 pp, 95% CI high 18.49 |
| H3 C2_PARTIAL_MATCH | 支持 | correct +2.87 pp (Holm p 0.0133); conflict +0.00 pp, 95% CI high 0.00 |
| H3 D_GLOBAL_CONF | 不支持 | correct -1.02 pp (Holm p 0.0103); conflict -13.04 pp, 95% CI high -7.84 |
| H3 E1_MAX_CORRECT | 不支持 | correct +3.29 pp (Holm p 1.0000); conflict -8.78 pp, 95% CI high -3.72 |
| H3 E2_LOW_CONFLICT | 不支持 | correct +3.09 pp (Holm p 1.0000); conflict -12.56 pp, 95% CI high -7.02 |
| H3 C2 (post hoc: conflict incl. partial matches) | 不支持 | conflict incl. partial +8.52 pp, 95% CI high 19.58 |
| H4a | 支持 | correct +7.79 pp, Holm p 0.0020 |
| H4b | 支持 | NoRule -14.00 pp (p 0.0015); Conflict +24.81 pp (p 0.0002) |

- **H2 名義上支持，但不可概括**：合計占比由 yeast 主導（見 03）。
- **H3 C2 以事後判定為準：不支持**（見 04）。
- H4a 中 heart 與 vehicle 的差值恰好相同，scipy 因此使用近似 p 值；精確值更小，判定不變。

## 3. 敏感度：逐一剔除資料集（事後）

| 比較 | 指標 | 全部 14 個 | 剔除任一個後的範圍 | 最大 p（未校正） |
|---|---|---|---|---|
| FEDERATED - CENTRAL | NoRule | -14.00 | -15.08 至 -11.99 | 0.000 |
| FEDERATED - CENTRAL | 答對率 | +7.41 | +6.33 至 +8.10 | 0.021 |
| FEDERATED - CENTRAL | 答對率（NoRule 改猜多數類別） | +2.28 | +1.79 至 +2.59 | 0.080 |
| FEDERATED - LOCAL_MEAN | 答對率 | +7.79 | +6.91 至 +8.38 | 0.000 |
| FEDERATED - LOCAL_MEAN | 答對率（NoRule 改猜多數類別） | +3.73 | +3.12 至 +4.02 | 0.000 |
| C2 - A | 答對率 | +2.87 | +1.33 至 +3.09 | 0.001 |
| C2 - (A + majority default) | 答對率 | -0.11 | -0.18 至 -0.00 | 1.000 |

「Federated 優於 Local-only」不依賴任何單一資料集。「Federated 優於 Centralized」在 NoRule 改猜多數類別之後，剔除一個資料集就可能不顯著。

## 4. 各資料集的 seed 穩定性：Federated − Local 平均，答對率

| 資料集 | Federated | Local 平均 | 差 (pp) | Nadeau–Bengio 95% CI | seeds 正／負 |
|---|---|---|---|---|---|
| balance | 80.80 | 61.58 | +19.22 | [16.17, 22.27] | 42／0 |
| car | 88.78 | 82.11 | +6.67 | [5.23, 8.11] | 42／0 |
| cmc | 38.40 | 27.43 | +10.97 | [8.60, 13.34] | 42／0 |
| german | 71.11 | 54.88 | +16.23 | [13.57, 18.88] | 42／0 |
| glass | 45.63 | 31.78 | +13.84 | [7.48, 20.20] | 42／0 |
| heart | 55.31 | 44.99 | +10.32 | [5.63, 15.01] | 41／0 |
| krkp | 98.20 | 96.64 | +1.56 | [0.78, 2.34] | 42／0 |
| mushroom | 99.98 | 99.96 | +0.02 | [-0.05, 0.09] | 20／8 |
| nursery | 96.22 | 92.45 | +3.77 | [3.26, 4.27] | 42／0 |
| tictactoe | 98.98 | 98.17 | +0.81 | [-0.08, 1.70] | 36／1 |
| vehicle | 58.81 | 48.49 | +10.32 | [7.96, 12.68] | 42／0 |
| voting | 95.16 | 91.15 | +4.00 | [1.53, 6.48] | 40／2 |
| wdbc | 93.42 | 88.23 | +5.19 | [2.87, 7.52] | 42／0 |
| yeast | 15.13 | 9.05 | +6.08 | [4.38, 7.79] | 42／0 |

![圖 8](figures/fig08_seed_robustness.png)

## 5. 執行階段

| 階段 | 結果 |
|---|---|
| Smoke 與回歸 | 與 12/21 nursery 結果 84/84 cells 的規則數與命中組成完全相同，此檢查不含投票後的答對率（`evidence/TEACHER_PROTOCOL_REGRESSION.json`） |
| Pilot | seeds 1001–1003，90 cells，0 失敗；只用於除錯與估時 |
| 正式確認 | seeds 1–42，1,260 cells，0 失敗 |
| 敏感度 | 特徵數、bins、reduct、訓練量（`T09`、`T10`）；逐一剔除資料集（`T30`） |

## 6. 限制

1. 假說在看過 pilot 後寫定，且使用同樣的 14 個資料集；這不是新資料上的獨立驗證。
2. 只測 3 個 Client、三等寬離散化、LEM2 一種規則學習法。
3. α=0.5 的策略比較、所有消融，以及 T30–T34 都屬探索性或事後分析。
