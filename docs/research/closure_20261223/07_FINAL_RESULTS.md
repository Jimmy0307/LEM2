# 07 主要結果

所有數字為 14 個公開資料集、42 seeds、3 個 Client 的平均；NoRule 一律算錯。pp = 百分點。

## 對五個研究問題的回答

| RQ | 回答 | 主要證據 |
|---|---|---|
| RQ1 分割方法是否影響結果？ | Random permutation 與原本的 stratified 平均而言等效（NoRule）；label skew 才有大影響 | NoRule 差 −0.03 pp（等效）；α=0.1 時 Conflict 高 40.9 pp |
| RQ2 NoRule 從哪裡來？ | 不是聯邦合併（聯集的定義性質）。4 個資料集來自離散化後互相矛盾的訓練資料；9 個是有可命中的確定規則但 LEM2 沒選入（不保證正確，其中 3 個筆數不到 10） | 12,169 筆逐列歸因 |
| RQ3 能否提高有效 Coverage？ | 分布相近時，未能證明有策略勝過「NoRule 猜多數類別」；label skew 下有改善 | +0.31 pp（不顯著）；α=0.5 時 +5.48 pp（探索性） |
| RQ4 有沒有協作增益？ | 對 Local-only 有；對 Centralized 沒有可靠的優勢 | 對 Local-only +7.79 pp，NoRule 改猜多數類別後 +3.73 pp（皆 14/14 同向）。對 Centralized 依序為 +7.41、+2.28（p 0.042），兩邊最佳化後 +0.13 pp（不顯著）；nursery 的基準比較為 −1.61 pp（基準比較） |
| RQ5 是否穩定？ | 對 Local-only 的優勢穩定；策略效果集中在少數資料集 | 逐一剔除資料集後仍為 +6.91 至 +8.38 pp |

## 五項最重要的發現

1. **多數錯誤發生在 Conflict 列，但只有在 label skew 下，Conflict 才是 Federated 落後的原因所在。** 14 個資料集中有 11 個的 Conflict 列錯誤多於 NoRule 列（描述性，p = 0.068）。Random permutation 下，Conflict 列對總差距的貢獻接近零（+0.54 pp，不顯著）；α=0.5、0.1 時貢獻 −5.16、−13.06 pp，幾乎是全部差距（圖 12）。nursery 則在 random permutation 下就有 −1.98 pp。
2. **合併以 Conflict 換取 Coverage。** NoRule：Centralized 22.5%、Local 19.3%、Federated 8.5%；Conflict：7.3%、9.0%、32.2%。相對於 Local，方向是聯集的必然結果，只有幅度以及與 Centralized 的比較是實證發現。
3. **換成 random permutation 是正確的設計，但不會改善成績。**
4. **「提高 Coverage」很容易是假象。** Partial matching 讓作答率到 100%，但救回的每一列內部規則都互相矛盾，成績與猜多數類別相同。
5. **Federated 看似勝過 Centralized，主要是拒答較少。** 只看兩邊都作答的列，兩者相近（80.0% 對 80.6%，p = 0.54）。

**限制**：資料集為立意抽樣，pilot 與正式實驗使用相同的資料集；圖 12 的分析與 α=0.5 的策略比較都是事後或探索性的。完整審查見 [11](11_ACADEMIC_REVIEW.md)。

## Table 1　主要模型

| 模型 | NoRule % | Conflict % | 答對率 % | NoRule 改猜多數類別後 % | Balanced Acc % |
|---|---:|---:|---:|---:|---:|
| Centralized | 22.52 | 7.35 | 66.59 | 74.70 | 61.95 |
| Local-only 平均（random permutation） | 19.29 | 8.98 | 66.21 | 73.25 | 59.53 |
| Federated，random permutation | 8.52 | 32.16 | 73.99 | 76.98 | 65.83 |
| Federated，Dirichlet α=0.5 | 5.29 | 50.34 | 68.31 | 70.25 | 60.09 |
| Federated，Dirichlet α=0.1 | 2.15 | 73.03 | 60.62 | 61.47 | 51.42 |

## Table 2　nursery（教授指定的資料集）

| 模型 | NoRule % | Conflict % | 答對率 % |
|---|---:|---:|---:|
| Centralized | 1.69 | 2.26 | 97.83 |
| Federated，random permutation | 0.35 | 18.57 | 96.22 |

與 12/21 的 nursery 結果（NoRule 0.35%、Conflict 18.98%）相近但不逐一相同，因為這裡先切 80/20 再分 Client。教授版流程另以回歸測試核對，84/84 的規則數與命中組成相同。投票後的答對率另由 [global model 報告](meeting/0_GLOBAL_MODEL_REPORT.md) 核對，42/42 相同。兩者的票數算法不同：本表由所有 Client 計票，教授版只由產生規則的 Client 計票。

## 圖表索引

| 圖 | 內容 | 表 |
|---|---|---|
| [1](figures/fig01_architecture.png) | 研究架構 | — |
| [2](figures/fig02_partition.png) | 分割方法比較 | T01–T05 |
| [3](figures/fig03_case_types.png) | Single / Consensus / Conflict / NoRule | T01、T21 |
| [4](figures/fig04_norule_causes.png) | NoRule 歸因 | T06、T07、T31 |
| [5](figures/fig05_funnel.png) | 規則生成到有效決策 | T08 |
| [6](figures/fig06_tradeoff.png) | Coverage、Accuracy、Conflict 取捨 | T11、T16 |
| [7](figures/fig07_models.png) | 三種模型比較 | T17–T21 |
| [8](figures/fig08_seed_robustness.png) | seed 穩定性與區間 | T14、T18 |
| [9](figures/fig09_complexity.png) | 規則複雜度與 Coverage | T11 |
| [10](figures/fig10_scaling.png) | 時間、記憶體、擴展性 | SCALING、T29 |
| [11](figures/fig11_learning_curve.png) | 訓練量與 NoRule | T09 |
| [12](figures/fig12_gap_by_row_type.png) | 與 Centralized 的差距發生在哪些列（事後分析） | T35–T37 |

每張圖都有 SVG 與 PNG。全部表格另存於 `data/ALL_TABLES.xlsx`。
