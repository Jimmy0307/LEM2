# Computation DAG（V3 一個 budget 內的計算圖與重用邊）

```
scheduler (job = task ∩ {ordering} ∩ {budget})
 └─ runner: load_cached(dataset)                        [每個 job 一次；frame 不複製]
     └─ make_layout(seed, protocol)                     [train/val/test + IID clients, 凍結]
         └─ order_features(ordering)                    [MI_TRAIN 只讀 protocol 的訓練標籤]
             └─ budget k: _budget_layout (切欄, NOISE 先切欄再加噪)
                 ├─ BudgetDisc  (EW3 fit 一次於 train → apply train/val/test)   ← disc_reuse
                 │    ├─ CENTRALIZED clients ──┐
                 │    └─ FED_IID clients ──────┤  (row-id 對齊；只給 shared-layout arms)
                 │                             │
                 ├─ C0  (無約簡)               │
                 ├─ C1  exact reduct (compressed + core) ─► reduct_input_key ──┐
                 ├─ C1G greedy (iterative, byte-budget cache)                  │
                 ├─ F0 / F2 / F2G  (per-client)                                │
                 ├─ F1  global exact reduct ◄── 相同 key 時沿用 C1 ────────────┘  ← f1_compatible_reduct
                 │       (key 不同 → exact_global_reduct 自算)
                 ├─ F3  自有離散化 + 自有約簡 + 自有 LEM2       ┐  獨立計算 (Q8)
                 └─ F4  自有離散化 + 自有約簡 + 自有 LEM2       ┘  parity digest vs C1
                     每個 arm：
                     fit: reduct → LEM2(slim frame) → rules → RuleContext
                     score(split ∈ val,test):
                        match_matrix M ─► variant_matrix (A, B1, B2…)
                           B2 與 A 同物件 → 複製輸出                         ← b2_reuse
                           candidate_profile → rows（狀態計數、candidate recall）
                           candidate_strings（只在要存 evidence 或 parity arm）← lean_evidence
                           packbits+unique 一次 → 六個 policy               ← single_dedup
                           support policies: bitset OR + popcount (memo)   ← bitset_support
                        rule_table(str 欄 cache)                            ← rule_table_cache
                     arm checkpoint (atomic) + attempt ENDED
                 parity_record(C1,F3,F4: digest + 記憶體內逐元素)
                 budget checkpoint (atomic, V2 schema + A5 欄位)
```

## 重用邊與失效條件
| 重用 | 生產者 → 消費者 | 鍵 | 不成立時 |
|---|---|---|---|
| BudgetDisc | 一次擬合 → CENTRALIZED / FED_IID arms | (layout, budget features) | `disc_reuse=0` 時每個 arm 各自擬合 |
| F1 ← C1 reduct | C1 arm checkpoint 的 `reuse.reduct_input_key` → F1 | 完整內容 SHA | 自算（`COMPUTED`） |
| B2 ← A | 同一個 budget、同一個 split | `id(variant_matrix)` 相同 | 照常計算 |
| support bitset memo | RuleContext 內 | (k, 匹配 pattern) | 達上限時不再 memo |
| prefix 群組碼 | 約簡搜尋內 | 屬性前綴 | 重算 |
| greedy partition cache | greedy 呼叫內 | 屬性 tuple | 依 byte budget 不插入 |

**resume 也不打斷重用**：F1 讀的是 C1 **arm checkpoint** 中的 key 與 reduct，而不是記憶體狀態，所以 C1 已完成而 F1 被中斷時，F1 的重算行為與一次跑完相同（gate 8/9 驗證）。

## 每個 arm 的工作計數（存在 `entry.perf`）
- 約簡：`n_rows`、`n_patterns`、`compression_ratio`、`core_size`、`min_size`、`candidates`、`pos_queries`、`subsets_evaluated`、`frozen_subsets`、`pruned_subsets`、`column_merges`、`prefix_reuses`、`frozen_groupby_ops`。
- 預測：`dedup_calls`、`eval_rows`、`unique_match_patterns`、`b2_reused`、`bitset_memo_hits/misses`、`bitset_packed_bytes`、`str_column_conversions/hits`。
- greedy：`greedy_pos_requests`、`greedy_partition_hits/misses`、`greedy_cache_limit`。

這些計數是確定性的（同輸入就有同計數），因此 `compare_runs` 會一併比較；machine-dependent 的 `resources` 不比較。
