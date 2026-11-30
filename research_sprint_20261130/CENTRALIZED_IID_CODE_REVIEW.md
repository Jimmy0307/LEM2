# Centralized / Fed IID Code Review

審查工作樹：research/centralized-iid-feature-conflict-20261130，base SHA 21ce17d5f35b69c0d99262d41276892a32d66d89，修正程式 commit 272c94aaa721111ac0bec0918f5bf2ca45c7ec3e。另確認執行中來源：#4 d24d1cc6b23106b7218c1516352e9639dc2c05a5、60/20/20 21ce17d5f35b69c0d99262d41276892a32d66d89。

## 審查結果

| # | 項目 | 結果 | 證據與限制 |
|---|---|---|---|
| 1 | Centralized / Fed IID 共用 Train/Validation/Test IDs | 程式 PASS | fedrs.experiment.nested_split 一次建立固定 __row_id__ 並分割三組；full_scale 同次呼叫以不同 scenario 訓練。Protocol comparison 使用同一 outer test；60/20/20 以 assert_same_test_rows 驗證 outer test 與原 split 相同。既有彙總 CSV 沒保留逐列 ID hash，故該舊彙總的逐列配對仍未獨立重驗。 |
| 2 | IID partitions 互斥且聯集等於完整訓練集 | 程式與合成檢查 PASS | roughset.federated.stratified_client_partition 依 class shuffle 後分派；B02 對實際 partition 呼叫驗證 disjoint、union 和 row IDs。舊 checkpoint 沒保留 client row IDs，無法倒查歷史每個 run。 |
| 3 | 重複、遺失、錯誤 indexing | 未見缺陷 | split 起點 reset index，另存 __row_id__；client partition 使用索引列並 reset client index。B02 驗證 synthetic rows 一次且只一次。 |
| 4 | IID 是否為隨機分配、少數類行為 | 已確認 stratified round-robin | 每個 class 先用固定 RNG shuffle，再依 i % n_clients 分派；每類各 client 數量差不超過 1。每類的餘數總是先給前幾個 client；少數類少於 client 數時，尾端 client 會缺該類。它是分層均衡分配，不是無條件的全列隨機 IID。 |
| 5 | Client 大小、class proportions、實際 Label Skew | 程式行為已知；歷史實際分布未驗證 | IID_PARTITION_AUDIT.csv 對 8/4/2 三類合成資料輸出逐 client 數量與比例，得到 6/5/3 rows；既有 full-scale timing 沒匯出每個 client 的 class counts 或 row membership。 |
| 6 | Centralized / IID cut points | 等寬離散化合成檢查 PASS | fedrs.fit_model 只從 training clients fitting；等寬切點使用 client 合併後的 Min/Max。相同訓練列的一 client 與三 client 切點及轉換值一致。 |
| 7 | Preprocessing 是否只看 Training | 程式 PASS | Cut model 從 raw_clients 擬合；dev/validation/test 僅套用該 cut model。80/20 arm 的 train 是 outer 80%；64/16/20 用 dev；60/20/20 用 train 60%。 |
| 8 | 集中式與每 client Reduct | 機制確認不同，全面逐 run 對照未完成 | select_minimum_reduct 是整數 POS 比較的 exact minimum-cardinality search；Fed induction 對各 client 分別計算。多 client reducer 集合可與 global reducer 不同。舊 full-scale checkpoint 未保留全部 reduct；已有 Layer2 pilot 有部分 per-client feature counts。 |
| 9 | Rule Count/Length/Support/Confidence | Count/Length/Support 定義可追溯；Confidence 未計算 | Union rule key 是排序後 antecedent 加 decision；support matrix 計 antecedent 與 decision 同時成立的 pooled training rows。fedrs 匯出 mean length（另有 nonempty length）。這些實驗路徑沒有 rule confidence 欄位，不能補報為已測量值。 |
| 10 | UNION / Dedup | 程式 PASS；FIRST_MATCH 保留順序 | 相同 rule key 只保留首份，producer provenance 收集全部 client；同 antecedent、不同 decision 不會被 dedup。 |
| 11 | Global support matrix | 程式 PASS | pooled context 由已離散化 training clients 串接而成；每條 rule 的 support 是全體 pooled training rows 的 antecedent-and-decision match。 |
| 12 | Default Class tie/type | 找到且修正 | 集中式 value_counts().idxmax() 與 federated Counter.most_common(1) 原本依 row/client 插入順序決定 tie；兩條路徑也都把 numeric labels 轉成字串。B04 failing regression tests 分別重現 tie-order 差異與 numeric label coercion。隔離分支改用 type name 和 repr 作 deterministic tie-break，集中式與 federated 均保留原始 label type。舊 checkpoint 與 frozen baseline 未重寫。 |
| 13 | FIRST_MATCH 與 client arrival order | FIRST_MATCH 預期敏感；其餘五 policy invariance PASS | UNION 保留 client/rule arrival order。B06 對三個 client 六種排列驗證：FIRST_MATCH 可改變；其他五 policy predictions 相同。 |
| 14 | Reference / vectorized / scalable prediction | 合成 parity PASS | B05 逐筆比較 reference predict_with_policy、resolve、resolve_scalable，六個 policy 全部一致。舊 tests/test_fedrs_parity.py 也覆蓋原 pipeline 案例，但本 sprint 沒重跑大型 Covertype case。 |
| 15 | Conflict / NoRule / Coverage / Accuracy 分母 | 程式定義可核對 | candidate_profile 以不同候選 decision 數定 single/conflict/no-hit；整體 conflict 除 Test，conditional conflict 除 Covered；coverage 是 Covered/Test。零分母標 NOT_APPLICABLE。Candidate coverage（truth 在 candidates）不同於 rule coverage。 |
| 16 | Timeout 是否改變比較樣本組成 | 程式配對設計 PASS；舊聚合限制 | 同一 dataset/seed 情境共用相同 split；60/20/20 明確驗證 test row IDs。舊比較表標 COMMON_PAIRED，但只留 aggregate counts，不含逐列 hash 或 timeout run 清單，不能由該 CSV 單獨證明全部 pair 的 row-set identity。 |

## 目前可支持的差異來源

一 client 與 centralized 的等價檢查通過，表示此程式路徑的主要差異在多 client 分解後各自計算 Reduct/LEM2、再 UNION 和 prediction，而不是 Centralized 專用另一套 discretizer。相同 train rows 下，等寬 cut points 相同；但 local POS、local reduct、local rules 與 pooled rules 可以不同。這只指出可檢驗的機制，不代表預設 Fed IID 優於或劣於 centralized。

舊 181-dataset common-paired aggregate 的六個 policy 均值中，Fed IID Accuracy 高 1.47–2.29 pp；同一 aggregate 顯示 Fed IID coverage 較高、NoRule 較低、rule count 與 conflict rate 較高。舊匯總缺 split/seed/head/row-hash 欄位，故此數值是歷史方向性證據，尚不能單獨當作完整可重現的逐 run 因果分解。

## 未完成項目

- 以 full-scale 原始 checkpoints 重建每 client row IDs、class proportions、Reduct 與 rule diagnostics。
- 用 row-ID hash 重驗歷史跨情境配對及 timeout 排除規則。
- 全量 R0/R1/R2 及完整 feature ladder；高維工作必須等 active #4 / 60/20/20 資源允許後先評估。
- Rule confidence 指標尚未定義，不能從 support 或 accuracy 代替。
