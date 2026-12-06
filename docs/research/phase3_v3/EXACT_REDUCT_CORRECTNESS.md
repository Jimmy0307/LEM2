# Exact Reduct 與各項最佳化的等價性說明（Phase 3 V3, A5）

記號：U 為物件集合（n = |U|），C 為條件屬性（k = |C|），d 為決策。對 A ⊆ C，IND(A) 是 A 上取值完全相同的等價類。
POS_A = |{x ∈ U : x 所在的 IND(A) 類在 d 上純}|。凍結實作是 `groupby(A, dropna=False)[d].nunique() == 1`，所以 NaN 也算一個值。
POS_∅ = n（若 U 只有一種決策），否則為 0。

凍結定義（`roughset.reduct.select_minimum_reduct`）：
- s* = min{|A| : POS_A = POS_C}；
- candidates = {A : |A| = s*, POS_A = POS_C}，A = ∅ 是合法的；
- selected = `sorted({tuple(sorted(A))})[0]`。

## 1. 壓縮決策表（compressed decision table）

**構造**
1. 每個條件欄用 `pd.factorize(use_na_sentinel=False)` 編成整數，NaN 成為獨立的 code，與 `dropna=False` 一致。決策 y 也同樣編碼。
2. 以 mixed-radix 組合 code，溢位時退回 factorize；完全相同的條件向量合併成一個 pattern p，帶 (count_p, ymin_p, ymax_p)。

**命題 1**：對任意 A ⊆ C，以 pattern 計算的 POS_A 等於以物件計算的 POS_A。

*證明*：
- 同一 pattern 的物件在 C 上取值相同，所以在任意 A ⊆ C 上也相同。因此每個 IND(A) 類都是若干 pattern 的聯集，物件數等於 Σcount_p。
- 一個類在 d 上純 ⇔ 其中所有物件的決策相同 ⇔ min_p ymin_p = max_p ymax_p。整數編碼是雙射，所以相等關係不變。
- 因此兩邊加總的是同一組類，得到同一個整數。∎

**保持的性質**（`verify_compression`；`tests/test_phase3_v3_exact.py` 對 25 個隨機種子 × 多種形態檢驗）：
- 物件數：Σcount = n。
- 決策分布：各決策的 Σcount 相同。
- 矛盾等價類：ymin < ymax 的 pattern 數，等於凍結 groupby(C) 中 nunique > 1 的類數。
- POS_C：壓縮前後相同。
- 每個 pattern 的大小。

## 2. Core pruning 不會排除任何合法的最小約簡

core = {a ∈ C : POS_{C∖{a}} < POS_C}。

**引理（單調性）**：A ⊆ B ⇒ POS_A ≤ POS_B。B 的等價類細分 A 的等價類，純類的子集仍是純的，所以 A 的正域物件都在 B 的正域內。

**命題 2**：每個 candidate 都包含 core。

*證明*：
- 若某個 A 不含 a ∈ core，則 A ⊆ C∖{a}，所以 POS_A ≤ POS_{C∖{a}} < POS_C，A 不是 candidate。
- 因此只要依大小遞增列舉 core 的超集，就能得到與完整列舉相同的 s* 和相同的 candidate 集合。∎

**selection 與 tie-break**：candidate 先轉成 `tuple(sorted(·))` 去重，再取 `sorted(...)[0]`。這個結果與列舉順序無關，所以 core 放在前面的列舉順序不影響選擇；`candidate_count` 與 `candidate_reducts` 也相同。

**邊界情況**（全部有單元測試）：
- 空約簡：決策為常數，s* = 0，候選為 (∅,)。
- 無 core：每個屬性都重複一份，此時退化為完整列舉。
- 多個等價約簡：6 份相同的欄位得到 6 個 candidates。
- 全部是 core（k = 12）：只評估 1 個子集，凍結實作要評估 4,096 個。
- 不一致表、重複物件、NaN、高基數、int/float/str dtype、欄位順序打亂。

## 3. Prefix 群組碼重用
partition 與屬性順序無關（IND(A) 只取決於集合 A）。因此依 core + extra 的固定順序，把前綴的 group code 留在深度 ≤ |A| 的堆疊中重用；每加入一個屬性只做一次 combine 加 dense。結果是同一個 partition，POS 值也相同。

## 4. 迭代式 greedy POS（`greedy_pos_iter`）
- 演算法、比較順序與平手規則都照抄凍結的 `roughset.reduct_fast.greedy_pos`。只把 partition cache 的遞迴（取最長 cached prefix 後遞迴）改成迴圈，插入順序也相同。
- cache 上限只影響是否命中，不影響 partition 的值。所以 cache = 4096 / 7 / 1 時，selected、positive_region、full_positive_region 和 positive_region_queries 全部相同；cache = 4096 時連 cache 內容都相同（30 seeds × 3 caps）。
- 900、1,200、2,000 個屬性時，凍結版在 ≥ ~1000 個屬性時拋出 RecursionError，迭代版可以完成；900 個屬性時兩者結果相同。

## 5. Bitset support policy
三個 support 類 policy 使用「匹配規則覆蓋的訓練物件聯集大小」。凍結版用 dense 乘積計算聯集，V3 則把每個 class k 的覆蓋集合壓成 uint64 bitset，以 OR 加 popcount 求 |∪|。兩者是同一個整數，所以每列的 support 值、argmax、平手處理都相同。這部分直接沿用凍結版的 `_resolve_support_chunked` 程式碼，只替換 total 的計算。

memo 以 (k, 匹配規則 pattern) 為鍵，限於單一 RuleContext 內；上限只影響命中，不影響數值。測試：bitset 聯集對 dense 乘積；三種 opt 組合的 `resolve_policies` 結果等於 `resolve_scalable`。

## 6. 單次 dedup 與 B2 重用
- policy 的預測只取決於匹配矩陣 M 的那一列（加上 RuleContext）。相同的列給出相同的預測，所以先對 M 做一次 `packbits` + `np.unique`，再讓六個 policy 共用，結果與每個 policy 各自 dedup（凍結 `resolve_scalable`）相同。區塊大小 1000 不變。
- `variant_matrix` 對某些 variant 會回傳 M 本身（同一個物件）。這時 B2 的所有輸出（rows、state、candidates、predictions）都是同一個函數作用在同一個輸入上，直接複製，只改 `rule_variant` 標籤。

## 7. 離散化重用（BudgetDisc）
- EW3 的切點等於「各 client min/max 聯集」上的 linspace。FED_IID 的 clients 是 train 的列劃分，其 min/max 聯集等於 train 的 min/max，所以切點相同。
- `apply_cuts` 是逐列運算，client 子表就等於離散化後 train 的對應列（以 `__row_id__` 對齊，index 還原為原 client index）。
- 這只用在 CENTRALIZED 與 FED_IID 這兩種 layout；F3 / F4 一律自行擬合，確保獨立計算（決策 Q8）。

## 8. F1 相容 global reduct
`reduct_input_key` 是對（排序後欄名、dtype、排序後值的拼寫、rank 編碼矩陣的唯一列與計數）取 SHA-256，**和列的順序無關**。

精確最小約簡只取決於 multiset {(條件向量, 決策)}。依命題 1，它只取決於 pattern 表；值的拼寫與 dtype 都包含在鍵中，所以 selection 的字典序也被固定。因此鍵相同 ⇒ 約簡相同。鍵不同時照常計算（`global_reduct_source = COMPUTED`）。

## 9. Cache 鍵的完整性
| Cache | 鍵 | 範圍 |
|---|---|---|
| reduct / global reduct 重用 | `reduct_input_key`（完整內容） | 單一 budget |
| PosOracle prefix 堆疊 | 屬性 tuple 前綴 | 單一約簡搜尋 |
| greedy partition cache | 屬性 tuple | 單一 greedy 呼叫，byte budget |
| bitset memo | (class k, 匹配 pattern) | 單一 RuleContext |
| rule table 字串欄 | (frame id, 欄名)，frame 在快取存活期間不變 | 單一 rule_table 呼叫 |
| BudgetDisc | (layout, budget features) | 單一 budget |

沒有跨 budget、跨 seed 或跨 dataset 的 cache，也沒有近似或抽樣。

## 10. 實測證據
- `tests/test_phase3_v3_exact.py`：423 個 oracle 測試。
- V2/V3 端到端逐欄比對：532 個 budget checkpoint、59,344 個欄位、0 差異。
- 逐項最佳化 ablation：每個設定對 V3 all-on 逐欄完全相同，見 `OPTIMIZATION_ABLATION.csv`。
