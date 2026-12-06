# Contract V3（`phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json`）

- `contract_version`：`phase3-remote-v3-20261207`
- `status`：**`DRAFT_LOCAL_V3_NOT_RELEASED`**。在 dc2a706 整合、memory tier 校正並完成遠端 ARM64 acceptance 之前，不得用於正式 pilot。
- 內容 SHA-256 記錄在本目錄的 `SHA256SUMS.txt`（也就是 scheduler 與 acceptance record 中的 `contract_sha256`）。

## 三類參數分開記錄
| 區塊 | 內容 | 驗證 |
|---|---|---|
| `params_sha256` | config.py 全部大寫常數（與 V2 相同） | scheduler 啟動時比對；`test_contract_v3_params_sha_verified` |
| `scientific_params_sha256` | 只含科學參數 | 同上 |
| `resource_limits_sha256` | arm timeout 與本機記憶體上限 | 記錄 |
| `local_execution_guards_sha256` | 本機 smoke 上限 | 記錄 |
| `scheduler`（execution params） | workers、memory_budget_gib、memory_tiers、max_concurrent、job_unit、order、oom_retry_limit、週期 | 包含在 `contract_sha256` |
| `limits` | V2 的 limits 全部保留，另加 `job_timeout_seconds`（= V2 task_timeout） | 測試逐鍵比對 V2 |

## 與 V2 contract 相同（逐欄測試）
`scope.datasets`、`scope.never_included`（openml_1169 / openml_42732 永久排除）、stages 的 seeds / protocols / orderings / evidence、全部 V2 limits、prereg_version、image。

## V3 新增
- `dispatch`：由 `phase3.scheduler` 派送；Spark 不用於 V3 派送。
- `failure_taxonomy`：arm 與 job 兩層分類（見 AMENDMENT_A5 §3.3）。
- `stop_rules`：保留 V2 的前四條；5% 規則明確寫出分母是**階段 task 總數**；另加 breaker 規則。
- `reporting`：task 失敗比例、budget-job 失敗率、各類 arm 失敗率、科學完整度。
- `acceptance_record`：`/out/acceptance_v3/ACCEPTANCE_RECORD.json`。正式階段要求 status、params_sha256、execution_version、commit（`LEM2_COMMIT`）與 contract_sha256 全部相符。
