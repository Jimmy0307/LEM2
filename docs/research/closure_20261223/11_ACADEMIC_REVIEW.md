# 11 學術審查（Academic Red-Team Review）

## 判定：`有條件成立`

計算、分割與計分沒有發現錯誤。但有 **1 項 Critical 的解釋錯誤**，影響先前的首要結論，已更正。另有 9 項 Major、7 項 Minor。

做法：一位獨立的 AI 審查代理從頭質疑既有結論；另外對基準模型做一次針對性重算（`academic_audit.py`，14 資料集 × 42 seeds × 3 種分割）。重算的分數與正式執行逐一相符。沒有重跑 1,260 組實驗，也沒有修改 LEM2 核心。這不等於人類同儕審查。

> 本文件的新分析都是看過結果後才做的（事後分析），適合用來更正解釋與形成假說，不能當成確認性證據。

## 1. Critical

### C1　把「錯誤發生在 Conflict 列」寫成「錯誤由 Conflict 造成」

先前的說法「多數錯誤來自 Conflict」只計算了 Conflict 列上有多少錯誤，沒有對照。衝突的列可能本來就難，沒有衝突也會答錯。

**檢驗**：在同一批列上，比較 Centralized（NoRule 改猜多數類別）。數字是各類列對「Federated − Centralized」總差距的貢獻。

| 分割 | 總差距 (pp) | Conflict 列 | 95% CI | Holm p | Single／Consensus 列 |
|---|---:|---:|---:|---:|---:|
| Random permutation | +2.28 | **+0.54** | [−0.59, 1.80] | 0.63 | +1.84 |
| Dirichlet α=0.5 | −4.45 | **−5.16** | [−9.08, −1.94] | 0.03 | +0.74 |
| Dirichlet α=0.1 | −13.23 | **−13.06** | [−18.80, −7.55] | 0.002 | −0.16 |

![圖 12](figures/fig12_gap_by_row_type.png)

**更正後的結論**
- Random permutation 下，沒有證據顯示 Conflict 讓 Federated 整體落後，但也不能證明沒有損失（Conflict 列答對率 66.3% 對 69.9%，95% CI [−13.1, 3.1]）。那些列本來就較難：random forest 在上面也只有 75.0%，全體列則為 80.3%。
- Label skew 下，Federated 的落後幾乎全部發生在 Conflict 列。
- nursery 是 random permutation 下的例外：Conflict 列上 83.8% 對 94.5%，貢獻 −1.98 pp。

**處理**：修正 `03`、`07`、`08`、`09`；新增 `T35`–`T37`、圖 12。

## 2. Major

| # | 問題 | 查核結果 | 處理 |
|---|---|---|---|
| M1 | 「Centralized 的規則較可靠」比較了不同的列 | 兩邊都作答的列：80.0% 對 80.6%，p = 0.54。原本的 78.5% 對 80.6% 是因為 Centralized 跳過較多列 | 更正 `05`、`07` |
| M2 | 對 Centralized 的結果沒有完整揭露 | NoRule 改猜多數類別後 +2.28 pp（CI [0.58, 4.14]，Holm p 0.042；在 T35 的檢定家族中為 0.10）。nursery 在基準與改猜多數類別後分別為 −1.61、−1.68 pp，42 個 seeds 同向 | 更正 `05`、`07`、`08` |
| M3 | 把 UNION 的數學性質列為發現 | 「合併不造成 NoRule」「Coverage 不低於任一 Client」依定義必然成立 | 改稱定義性質；見 `12` |
| M4 | 沒有完整列出跨 Client 傳遞的資訊 | 見第 4 節 | 補列 |
| M5 | 「雙方都最佳化」不含 Local-only | E1 只用於 Federated 與 Centralized。審查者的小型檢查（11 資料集 × 3 seeds）為 Federated 高約 4.6 pp，僅供參考 | 揭露；不據此主張 |
| M6 | 「可用規則沒被選入」說得太滿 | 未選入的規則中，support 最高者只有 40% 答對；krkp、wdbc、voting 的 NoRule 不到 10 筆 | 更正 `03`、`07` |
| M7 | 「切割方法不是問題」與 label skew 結果矛盾 | 只在 random permutation 與 stratified 之間成立 | 更正 `09` |
| M8 | 等效只對平均值成立 | cmc、glass、yeast、vehicle 的 90% 區間超出 ±2 pp；其餘 10 個的 NoRule 本來就 ≤1.3% | 更正 `02`、`08`；新增 `T38` |
| M9 | 「11/14 個資料集以 Conflict 為主」被當成檢定結果 | Wilcoxon p = 0.068，不顯著。mushroom 的 0.02 對 0.00 也算進 11 個 | 改稱描述性 |

## 3. Minor

1. Partial matching「每一列都矛盾」與門檻設定有關，不是普遍性質。已註明。
2. 「沒有策略勝過」改為「未能證明勝過」（E1 的 CI 為 [−0.78, 1.82]）。
3. BINS_2／BINS_5 只有 7 個資料集，Holm 校正後最小可能的 p 就有 0.109，不可能顯著。
4. 14/14 同向包含 mushroom 的 +0.02 pp，實質上沒有差別。
5. Holm 只在每張表、每個指標內校正，沒有跨表校正。`06` 已揭露。
6. 內層驗證的分箱邊界用了全部訓練資料的特徵值（不含標籤，也不含測試資料）。影響應很小，但不是完全巢狀。
7. 補上「永遠猜多數類別」的對照：Federated 73.99% 對 49.13%。**cmc（38.4 對 42.5）與 yeast（15.1 對 30.4）輸給它**，因為 NoRule 算錯。

## 4. 逐題回答八項審查重點

| 重點 | 結論 |
|---|---|
| 1. Conflict 與 Conflict 相關錯誤 | 先前沒有區分清楚（C1），已更正 |
| 2. 分母是否一致 | NoRule、Conflict、答對率都以全部測試列為分母。只有「已作答答對率」以作答列為分母，跨模型比較時須改用共同作答列（M1） |
| 3. 比較基準是否公平 | 測試集、分箱、核心與計分相同。Local-only 只有約 1/3 的資料，且未做 E1（M5），差距包含資料量效果 |
| 4. Leakage、選模、窺探 | 沒有測試標籤外洩；參數由內層驗證選出。**資料窺探風險存在**：同一批資料集用於較早的研究階段、pilot 與正式實驗 |
| 5. 統計推論 | 以資料集為單位（n = 14）是正確的，沒有把 seeds 當成獨立樣本。資料集為立意抽樣，不能推論到所有資料 |
| 6. IID、Bootstrap、random permutation | 概念與實作一致。原本所稱的「IID」其實是無放回的分層切割 |
| 7. 全域 confidence 是否符合資料所有權 | **可以只靠彙總計數取得**：1,764 個設定中，各 Client 的整數計數相加都與集中計算完全相同。但沒有隱私保證，見下表 |
| 8. 合併是否只是 UNION | 是。UNION 加上去除完全相同的規則，不是新演算法 |

### 跨 Client 傳遞的資訊

| 步驟 | 傳遞內容 | 風險 |
|---|---|---|
| 共用分箱 | 每個連續特徵的最小與最大值 | 極值可能就是某個人的真實數值 |
| 規則上傳 | 條件與決策 | support 為 1 的規則等於描述單一個案的部分特徵 |
| 計數回合 | 每條規則的命中數與答對數 | 小計數可能洩漏個案 |
| 預設類別、同票 | 各類別筆數 | 洩漏類別分布 |
| 策略選擇（E1、E2） | 96 組設定在各 Client 驗證集的彙總分數 | 未計入 `05` 的通訊成本 |

本研究在單機上模擬聯邦，沒有實作 secure aggregation 或 differential privacy。可以說「不需傳送資料列」，**不可以說「保護隱私」**。

## 5. 重現

```bash
D=docs/research/closure_20261223
python -m experiments.closure_20261223.academic_audit --data $D/data --workers 6            # 約 3 分鐘，需要原始資料
python -m experiments.closure_20261223.academic_tables --data $D/data --out $D/figures      # 只需 RAW CSV
```
