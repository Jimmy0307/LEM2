# 04 Coverage 與規則策略（RQ3）

**結論**
1. Coverage 可以提高，**但在 random permutation 下，未能證明任何策略勝過最簡單的做法「NoRule 就猜多數類別」**（E1 +0.31 pp，95% CI [−0.78, 1.82]）。這是負面結果。
2. 在 label skew（α=0.5）下，用驗證集選出的組合策略 E1 有實質改善：答對率 +7.42 pp，比「猜多數類別」對照仍多 5.48 pp。這個比較不在事前假說內，屬探索性。
3. Partial matching（C2）讓全部測試列都有答案，表面上通過 H3；事後稽核發現，它救回的列**每一筆**內部都有互相矛盾的規則，等於把 NoRule 換成 Conflict。這與採用的低門檻有關（θ = 0.5 或 0.01 會納入很多規則），不是 partial matching 的普遍性質。

## 1. 既有篩選的盤點

| 限制 | 既有基準 |
|---|---|
| Minimum support、confidence、規則長度、規則數上限 | **沒有** |
| 冗餘刪除 | 有：LEM2 local covering 的最後一步，是唯一的篩選 |
| 規則順序 | 只影響 FIRST_MATCH 政策 |
| 聯邦去重 | 有：條件與決策完全相同者合併，不改變命中 |

所以「放寬門檻」只有兩個可動之處：不刪冗餘（B1）、放寬確定性（B2）。

## 2. 策略定義

A 基準；B1 不刪冗餘；B2 Relaxed LEM2（純度 τ）；C1 k-cover；C2 LERS partial matching；D 全域 confidence 篩選；E1 驗證答對率最高；E2 在 E1 的 1 pp 內取最低 Conflict。完整定義見 01 第 6 節，程式在 `lem2x.py`、`predict.py`、`study.py`。所有設定只用 Client 訓練資料中的 20% 驗證列選出。

## 3. 結果：random permutation

| 臂 | 有作答 % | 完整命中 % | Conflict % | Conflict %（含 partial） | 答對率 % | 已作答答對率 % | Balanced Acc % | 規則數 |
|---|---|---|---|---|---|---|---|---|
| A_BASELINE | 91.48 | 91.48 | 32.16 | 32.16 | 73.99 | 78.54 | 65.83 | 168 |
| B1_KEEP_REDUNDANT | 91.55 | 91.55 | 32.99 | 32.99 | 74.01 | 78.51 | 65.80 | 177 |
| B2_RELAXED | 97.78 | 97.78 | 41.86 | 41.86 | 75.63 | 76.90 | 64.54 | 120 |
| C1_KCOVER | 92.06 | 92.06 | 45.57 | 45.57 | 74.01 | 78.10 | 65.04 | 317 |
| C2_PARTIAL_MATCH | 100.00 | 91.48 | 32.16 | 40.68 | 76.87 | 76.87 | 67.44 | 168 |
| D_GLOBAL_CONF | 88.61 | 88.61 | 19.12 | 19.12 | 72.98 | 79.61 | 64.61 | 136 |
| E1_MAX_CORRECT | 99.43 | 90.60 | 23.38 | 32.11 | 77.29 | 77.71 | 66.65 | 141 |
| E2_LOW_CONFLICT | 99.45 | 89.09 | 19.61 | 29.86 | 77.08 | 77.50 | 66.31 | 107 |

### 與基準 A 比較

| 分割 | 比較 | 答對率差 (pp) | 中位數 | 95% CI | 勝／負 | Holm p |
|---|---|---|---|---|---|---|
| RANDOM_PERM | C2_PARTIAL_MATCH - A_BASELINE | +2.87 | +0.53 | [0.40, 6.53] | 12／0 | 0.013 |
| RANDOM_PERM | E1_MAX_CORRECT - A_BASELINE | +3.29 | +0.04 | [0.08, 8.40] | 7／5 | 1.000 |
| RANDOM_PERM | E2_LOW_CONFLICT - A_BASELINE | +3.09 | -0.09 | [-0.10, 8.15] | 6／7 | 1.000 |

平均值受 yeast 影響很大（C2 在 yeast 為 +23.0 pp，中位數只有 +0.53 pp）。

### 與「A + 多數類別」比較

| 分割 | 比較 | 答對率差 (pp) | 中位數 | 95% CI | 勝／負 | Holm p |
|---|---|---|---|---|---|---|
| RANDOM_PERM | C2_PARTIAL_MATCH - A_PLUS_MAJORITY | -0.11 | +0.00 | [-0.47, 0.18] | 5／3 | 1.000 |
| RANDOM_PERM | E1_MAX_CORRECT - A_PLUS_MAJORITY | +0.31 | -0.20 | [-0.78, 1.82] | 4／9 | 1.000 |
| RANDOM_PERM | E2_LOW_CONFLICT - A_PLUS_MAJORITY | +0.10 | -0.51 | [-0.94, 1.57] | 3／10 | 0.760 |

Balanced Accuracy 與 Macro-F1 也沒有顯著改善（`T34`）。

### 事前判準（H3）

| 臂 | 判定 | 證據 |
|---|---|---|
| B1_KEEP_REDUNDANT | 不支持 | correct +0.02 pp (Holm p 1.0000); conflict +0.82 pp, 95% CI high 1.19 |
| B2_RELAXED | 不支持 | correct +1.63 pp (Holm p 1.0000); conflict +9.70 pp, 95% CI high 12.87 |
| C1_KCOVER | 不支持 | correct +0.02 pp (Holm p 1.0000); conflict +13.41 pp, 95% CI high 18.49 |
| C2_PARTIAL_MATCH | 符合 | correct +2.87 pp (Holm p 0.0133); conflict +0.00 pp, 95% CI high 0.00 |
| D_GLOBAL_CONF | 不支持 | correct -1.02 pp (Holm p 0.0103); conflict -13.04 pp, 95% CI high -7.84 |
| E1_MAX_CORRECT | 不支持 | correct +3.29 pp (Holm p 1.0000); conflict -8.78 pp, 95% CI high -3.72 |
| E2_LOW_CONFLICT | 不支持 | correct +3.09 pp (Holm p 1.0000); conflict -12.56 pp, 95% CI high -7.02 |
| C2 (post hoc: conflict incl. partial matches) | 不支持 | conflict incl. partial +8.52 pp, 95% CI high 19.58 |

C2 依原判準「符合」，因為原指標只計完整命中的 Conflict。獨立審查指出這是定義造成的；把 partial matching 內部的分歧計入後，Conflict 增加 8.52 pp（95% CI 上界 19.58），不再符合。**本研究以事後判定為準：H3 在 random permutation 下沒有任何臂成立。**

## 4. 結果：Dirichlet α=0.5（探索性）

| 臂 | 有作答 % | 完整命中 % | Conflict % | Conflict %（含 partial） | 答對率 % | 已作答答對率 % | Balanced Acc % | 規則數 |
|---|---|---|---|---|---|---|---|---|
| A_BASELINE | 94.71 | 94.71 | 50.34 | 50.34 | 68.31 | 70.74 | 60.09 | 130 |
| B1_KEEP_REDUNDANT | 94.75 | 94.75 | 51.13 | 51.13 | 68.35 | 70.76 | 60.09 | 137 |
| B2_RELAXED | 99.35 | 99.35 | 74.83 | 74.83 | 69.92 | 70.24 | 57.14 | 74 |
| C1_KCOVER | 95.17 | 95.17 | 62.66 | 62.66 | 68.54 | 70.70 | 59.59 | 244 |
| C2_PARTIAL_MATCH | 100.00 | 94.71 | 50.34 | 55.63 | 70.04 | 70.04 | 60.96 | 130 |
| D_GLOBAL_CONF | 87.11 | 87.11 | 16.17 | 16.17 | 70.78 | 78.55 | 61.70 | 92 |
| E1_MAX_CORRECT | 99.46 | 86.50 | 20.41 | 32.94 | 75.73 | 76.11 | 64.89 | 94 |
| E2_LOW_CONFLICT | 99.48 | 83.81 | 17.33 | 32.46 | 75.54 | 75.91 | 64.79 | 77 |

| 分割 | 比較 | 答對率差 (pp) | 中位數 | 95% CI | 勝／負 | Holm p |
|---|---|---|---|---|---|---|
| DIRICHLET_0.5 | C2_PARTIAL_MATCH - A_BASELINE | +1.73 | +0.23 | [0.22, 4.18] | 12／0 | 0.004 |
| DIRICHLET_0.5 | E1_MAX_CORRECT - A_BASELINE | +7.42 | +5.02 | [4.22, 11.10] | 13／1 | 0.001 |
| DIRICHLET_0.5 | E2_LOW_CONFLICT - A_BASELINE | +7.23 | +4.77 | [4.12, 10.77] | 13／1 | 0.001 |
| DIRICHLET_0.5 | C2_PARTIAL_MATCH - A_PLUS_MAJORITY | -0.21 | +0.01 | [-0.68, 0.09] | 7／2 | 0.515 |
| DIRICHLET_0.5 | E1_MAX_CORRECT - A_PLUS_MAJORITY | +5.48 | +3.05 | [2.92, 8.60] | 13／1 | 0.001 |
| DIRICHLET_0.5 | E2_LOW_CONFLICT - A_PLUS_MAJORITY | +5.29 | +2.85 | [2.66, 8.49] | 13／1 | 0.001 |

關鍵是**刪除全域不可靠的規則**。D 單獨使用時，Conflict 由 50.3% 降到 16.2%，代價是 NoRule 由 5.3% 升到 12.9%；E1 再以 partial matching 補上空缺。Balanced Accuracy 的改善校正後不顯著（+4.80 pp，Holm p 0.083）。更嚴格的對照是「D + 猜多數類別」：兩邊都猜多數類別時，篩選比基準高 4.69 pp（13 勝 1 負），E1 比篩選再高 0.96 pp（未校正 p = 0.035，`T40`）。所以大部分改善來自篩選這一步。

## 5. 取捨

![圖 6](figures/fig06_tradeoff.png)
![圖 9](figures/fig09_complexity.png)

| 做法 | 得到 | 犧牲 |
|---|---|---|
| B2 放寬確定性 | 完整命中 91.5% → 97.8%，規則少 29% | Conflict +9.7 pp；答對率在 9 個資料集下降 |
| C1 k-cover | 完整命中 +0.6 pp | 規則數約 1.9 倍，Conflict +13.4 pp，答對率不變 |
| C2 partial matching | 有作答 100% | 救回的列只有 42% 答對，與猜多數類別無異 |
| D 全域 confidence 篩選 | Conflict −13.0 pp | NoRule +2.9 pp，答對率 −1.0 pp |

96 種設定的 Pareto 前緣在 `T16`，使用測試結果繪製，只供描述。

## 6. 建議

- 分布相近的 Client：維持基準 LEM2，並明確報告 NoRule 的處理方式。不需要複雜策略。
- Label skew：先做全域 confidence 篩選，再處理 NoRule。用在論文主張前，應在新的資料集上確認。
