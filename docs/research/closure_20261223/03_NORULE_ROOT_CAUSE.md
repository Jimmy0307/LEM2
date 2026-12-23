# 03 NoRule 根因分析（RQ2）

**結論**
1. **聯邦合併沒有造成任何 NoRule**：12,169 筆中 0 筆。這是聯集的定義性質，不是研究發現；逐列檢查只證明程式正確。
2. NoRule 有兩種成因，依資料集而定：
   - **確定性限制**：cmc、glass、yeast、vehicle。離散化後，相同特徵組合在訓練資料中有不同答案，古典 LEM2 依定義不能產生確定規則。
   - **規則生成**：其餘 9 個有 NoRule 的資料集，包含 nursery。訓練資料中存在可命中的局部確定規則，但 LEM2 的 local covering 沒有選入。**這些規則不保證正確**：在「未選入」的列中，support 最高的那條只有 40% 答對（448／1,125）。krkp（7 筆）、wdbc（6 筆）、voting（9 筆）的筆數太少，歸類僅供參考。
3. 「NoRule 是主要瓶頸」只在 yeast、glass、tictactoe 成立。其餘 11 個資料集中，**發生在 Conflict 列的錯誤**多於 NoRule。這是描述性計數（Wilcoxon p = 0.068，不顯著），而且「發生在」不等於「由 Conflict 造成」，見第 4 節。

## 1. 逐列歸因（E1 random permutation，42 seeds 合計）

判定順序與定義見 01 第 5 節。

| 資料集 | NoRule 占測試列 % | NoRule 列數 | 確定性限制 | 規則生成 | 冗餘刪除 | 聯邦合併 | Schema |
|---|---|---|---|---|---|---|---|
| yeast | 69.52 | 8672 | 8593 | 78 | 1 | 0 | 0 |
| glass | 24.25 | 438 | 432 | 6 | 0 | 0 | 0 |
| cmc | 15.88 | 1968 | 1732 | 230 | 6 | 0 | 0 |
| vehicle | 3.34 | 237 | 162 | 74 | 1 | 0 | 0 |
| german | 1.30 | 109 | 0 | 101 | 8 | 0 | 0 |
| car | 1.25 | 182 | 0 | 163 | 19 | 0 | 0 |
| balance | 1.12 | 59 | 0 | 49 | 10 | 0 | 0 |
| heart | 0.94 | 24 | 0 | 21 | 3 | 0 | 0 |
| tictactoe | 0.91 | 73 | 0 | 54 | 19 | 0 | 0 |
| nursery | 0.35 | 385 | 0 | 329 | 56 | 0 | 0 |
| voting | 0.25 | 9 | 0 | 9 | 0 | 0 | 0 |
| wdbc | 0.13 | 6 | 0 | 6 | 0 | 0 | 0 |
| krkp | 0.03 | 7 | 0 | 5 | 2 | 0 | 0 |
| mushroom | 0.00 | 0 | 0 | 0 | 0 | 0 | 0 |

![圖 4](figures/fig04_norule_causes.png)

**不要只引用合計占比。** 全部合計時，確定性限制占 89.7%，符合 H2 事先寫定的判準；但 yeast 一個資料集就占 71% 的 NoRule 列：

| 範圍 | NoRule 列數 | 確定性限制占比（列合計）% | 確定性限制占比（資料集平均）% | 以確定性限制為主的資料集 | 以規則生成為主的資料集 |
|---|---|---|---|---|---|
| 全部 | 12169 | 89.73 | 27.24 | 4 | 9 |
| 不含 yeast | 3497 | 66.51 | 21.25 | 3 | 9 |

## 2. 為什麼會有「確定性限制」

這 10,919 列的特徵組合**全部**都在訓練資料中出現過，只是答案互相矛盾。所以它不是「沒看過的樣本」，而是離散化後的特徵不足以區分類別。

消融支持這個解釋（介入比較，屬探索性）：

| 介入 | 資料集數 | NoRule 差 (pp) | 95% CI | Holm p |
|---|---|---|---|---|
| FIRST6_FEATURES - BASE | 12 | +25.62 | [10.10, 44.38] | 0.017 |
| FIRST6_REDUCT - BASE | 12 | +25.62 | [10.10, 44.38] | 0.017 |
| LOCAL_REDUCT - BASE | 7 | -0.02 | [-0.23, 0.19] | 1.000 |
| BINS_2 - BASE | 7 | +19.10 | [7.60, 30.07] | 0.391 |
| BINS_5 - BASE | 7 | -4.81 | [-11.62, -0.03] | 1.000 |
| FIRST6_REDUCT - FIRST6_FEATURES | 12 | +0.00 | [0.00, 0.00] | 1.000 |
| CENTRAL 100% - CENTRAL 33% of training rows | 14 | +2.91 | [-0.42, 6.67] | 1.000 |

- 只用前 6 個特徵，NoRule 平均增加 25.6 pp。先前研究 NoRule 偏高，與限制特徵數一致；使用 reduct 與否則沒有差別。
- 3 bins 改成 2 bins，NoRule 平均增加 19.1 pp；改成 5 bins，yeast 由 69.5% 降到 45.9%，但 7 個連續型資料集的平均效果校正後不顯著。
- 訓練資料變多**不一定**降低 NoRule。集中式 LEM2 用 5% 到 100% 訓練資料，yeast 由 51% 升到 90%，nursery 由 12% 降到 2%。資料越多，矛盾越容易被看見。

![圖 11](figures/fig11_learning_curve.png)

這也解釋了 Federated 的 NoRule 為何低於 Centralized：每個 Client 只看到 1/3 資料，看不到的矛盾就不會阻止它產生規則。這些規則到了全域常常不成立——合併後的規則有 68.5% 全域 confidence 小於 1。

## 3. 規則生命週期

| 階段 | 本演算法中的對應 | 狀態 |
|---|---|---|
| Raw induced rules | LEM2 產生、尚未刪冗餘的 complex | 有 |
| Candidate rules | 無獨立的候選池 | **Not Applicable** |
| Filtered rules | 刪除冗餘 complex 之後 | 有（唯一的篩選） |
| Local client rules | 與 Filtered 相同 | 有 |
| Federated combined rules | UNION 去重 | 有 |
| Effective matched rules | 完整命中 | 有 |
| Final predictions | Standard Voting | 有 |

各階段的測試列比例（14 個資料集平均，%）：

| 分割 | 理論上限 | 原始 complex | 刪冗餘後 Local | UNION 後 | 決策一致 | 最後答對 |
|---|---|---|---|---|---|---|
| E1 Random permutation | 92.21 | 91.55 | 91.48 | 91.48 | 59.32 | 73.99 |
| E2 Stratified | 92.17 | 91.49 | 91.45 | 91.45 | 59.34 | 74.21 |
| E3 Dirichlet α=0.5 | 95.36 | 94.75 | 94.71 | 94.71 | 44.37 | 68.31 |
| E3 Dirichlet α=0.1 | 98.30 | 97.88 | 97.85 | 97.85 | 24.83 | 60.62 |
| E4 Unequal 60/30/10 | 94.58 | 93.64 | 93.60 | 93.60 | 58.20 | 73.55 |
| 負對照：跨 Client 有放回 | 92.48 | 91.69 | 91.63 | 91.63 | 60.62 | 73.43 |

![圖 5](figures/fig05_funnel.png)

從「理論上限」到「UNION 後」只流失不到 1 pp。最大的落差在 **Conflict**：random permutation 下有 32.2% 的列命中互相矛盾的規則。

## 4. 錯誤發生在哪些列

| 模型 | 資料 | 總錯誤 % | NoRule 列 | Conflict 列 | Single / Consensus 列 |
|---|---|---|---|---|---|
| CENTRAL | 14 個資料集平均 | 33.41 | 22.52 | 2.88 | 8.01 |
| FEDERATED | 14 個資料集平均 | 26.01 | 8.52 | 12.22 | 5.27 |
| CENTRAL | nursery | 2.17 | 1.69 | 0.26 | 0.23 |
| FEDERATED | nursery | 3.78 | 0.35 | 3.00 | 0.43 |

NoRule 算錯時，nursery 的 3.78% 錯誤中有 3.00 個百分點發生在 Conflict 列，只有 0.35 在 NoRule 列。各資料集見 `T32`。

**發生在 Conflict 列，不等於由 Conflict 造成。** 衝突的列可能本來就難。用同一批列比較 Centralized（NoRule 改猜多數類別）：

| 分割 | Conflict 列上 Federated 答對 % | 同一批列 Centralized 答對 % | Conflict 列對總差距的貢獻 (pp) | 95% CI | Holm p |
|---|---:|---:|---:|---:|---:|
| Random permutation | 66.3 | 69.9 | +0.54 | [−0.59, 1.80] | 0.63 |
| Dirichlet α=0.5 | 59.6 | 72.0 | −5.16 | [−9.08, −1.94] | 0.03 |
| Dirichlet α=0.1 | 54.6 | 74.1 | −13.06 | [−18.80, −7.55] | 0.002 |

- **Random permutation**：沒有證據顯示 Conflict 列拖累整體成績：對總差距的貢獻接近零。各資料集不加權平均時，這些列的答對率低 3.6 pp，但區間很寬（95% CI [−13.1, 3.1]，p = 0.90，7 勝 7 負），因此也不能說沒有損失。
- **Label skew**：Federated 落後 Centralized 的部分，幾乎全部發生在 Conflict 列。
- **nursery** 是例外：即使用 random permutation，Conflict 列上也是 83.8% 對 94.5%，貢獻 −1.98 pp。

這是事後分析（`T35`–`T37`、圖 12）。

![圖 12](figures/fig12_gap_by_row_type.png)

![圖 3](figures/fig03_case_types.png)

## 5. 方法的檢驗

- 「是否存在可用的確定規則」是精確判定，並以暴力枚舉核對；獨立審查者另外對 car、glass 的 seed 1 重算，結果一致。
- 歸因是在固定判定順序下的反事實判定；多重旗標保留在 `RAW_causes.csv.gz`。
- 逐筆稽核（284,970 列，只有列號，沒有原始特徵值）：`RAW_cases.csv.gz`。
