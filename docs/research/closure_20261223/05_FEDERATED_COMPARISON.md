# 05 Centralized、Local-only、Federated（RQ4）

**結論**
1. **Federated 明確優於 Local-only**：答對率 +7.79 pp，14 個資料集方向全部一致；NoRule 改猜多數類別後仍有 +3.73 pp（mushroom 只有 +0.02，實質上沒有差別）。Local-only 沒有做 E1 最佳化，因此「雙方都最佳化」的比較只涵蓋 Centralized。
2. **不能主張 Federated 優於 Centralized。** 基準比較為 +7.41 pp，主要是因為集中式 LEM2 拒答較多；NoRule 改猜多數類別後為 +2.28 pp（95% CI [0.58, 4.14]，Holm p 0.042，逐一剔除資料集後 p 最高 0.08）；兩邊都用 E1 後為 +0.13 pp（95% CI [−1.41, 1.91]，不顯著，但也不構成等效證明）。在 nursery 上 Federated 較差：基準比較 −1.61 pp，NoRule 改猜多數類別後 −1.68 pp，42 個 seeds 全部同向。
3. 合併規則的代價是 Conflict：由 Local 的 9.0% 升到 32.2%。

## 1. 整體結果（14 個資料集平均）

| 模型 | 分割 | NoRule % | Conflict % | 答對率 % | 答對率 %（NoRule 改猜多數類別） | 已作答答對率 % | Balanced Acc % | 規則數 |
|---|---|---|---|---|---|---|---|---|
| CENTRAL | NONE | 22.52 | 7.35 | 66.59 | 74.70 | 80.56 | 61.95 | 129 |
| FEDERATED | RANDOM_PERM | 8.52 | 32.16 | 73.99 | 76.98 | 78.54 | 65.83 | 168 |
| FEDERATED | STRATIFIED | 8.55 | 32.10 | 74.21 | 77.28 | 78.86 | 66.14 | 168 |
| FEDERATED | DIRICHLET_0.5 | 5.29 | 50.34 | 68.31 | 70.25 | 70.74 | 60.09 | 130 |
| FEDERATED | DIRICHLET_0.1 | 2.15 | 73.03 | 60.62 | 61.47 | 61.40 | 51.42 | 80 |
| FEDERATED | UNEQUAL | 6.40 | 35.40 | 73.55 | 75.91 | 76.79 | 64.57 | 165 |
| FEDERATED | OVERLAP_BOOT | 8.37 | 31.01 | 73.43 | 76.30 | 77.75 | 65.37 | 149 |
| LOCAL_MEAN | DIRICHLET_0.1 | 17.03 | 5.48 | 46.52 | 51.06 | 54.48 | 43.47 | 27 |
| LOCAL_MEAN | DIRICHLET_0.5 | 17.98 | 8.78 | 58.62 | 63.97 | 68.17 | 53.59 | 46 |
| LOCAL_MEAN | OVERLAP_BOOT | 19.21 | 9.39 | 65.99 | 72.97 | 77.29 | 59.26 | 57 |
| LOCAL_MEAN | RANDOM_PERM | 19.29 | 8.98 | 66.21 | 73.25 | 77.53 | 59.53 | 63 |
| LOCAL_MEAN | STRATIFIED | 19.29 | 9.18 | 66.35 | 73.35 | 77.76 | 59.75 | 63 |
| LOCAL_MEAN | UNEQUAL | 19.66 | 9.52 | 64.67 | 72.01 | 76.38 | 57.93 | 60 |

Local-only 為 3 個 Client 的平均，每個 Client 只有 1/3 訓練資料；逐 Client 結果在 `RAW_models.csv.gz`。

![圖 7](figures/fig07_models.png)

## 2. 配對比較

| 分割 | 比較 | 指標 | 差 (pp) | 95% CI | Holm p |
|---|---|---|---|---|---|
| RANDOM_PERM | FEDERATED - LOCAL_MEAN | NoRule | -10.77 | [-14.84, -6.75] | <0.001 |
| RANDOM_PERM | FEDERATED - CENTRAL | NoRule | -14.00 | [-21.33, -7.29] | 0.001 |
| RANDOM_PERM | FEDERATED - LOCAL_MEAN | Conflict | +23.18 | [14.92, 31.58] | <0.001 |
| RANDOM_PERM | FEDERATED - CENTRAL | Conflict | +24.81 | [16.26, 33.73] | <0.001 |
| RANDOM_PERM | FEDERATED - LOCAL_MEAN | 答對率 | +7.79 | [4.92, 10.86] | 0.002 |
| RANDOM_PERM | FEDERATED - CENTRAL | 答對率 | +7.41 | [3.53, 11.61] | 0.011 |
| RANDOM_PERM | FEDERATED - LOCAL_MEAN | Balanced Acc | +6.31 | [4.13, 8.59] | <0.001 |
| RANDOM_PERM | FEDERATED - CENTRAL | Balanced Acc | +3.88 | [0.20, 7.43] | 0.091 |
| RANDOM_PERM | FEDERATED - LOCAL_MEAN | 已作答答對率 | +1.02 | [0.05, 2.10] | 0.078 |
| RANDOM_PERM | FEDERATED - CENTRAL | 已作答答對率 | -2.02 | [-3.31, -0.83] | 0.013 |
| RANDOM_PERM | FEDERATED - LOCAL_MEAN | 答對率（NoRule 改猜多數類別） | +3.73 | [2.35, 5.41] | <0.001 |
| RANDOM_PERM | FEDERATED - CENTRAL | 答對率（NoRule 改猜多數類別） | +2.28 | [0.58, 4.14] | 0.042 |
| DIRICHLET_0.5 | FEDERATED - LOCAL_MEAN | NoRule | -12.69 | [-16.67, -8.81] | <0.001 |
| DIRICHLET_0.5 | FEDERATED - CENTRAL | NoRule | -17.23 | [-26.72, -8.56] | 0.001 |
| DIRICHLET_0.5 | FEDERATED - LOCAL_MEAN | Conflict | +41.56 | [32.28, 50.62] | <0.001 |
| DIRICHLET_0.5 | FEDERATED - CENTRAL | Conflict | +43.00 | [33.95, 51.66] | <0.001 |
| DIRICHLET_0.5 | FEDERATED - LOCAL_MEAN | 答對率 | +9.69 | [6.69, 12.68] | <0.001 |
| DIRICHLET_0.5 | FEDERATED - CENTRAL | 答對率 | +1.72 | [-4.75, 7.94] | 1.000 |
| DIRICHLET_0.5 | FEDERATED - LOCAL_MEAN | Balanced Acc | +6.50 | [3.93, 9.03] | 0.001 |
| DIRICHLET_0.5 | FEDERATED - CENTRAL | Balanced Acc | -1.86 | [-8.25, 3.96] | 0.855 |
| DIRICHLET_0.5 | FEDERATED - LOCAL_MEAN | 已作答答對率 | +2.57 | [0.68, 4.46] | 0.030 |
| DIRICHLET_0.5 | FEDERATED - CENTRAL | 已作答答對率 | -9.81 | [-13.03, -6.75] | <0.001 |
| DIRICHLET_0.5 | FEDERATED - LOCAL_MEAN | 答對率（NoRule 改猜多數類別） | +6.28 | [4.10, 8.44] | <0.001 |
| DIRICHLET_0.5 | FEDERATED - CENTRAL | 答對率（NoRule 改猜多數類別） | -4.45 | [-8.56, -0.88] | 0.055 |

「已作答答對率」上 Centralized 較高（Federated −2.02 pp），但兩者回答的列不同。只看**兩邊都有作答**的列，差距是 −0.57 pp（80.03% 對 80.60%，p = 0.54），所以不能說集中式的規則普遍較可靠（`T37`）。α=0.5 時在共同作答列上仍差 −7.62 pp（Holm p 0.002）。

## 3. 兩邊都最佳化後

| 分割 | 指標 | Fed E1 | Central E1 | 差 (pp) | 95% CI | Holm p |
|---|---|---|---|---|---|---|
| RANDOM_PERM | NoRule | 9.40 | 12.61 | -3.21 | [-8.46, 0.36] | 0.311 |
| RANDOM_PERM | Conflict | 23.38 | 14.86 | +8.53 | [4.19, 13.66] | <0.001 |
| RANDOM_PERM | 答對率 | 77.29 | 77.16 | +0.13 | [-1.41, 1.91] | 0.903 |
| RANDOM_PERM | Balanced Acc | 66.65 | 68.57 | -1.92 | [-4.50, 0.09] | 0.119 |
| DIRICHLET_0.5 | NoRule | 13.50 | 12.61 | +0.89 | [-3.44, 4.44] | 0.221 |
| DIRICHLET_0.5 | Conflict | 20.41 | 14.86 | +5.56 | [1.16, 9.93] | 0.042 |
| DIRICHLET_0.5 | 答對率 | 75.73 | 77.16 | -1.43 | [-3.10, 0.01] | 0.091 |
| DIRICHLET_0.5 | Balanced Acc | 64.89 | 68.57 | -3.69 | [-7.07, -1.36] | <0.001 |

## 4. 規則來源與各 Client 的貢獻（random permutation）

| 合併的 Client 數 | NoRule % | Conflict % | 答對率 % | 規則數 |
|---|---|---|---|---|
| 1 | 19.29 | 8.98 | 66.21 | 63 |
| 2 | 10.91 | 22.75 | 72.12 | 117 |
| 3 | 8.52 | 32.16 | 73.99 | 168 |

- 87.4% 的全域規則只來自 1 個 Client；3 個 Client 都有的規則占 7.4%，其全域 confidence 為 1（必然：三個 Client 都確定，合併後也確定）。
- 7.2% 的測試列只被單一 Client 的規則命中，這是真正互補的部分，答對率 67.3%。
- 拿掉任一 Client，Coverage 平均少 2.4 pp、答對率少 1.9 pp，Conflict 少 9.4 pp（`T24` leave-one-out）。第 3 個 Client 帶來的主要是衝突。

## 5. 成本

| 分割 | 規則數 | 上傳規則 (KB) | 計數回合 (KB) |
|---|---|---|---|
| E1 Random permutation | 168 | 17.64 | 54.89 |
| E2 Stratified | 168 | 17.69 | 55.05 |
| E3 Dirichlet α=0.5 | 130 | 11.86 | 40.19 |
| E3 Dirichlet α=0.1 | 80 | 6.51 | 23.14 |
| E4 Unequal 60/30/10 | 165 | 16.73 | 53.91 |
| 負對照：跨 Client 有放回 | 149 | 15.78 | 48.51 |

訊息量以 JSON 估算，未計網路協定與加密。計數回合是 server 為了取得全域 support 所需的一次往返。估算不含分箱邊界、類別總數與 E1 的驗證回合；完整清單見 `11` 第 4 節。聯邦過程是在單機上模擬。**本研究沒有實作隱私保護；規則本身仍可能洩漏資訊。**

![圖 10](figures/fig10_scaling.png)

Bitset 引擎與 canonical LEM2 在全部比較點上規則逐條相同；nursery 4,000 列時快約 12 倍，krkp 3,196 列時快約 33 倍。
