# Amendment A5 — Phase 3 V3 執行層修訂（Execution-only）

- 狀態：**DRAFT（本機開發完成；未發布）**。在取回並整合遠端 `dc2a706`、其 acceptance record 及額外 launcher 之前，不發布 V3 Release，也不推送執行 tag（決策 Q1）。
- 基底：`phase3-remote-v2-20261204` → `6ff5cfa0`。V3 分支：`research/phase3-v3-optimized-20261207`。
- 預註冊版本：沿用 `phase3-feature-iid-v2-20261204`（**不變**）。
- 執行版本：`phase3-v3-exec-20261207`（新增；每個 V3 checkpoint 與 arm checkpoint 都會寫入這個欄位）。

## 1. 不變的部分（科學定義）

A5 **不修改**下列任何項目，並以實際計算的 SHA 驗證，不只是假設：

| 項目 | 驗證方式 | 結果 |
|---|---|---|
| `phase3/config.py` 逐位元組相同 | `tests/test_phase3_v3_scheduler.py::test_config_byte_identical_to_v2_commit`（`git show 6ff5cfa0:phase3/config.py`） | PASS |
| `params_sha256`（所有大寫常數） | `exec_config.param_hashes()` = V2 contract = V3 contract | `a55bfdfb58914525ddaa530af28f16009111c4ade69e82df8b02b711d363157c` |
| `scientific_params_sha256`（只含科學參數） | 同上；寫進 V3 contract，scheduler 啟動時比對 | `205b8f94f5c14eddd72deb01f51e93210ce5cf4cb676bf7d7f85b7762dd70ef8` |
| 凍結模組 `roughset/`、`fedrs/`、`harness/` | `git diff 6ff5cfa0 -- roughset fedrs harness phase3/config.py` | 無差異 |
| 資料集、seeds、protocols、orderings、budgets、client 配置、control arms、衝突方法、評估定義 | contract stages 逐欄比對（`test_contract_v3_params_sha_verified`） | 相同 |
| 精確約簡上限 `MAX_EXACT_FEATURES = 16` | 屬科學參數（設計上限），未改 | 相同 |

## 2. 參數分類（A5 新增；分開計算 SHA）

| 類別 | 鍵 | SHA |
|---|---|---|
| scientific | BUDGETS, CONTROLS, CONTROLS_BY_ORDERING, DISCRETIZER, EVIDENCE_CORE, EXACT_PARITY_PAIRS, MAX_EXACT_FEATURES, NOISE_LEVELS, NOISE_SHARE, N_CLIENTS, ORDERINGS, ORDERING_SEED, PERMANENTLY_EXCLUDED, PREREG_VERSION, PRIMARY_POLICY, PROTOCOLS_MAIN, PROTOCOLS_SENSITIVITY, ROW_EVIDENCE_BY_STAGE, SEEDS_FULL, SEEDS_PILOT, SELECTION_SEED, VARIANTS | `205b8f94…0ef8` |
| resource_limits | MODEL_MEMORY_GIB_LOCAL, MODEL_TIMEOUT_SECONDS_LOCAL, MODEL_TIMEOUT_SECONDS_REMOTE | `72409453…1a93` |
| local_execution_guards | LOCAL_SMOKE_MAX_FEATURES, LOCAL_SMOKE_MAX_MODELS, LOCAL_SMOKE_MAX_ROWS | `68770466…4681` |
| execution params（contract V3 `scheduler` 區塊，不在 config.py） | workers, memory_budget_gib, memory_tiers, max_concurrent, job_unit, order, oom_retry_limit, 取樣/輪詢週期 | 透過 `contract_sha256` 記錄 |

原本的 `params_sha256`（全部大寫常數）保留，用來對照 V2。

## 3. 修訂內容（只有執行層）

### 3.1 精確演算法加速（P2；結果逐欄相同）
1. 壓縮決策表（pattern 表 + count/ymin/ymax）上的精確最小約簡，加上 core pruning；selection 與 tie-break 不變（`sorted({tuple(sorted(c))})[0]`）。
2. F1 的 global reduct：當 C1 的 reduct 輸入鍵（完整確定性內容鍵）相同時，沿用 C1 的結果；否則照常計算。來源記在 `reuse.global_reduct_source`。
3. F3 / F4 **一律獨立計算**（自己的離散化、自己的約簡、自己的規則），**不複製** C1 的輸出（決策 Q8）。Exact parity 改用 digest 加上（記憶體內）逐元素比對，兩者都必須通過。
4. 迭代式 greedy POS 加上 byte-budget cache（解決 frozen 遞迴在 ≥ ~1000 屬性時的 RecursionError）。
5. 每個 budget 只做一次 EW3 離散化（只用在 shared-layout arms；F3/F4 例外）、rule table 字串欄 cache、B2 重用、單次 dedup、support policy 的 bitset。

正確性論證見 `EXACT_REDUCT_CORRECTNESS.md`；每項最佳化都可用 `LEM2_V3_OPTS` 個別關閉（見 `OPTIMIZATION_ABLATION.csv`）。

### 3.2 執行可靠性（P1）
- 派送單位：TASK 定義不變，仍是 (dataset, seed, protocol)，task id 與 1,500 的分母照舊。JOB 是這個 task 在 (ordering, budget) 子集上的一個 runner 程序。
- Arm-level atomic checkpoint 與 attempt history（`checkpoints/<ds>/arms/`；V2 的 glob 看不到）。
- 資源感知排程：memory tier、整個程序群組的 RSS 預算、heavy job 限流、memory guard、OOM circuit breaker、job timeout、operator stop。
- 停止規則：失敗 task 數 / 階段 task 總數 > 5%，在每個 job 結束後從持久化 ledger 計算，所以一般執行和 resume 的判定相同。

### 3.3 中斷分類與重試（決策 Q4）
- 每類中斷分別記錄：`OPERATOR_INTERRUPT`、`OOM_KILLED`、`MEMORY_GUARD_KILLED`、`JOB_TIMEOUT`、`KILLED_UNATTRIBUTED`、`INTERRUPTED_UNCLASSIFIED`、`PROGRAM_ERROR`、`ARM_TIMEOUT`、`MEMORY_ERROR`、`SCIENTIFIC_CAP`。**不會**把所有中斷都標成 `RESOURCE_BLOCKED`。
- OOM 或來源不明的 SIGKILL 會開啟 breaker，暫停派送；完成資源診斷（`--diagnosis-ack`）後，該 arm **最多重試一次**。重試後仍失敗的記為 `RESOURCE_BLOCKED: <CLASS>_AFTER_RETRY`，並計入 task 失敗。
- `OPERATOR_INTERRUPT` 不算失敗，也不消耗重試次數。

## 4. V2 資料與 V3 結果的關係（決策 Q2 / Q9）
- V2 pilot 的所有 checkpoint 都保留，不改動。checkpoint 數量以原始 pilot 停止時磁碟上的**實際數量**為準（`phase3.checkpoint_audit` 盤點），不是 134。
- 正式 V3 結果是**獨立的 run**，不和 V2 pilot 統計混用。V3 runner 遇到 V2 輸出目錄，預設在啟動時就拒絕。
- V2 checkpoint 的相容性與 resume 能力另做驗證，當作證據：`checkpoint_audit` 盤點、抽樣以 V3 重算並逐欄比對，再測試 `--accept-v2-checkpoints` 的 resume。這個旗標僅供稽核用，不用在正式 V3 run。
- V2 pilot 的停止與封存由原遠端執行者處理；本機不操作遠端程序（決策 Q3）。

## 5. 通過條件
14 個 acceptance gates 依序執行（見 `ACCEPTANCE_REPORT.md`）。任何因資源限制、timeout 或恢復而改變的 success set，都另外列在 `V2_V3_SUCCESS_SET_CHANGES.csv`，不當作數學結果的差異。
