# Backend Integration Spec（V3 模組、介面與 V2 相容性）

## 1. 模組一覽
| 檔案 | 類型 | 作用 |
|---|---|---|
| `phase3/fast/reduct.py` | 新增 | 壓縮決策表、PosOracle、`select_minimum_reduct_fast`（與凍結函式回傳相同的 `ReductSelectionResult`）、`reduct_input_key`、`verify_compression` |
| `phase3/fast/greedy.py` | 新增 | `IterativePartitionCache`、`greedy_pos_iter`（與凍結 `greedy_pos` 回傳相同）、`cache_entries_for` |
| `phase3/fast/induce.py` | 新增 | `induce_client_fast` / `induce_federation_fast`（凍結 LEM2 與 beta mask） |
| `phase3/fast/predict.py` | 新增 | `SupportBitsets`、`resolve_policies`（逐 policy 等於凍結 `resolve_scalable`） |
| `phase3/exec_config.py` | 新增 | 執行版本、參數分類與分類 SHA、`Opts`（`LEM2_V3_OPTS` 可逐項關閉） |
| `phase3/armstore.py` | 新增 | arm-level atomic checkpoint、attempt history、重試與最終失敗規則 |
| `phase3/parity.py` | 新增 | parity digest（可跨 resume），以及 digest 間的比對 |
| `phase3/resources.py` | 新增 | ArmMeter（每個 arm 的 wall/CPU/峰值 RSS）、程序群組 RSS、cgroup 記憶體事件 |
| `phase3/scheduler.py` | 新增 | V3 派送（取代 V3 的 spark_driver 派送；V2 的 spark_driver 不變） |
| `phase3/checkpoint_audit.py` | 新增 | V2 checkpoint 相容性稽核（唯讀） |
| `phase3/compare_v2_v3.py` | 新增 | V2/V3 逐欄比較；success set 的變化另外列出 |
| `phase3/acceptance_v3.py` | 新增 | V3 acceptance（A/B/C/K/P/I/H/D/V） |
| `phase3/bench_v3.py` | 新增 | ablation 與逐步規模 micro benchmark |
| `phase3/controls.py` | 修改 | `induce_arm` / `fit_control` / `score_split` / `rule_table` 接上快速路徑；新增 `BudgetDisc` |
| `phase3/runner.py` | 修改 | arm 迴圈 + ArmStore、parity digest、新 CLI、operator interrupt、job log、啟動時拒絕非 V3 目錄 |
| `phase3/compare_runs.py` | 修改 | 新增 VOLATILE 欄位：`resources`、`attempts`、`elementwise_check` |
| `phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json` | 新增 | Contract V3（DRAFT） |
| `docker/phase3/remote_run_v3.sh` | 新增 | V3 launcher（V2 launcher 不變） |
| `roughset/`、`fedrs/`、`harness/`、`phase3/config.py` | **未改** | 凍結 |

## 2. runner CLI（新增部分）
```
--budgets F8,FULL        只跑這些 budget label（scheduler 的 budget-level job）
--job-id ID              寫進 arm attempt 與 job log
--job-log PATH           scheduler 讀取的 job 紀錄（status、failure_class、final_failed_arms）
--retry-limit N          arm 重試上限（預設 1）
--accept-v2-checkpoints  只用於相容性稽核：把完整的 V2 budget checkpoint 視為完成
```
exit code：0 全部 COMPLETE；1 有 task 失敗；75 operator interrupt。

## 3. Checkpoint schema
- budget checkpoint（`checkpoints/<ds>/seedNN__<proto>__<ordering>__<label>.json`）：保留 V2 的全部欄位與意義。另加 `execution_version`、`scientific_params_sha256`、`amendment`。每個 arm entry 另加 `perf`、`reuse`、`failure_class`、`resources`、`attempts`；parity arm 另加 `parity_digest`。parity 紀錄多一個 `elementwise_check`。
- arm checkpoint（`checkpoints/<ds>/arms/<stem>__<arm>.json`）：`{ident, arm, entry}`。ident 包含 params SHA、scientific SHA、evidence mode、prereg、execution version、layout hashes 和 budget features，不相符時拒絕 resume。
- attempt history（`<stem>__<arm>.attempts.json`）：`[{attempt, state: STARTED|ENDED, job_id, pid, host, started_utc, ended_utc, outcome, failure_class, detail}]`。
- V2 的 `checkpoints/*/*.json` glob 不會看到 `arms/` 子目錄，所以 `assemble` 與 `compare_runs` 都不受影響。

## 4. 與 V2 工具的相容性
| 工具 | V3 run | V2 run |
|---|---|---|
| `phase3.assemble` | 可用；輸出與 V2 run 的 assemble 相同（只差 V3 多出的 `elementwise_check` 欄與時間欄） | 可用（V3 code 對 V2 checkpoint：504/504 COMPATIBLE） |
| `phase3.compare_runs` | 可用（VOLATILE 擴充） | 可用 |
| `phase3.stats` | 只讀 assemble 輸出，不變 | 不變 |
| `phase3.spark_driver` | 不用於 V3 | 不變（V2 重現用） |

## 5. 未整合項目（阻擋 Release）
- 遠端 `dc2a706`（acceptance record 與額外 launcher）尚未取回，**不可**宣告遠端整合完成（Q1）。取回後需要：
  - diff 它與 `6ff5cfa0` 之間的變更；
  - 對 V3 分支做 rebase 或 merge 評估；
  - 若它改到 runner 或 launcher，重跑 gate 1–14。
- ARM64（DGX Spark）部署驗收只在遠端做；本機只驗 x86_64 容器。
