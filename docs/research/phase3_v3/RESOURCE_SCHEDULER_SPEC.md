# Resource Scheduler 規格（`phase3/scheduler.py`，Contract V3 `scheduler` 區塊）

## 1. 單位
- **TASK**：(dataset, seed, protocol)，與 V2 完全相同。task id 為 `<dataset>__seedNN__<protocol>`，pilot 共 1,500 個。
- **JOB**：一個 `phase3.runner` 子程序，只處理該 task 的一部分 (orderings, budget labels)。粒度由該 dataset 在 FULL 寬度下的 tier 決定：
  - S tier：`task`（整個 task 一個程序，減少程序啟動成本）；
  - M tier：`ordering`；
  - L / XL tier：`budget`，每個 APPLICABLE budget 一個 job。NOT_APPLICABLE 的 label 只寫狀態 checkpoint，跟著同一 ordering 的 FULL job 一起處理。
- 已檢核：pilot 計畫為 1,500 tasks、3,570 jobs，每個 (task, ordering, budget label) 恰好出現一次（`test_pilot_plan_keeps_1500_tasks_and_covers_every_budget_once`）。

## 2. 記憶體 tier（PROVISIONAL，待遠端 per-arm RSS 校正）
cells = fixed_cohort_rows × (budget 寬度 k + 2)

| tier | cells 上限 | 預留 | 併發上限 |
|---|---|---|---|
| S | 1e6 | 1 GiB | — |
| M | 1e7 | 3 GiB | — |
| L | 4e7 | 8 GiB | 4 |
| XL | 無 | 16 GiB | 2 |

- 列數 ≥ 300,000 時至少為 L（row floor），另可用 `tier_overrides` 逐 dataset 指定。
- 全域預算 `memory_budget_gib = 56`（容器 64g，留 8 GiB 給 scheduler、page cache 與 OS）；workers = 16。
- 每個 job 的環境：`OMP/OPENBLAS/MKL/NUMEXPR_NUM_THREADS=1`、`PYTHONHASHSEED=0`。

## 3. 准入（admission）
一個 job 必須同時滿足下列條件才會啟動：
- 執行中的 job 數 < workers；
- Σ 預留 + 本 job 預留 ≤ memory_budget_gib；
- 本 tier 執行中的數量 < max_concurrent[tier]（heavy job 限流）。

排序可選 `light_first`（預設）、`cost_desc` 或 `shuffled(seed)`，結果與執行順序無關（gate 7）。

## 4. 整個程序群組的資源預算與 memory guard
- 每個 job 以 `start_new_session=True` 啟動，pid 即為 pgid。scheduler 每 2 秒掃描 `/proc/*/stat`，加總同一 pgid 所有程序的 RSS。
- 若 Σ_jobs max(RSS, 預留) > memory_budget_gib，就挑出「RSS − 預留」最大且已超出預留的 job，以 SIGKILL 結束整個群組，分類為 `MEMORY_GUARD_KILLED`。這是在 kernel OOM killer 動作之前先處理；重試時 tier 升一級。
- job 結束時，scheduler 會 killpg 整個群組，不留下殘餘子程序。

## 5. OOM circuit breaker
- job 被 SIGKILL 且不是 scheduler 自己送的：若 cgroup `memory.events` 的 `oom_kill` 計數增加，記為 `OOM_KILLED`，否則記為 `KILLED_UNATTRIBUTED`。兩者都會開啟 breaker。
- breaker 開啟後：不再准入新 job，等執行中的 job 自然結束，寫入 `scheduler/CIRCUIT_BREAKER.json`（breaker_id、觸發 job、cgroup 狀態、執行中 job 與其 RSS），然後 exit 4。
- 沒有 `--diagnosis-ack FILE` 的重跑一律拒絕。FILE 是 JSON：`{breaker_id, diagnosis（非空）, action}`；breaker_id 必須相符，否則拒絕。通過後 breaker 移到 `breaker_history/`。
- 被殺的 arm 依 armstore 規則只能重試一次（Q4），第二次失敗時記為 `RESOURCE_BLOCKED: <CLASS>_AFTER_RETRY` 並計入 task 失敗。

## 6. Timeout 與 operator stop
- job 超過 `limits.job_timeout_seconds`（= V2 的 task_timeout 172,800 秒）時，SIGKILL 該群組，記為 `JOB_TIMEOUT`，可重試一次。arm 本身的 timeout（MODEL_TIMEOUT_SECONDS_REMOTE）不變，仍是 `ARM_TIMEOUT`。
- scheduler 收到 SIGTERM/SIGINT 時：停止准入，對每個 job 群組送 SIGTERM。runner 會把執行中的 arm attempt 關閉為 `OPERATOR_INTERRUPT` 並 exit 75；超過寬限期（120 秒）的群組則 SIGKILL。`OPERATOR_INTERRUPT` 不計失敗、不消耗重試；scheduler exit 75。
- scheduler 本身若在 job 執行中死亡，重啟時會把 ledger 中標為 RUNNING 的 attempt 與開啟中的 arm attempt 關閉為 `KILLED_UNATTRIBUTED`（`scheduler_restart: true`），然後重新排入佇列。

## 7. 停止規則（5%）
- 分子：任何 job 為 FAILED 或 PARITY_STOP，或有 arm 在重試後仍為最終失敗的 **task** 數。
- 分母：階段的 task 總數（pilot 為 1,500），**不因跳過、停止或資源阻擋而改變**。
- 每個 job 結束後，從持久化的 `scheduler/jobs/*.json` ledger 重新計算；啟動（resume）時也先計算一次。因此一般執行與中途停止後 resume 會得到相同的判定（`test_stop_rule_same_in_normal_run_and_resume`：40 tasks、限值 2，兩條路徑都在第 3 個失敗時 exit 3，完成與失敗的 job 集合相同）。
- PARITY_STOP 的 dataset：其餘 pending job 標為 `SKIPPED_STOPPED_LINE`，不計入分子（與 V2 相同）。

## 8. 報告（`scheduler/PROGRESS.json`、`SCHEDULER_SUMMARY_<t>.json`、`EVENTS.jsonl`）
- `tasks_total`、`tasks_complete`、`tasks_failed`、`task_failure_fraction`、`stop_rule_limit_tasks`
- `jobs_by_state`、`budget_job_failure_rate`（FAILED job / 全部 job）
- `arms_by_class`、`arm_failure_rate`（不含 SCIENTIFIC_CAP）、`scientific_completeness`（OK / 非設計上限的 arms），以及 `scientific_completeness_incl_design_cap`
- 執行中 job 的 tier、RSS 與秒數；預留總量；breaker 狀態
- `task_logs/<task_id>.json`，格式與 V2 相容

## 9. 每個 arm 的資源量測（`phase3/resources.py`）
在 arm 開始時 `echo 5 > /proc/self/clear_refs` 重設 VmHWM，結束時讀 VmHWM，作為**該 arm 自己的**峰值；若無法重設，改用取樣執行緒，並記錄 `hwm_reset: false`。另外記錄 wall、CPU、起訖 RSS。V2 的 `ru_maxrss` 是整個程序生命週期的峰值，會把前一個 arm 的記憶體算到後面的 arm 上。

## 10. 測試對照
| 行為 | 測試 |
|---|---|
| 全部成功 + V2 task log + idempotent resume | `test_all_ok_writes_v2_task_logs` |
| 5% 規則：一般執行 = resume | `test_stop_rule_same_in_normal_run_and_resume` |
| PARITY_STOP 計數與停線 | `test_parity_stop_counts_and_stops_line` |
| 來源不明的 SIGKILL → breaker → ack → 重試 | `test_unattributed_sigkill_opens_breaker_then_ack_retry` |
| 第二次被殺 → RESOURCE_BLOCKED 計入 task 失敗 | `test_second_kill_is_resource_blocked_and_counts_as_task_failure` |
| memory guard + tier 升級 | `test_memory_guard_kills_overrun_and_retries_with_bigger_tier` |
| job timeout | `test_job_timeout_is_classified_and_retried` |
| operator stop | `test_operator_interrupt_never_counts` |
| scheduler 重啟 | `test_scheduler_restart_closes_running_job` |
| 正式階段拒絕測試 hook 與缺少的 acceptance record | `test_formal_stage_refuses_test_hook_and_missing_acceptance` |
| kernel OOM（真實 cgroup，1 GB 容器） | `test_real_cgroup_oom_kill_opens_breaker`（`remote_run_v3.sh oom_drill`） |
| 真實 runner：順序不變性、SIGKILL 恢復、arm resume | `tests/test_phase3_v3_integration.py` |
