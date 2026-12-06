# Phase 3 V3 Acceptance Report（本機；14 gates 依序）

測試環境：WSL2 Ubuntu、x86_64、Python 3.12.3、numpy 2.3.5、pandas 2.2.3；容器使用既有 image `lem2-phase3:v1-20261203`（V3 沒有新增依賴）。
Gate 1–13 的數字取自 review 修正前後的本機 run；gate 14 在 review 修正**之後**的 commit `4c76de3c` 上，於容器內重跑 A/B/C/K/P/I/H/D/V 全部步驟，結果相同。
原有強度一律未降低：V2 的所有檢查保留，V3 的檢查是額外加上的。

| # | Gate | 證據 | 結果 |
|---|---|---|---|
| 1 | 原始數學定義與全部既有單元測試 | 完整測試套件（`PYTHONPATH=src pytest tests/`）。V2 tree：398 passed、2 failed、15 skipped。V3 tree：840 passed、2 failed、16 skipped。兩邊失敗的是同兩個測試（`test_layer2_controlled` 的 RIPPER prototype），原因是本機 venv 缺 `sklearn`，屬於環境問題，與 Phase 3 無關。`tests/test_phase3.py` 全部通過 | **PASS**（無回歸） |
| 2 | Exact reduct oracle | `tests/test_phase3_v3_exact.py`：423 passed。內容：隨機 120 例 × core on/off、邊界情況、多個等價約簡、最壞情況 k=12、25 seeds 壓縮保持性、core ⊆ candidates、輸入鍵、greedy cap 不變性、900/1200/2000 屬性、policy 與 bitset 等價 | **PASS** |
| 3 | V2/V3 逐欄比對 | `compare_v2_v3`。evidence all：iris+1480+ecoli（504 checkpoints、1,716 arms、54,388 fields）與 40994（28 checkpoints、168 arms、4,956 fields），差異 0。evidence none（pilot 模式）：252 checkpoints、858 arms、25,764 fields，差異 0。success set 無變化 | **PASS** |
| 4 | F3/F4 獨立 parity | parity 264/264（digest 與記憶體內逐元素比對都通過）；acceptance 步驟 I：F3/F4 沒有 reuse 紀錄，且各自用自己的 client 資料算約簡，違規 0 | **PASS** |
| 5 | Historical 36/36 | V3 run 的 assemble 結果 HISTORICAL_PARITY 為 36/36 EXACT_MATCH（720 列），與 V2 run 的 assemble 逐列相同 | **PASS** |
| 6 | Step D 零差異 | CONFLICT_ACCURACY_DECOMPOSITION：14,256 列，0 不符（max abs diff 1.4e-14，屬浮點捨入，門檻 1e-9） | **PASS** |
| 7 | 執行順序不變性 | acceptance A vs B（light_first + contract 粒度 vs shuffled(7) + budget 粒度 + 3 workers）：`compare_runs` IDENTICAL 且 `compare_v2_v3` 0 差異；整合測試再加 cost_desc + ordering 粒度 | **PASS** |
| 8 | Arm checkpoint resume | acceptance A vs C（3 個 job 後停止再 resume）IDENTICAL；SIGKILL 測試中，被殺 budget 在被殺前已完成的 arm 未重算（mtime 不變，attempt 數為 1） | **PASS** |
| 9 | SIGKILL 恢復 | acceptance K：在 `MI_TRAIN__FULL__C1` 的 attempt 開啟時，從外部 SIGKILL 整個程序群組 → breaker 開啟（exit 4）→ diagnosis ack → resume exit 0；被殺 arm 的 attempts 為 [KILLED_UNATTRIBUTED, OK]；A vs K IDENTICAL | **PASS** |
| 10 | OOM circuit breaker | fault injection：來源不明的 SIGKILL → breaker；沒有 ack 拒絕、ack 錯誤拒絕、ack 正確則重試一次；第二次失敗 → `RESOURCE_BLOCKED: KILLED_UNATTRIBUTED_AFTER_RETRY` 並計入 task 失敗；memory guard + tier 升級；job timeout；operator stop 不計失敗。真實 kernel OOM（1 GB 容器）：OOM_KILLED → breaker → 重試 OK（見 gate 14） | **PASS** |
| 11 | Greedy 高維 | 900 屬性與凍結版相同；1,200 與 2,000 屬性時凍結版在預設 recursion limit 下拋出 RecursionError，迭代版完成。micro benchmark（提高 recursion limit 讓凍結版也能跑完）：200/600/1,200/2,000 屬性的 selected 與 POS queries 全部相同，速度約 1×（這項修改是為了穩健，不是為了加速） | **PASS** |
| 12 | Cache 一致性 | ablation 15 種設定（含最小 cache 上限 `greedy_cache_bytes=1, bitset_memo_limit=1`）對 V3 all-on 逐欄完全相同：454 個 OK arms、14,116 fields、0 差異；cache 鍵的完整性見 `EXACT_REDUCT_CORRECTNESS.md` §9 | **PASS** |
| 13 | Checkpoint 相容性稽核 | 本機 V2 run：504/504 COMPATIBLE_V2；抽樣 16 個以 V3 重算，1,718 fields 差異 0；resume：預設在啟動時拒絕、未重算、V2 檔案未動；`--accept-v2-checkpoints` 只補算缺少的 budget，240 fields 差異 0。**遠端 V2 pilot 的稽核待原執行者封存後在遠端執行** | **PASS（本機）**；遠端待辦 |
| 14 | 本機容器 acceptance | `remote_run_v3.sh acceptance`（`--network none`、8 CPU、8g、repo 唯讀掛載、commit `4c76de3c`、image `lem2-phase3:v1-20261203`）：pytest 457 passed、28 skipped、0 failed（skip 原因未逐一列出；其中包括 OOM drill，以及容器內沒有 git 而跳過的 config 逐位元組測試，該項在本機已通過）；`acceptance_v3` 為 **ACCEPTANCE_PASS**，steps 與本機相同（K：[KILLED_UNATTRIBUTED, OK]；P 264；H 36/36；D 0/14,256；V 稽核 0）。`remote_run_v3.sh oom_drill`（1 GB 容器、commit `4096e681`，與前者只差文件）：真實 kernel OOM kill → `OOM_KILLED`（cgroup `oom_kill` ≥ 1）→ breaker → ack → 重試 OK，1 passed。紀錄：`evidence/CONTAINER_ACCEPTANCE_RECORD.json` | **PASS（x86_64）**；ARM64 待遠端 |

## Review 修正（Python reviewer subagent；全部有回歸測試）
1. 跳過的 budget 中，最終失敗的 arm 原本不會進入停止規則。現在由 runner 與 scheduler 從 checkpoint 讀出（`test_final_failure_in_skipped_budget_still_counts`）。
2. scheduler 崩潰後，仍在執行的 orphan job 原本可能被重複啟動。現在會先停止 orphan；因為是協調器造成的中斷，記為 OPERATOR_INTERRUPT，不消耗重試（`test_restart_stops_live_orphan_before_relaunch`）。
3. V3 才有的程序層級最終失敗（OOM、guard 或 timeout 在重試之後）若造成不對稱，改記為 NOT_EVALUATED_EXECUTION_FAILURE，不觸發 STOP（它已計入 task 失敗）。V2 的 ASYMMETRIC_BLOCK 規則（arm 內 timeout 或 MemoryError）**保持不變**（`test_asymmetric_execution_failure_is_not_a_parity_failure`）。
4. 有最終失敗 arm 的 task，在 task log 與 PROGRESS 中原本可能同時算成完成。現在 task log 寫 `FAILED: RESOURCE_BLOCKED_AFTER_RETRY`，`tasks_complete` 也排除這些 task。
5. operator stop 改在主迴圈處理：不阻塞在 signal handler 中，會涵蓋剛啟動的 job，並持續 reap。shutdown 期間真正的崩潰（rc>0）仍記為 PROGRAM_ERROR；外部的 rc=75 會讓 scheduler 以 75 結束。
6. 啟動前刪除舊的 job log，避免讀到上一次 attempt 的紀錄。
7. 稽核工具的 OUT 若包含 RUN，現在也會拒絕。

## 報告欄位的分離（P1 要求）
scheduler 會分別報告 `task_failure_fraction`（停止規則用，分母是階段 task 總數）、`budget_job_failure_rate`、`arm_failure_rate` 與 `arms_by_class`、`scientific_completeness`（不含設計上限）以及 `scientific_completeness_incl_design_cap`。
