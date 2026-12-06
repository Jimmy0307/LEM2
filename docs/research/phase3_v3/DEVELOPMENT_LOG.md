# Phase 3 V3 Development Log（2026-12-07，全部在本機進行）

依據：`phase3_review_20261207/07_FINAL_SUMMARY.md` 與其 evidence，以及「Phase 3 V3 — Implementation Authorization」中的決策 Q1–Q4、Q8、Q9。

## 0. 範圍與邊界
- 分支 `research/phase3-v3-optimized-20261207` 從 `6ff5cfa0` 開出（WSL worktree `/home/user/lem2_v3`）。不修改 main、原始 tag 與原始研究資料。
- 凍結的 `roughset/`、`fedrs/`、`harness/` 與 `phase3/config.py` 都沒有改（git diff 為空；config 逐位元組相同）。
- 沒有遠端開發，沒有操作遠端程序，沒有啟動 50 datasets pilot 或 42 seeds，沒有 push，沒有 tag。
- 本機資料規模：真實資料只用快取中的 iris（150 列）、openml_1480（583）、ecoli（327）、openml_40994（≤2000 列、18 個特徵）。合成 micro benchmark 每次最多 100,000 列 × 16 欄、或 2,000 列 × 2,000 欄，並設有逐次時間上限。

## 1. 時序
| 步驟 | 內容 | 證據 |
|---|---|---|
| 1 | 讀凍結碼與 V2 phase3（runner、controls、assemble、acceptance、spark_driver、orderings、evidence、contract、launcher） | — |
| 2 | P2：壓縮表 + core pruning 精確約簡、PosOracle prefix 重用、輸入內容鍵 | `fast/reduct.py`；423 個 oracle 測試 |
| 3 | P2：迭代式 greedy + byte-budget cache | `fast/greedy.py`；900、1,200、2,000 屬性測試 |
| 4 | P2：slim LEM2、BudgetDisc、F1 相容約簡、rule table cache、B2 重用、單次 dedup、bitset support | `fast/induce.py`、`fast/predict.py`、`controls.py` |
| 5 | P1：ArmStore（arm checkpoint + attempt history + 重試規則）、parity digest、ArmMeter | `armstore.py`、`parity.py`、`resources.py`、`runner.py` |
| 6 | V2/V3 端到端：iris + 1480 + ecoli（seeds 1–2、3 protocols、evidence all）與 40994（seed 1、60_20_20） | `compare_v2_v3`：532 個 checkpoint、59,344 個欄位、0 差異；V2 7m50s → V3 1m07s；V2 10m27s → V3 18.9s |
| 7 | 參數分類與分類 SHA，Contract V3 草稿 | `exec_config.py`、`REMOTE_EXPERIMENT_CONTRACT_V3.json` |
| 8 | P1：scheduler（tier、准入、群組 RSS、memory guard、breaker、timeout、operator stop、ledger 5% 規則、進度與報告） | `scheduler.py`；15 個 fault-injection 測試 |
| 9 | 真實 runner 經 scheduler：三種順序與粒度的不變性、SIGKILL 恢復、arm resume | `test_phase3_v3_integration.py`：4 passed |
| 10 | 本機 commit `6789bfaa` | — |
| 11 | Assemble：V3 與 V2 的 historical 36/36、parity 264/264、Step D 0/14,256 | `asm_v2` / `asm_v3` |
| 12 | Checkpoint 相容性稽核工具與本機稽核 | `checkpoint_audit.py`；COMPATIBLE |
| 13 | 修正：runner 遇到非 V3 輸出目錄時改為**啟動時拒絕**（原本會先算缺少的 budget 才拒絕） | audit resume `default.missing_recomputed = false` |
| 14 | `--job-unit` 覆寫、acceptance_v3、V3 launcher、kernel OOM drill 測試 | `acceptance_v3.py`、`remote_run_v3.sh` |
| 15 | evidence=none（pilot 模式）V2/V3 逐欄比對 | 見 ACCEPTANCE_REPORT |
| 16 | ablation（15 種設定）與 micro benchmark | `OPTIMIZATION_ABLATION.csv`、`SCALE_MICROBENCH.csv` |
| 17 | 本機容器 acceptance（gate 14）與 OOM drill | 見 ACCEPTANCE_REPORT |

## 2. 過程中發現並處理的問題
1. **client index 被 reset**：`stratified_client_partition` 會 `reset_index(drop=True)`，BudgetDisc 因此改以 `__row_id__` 對齊，並還原 client 的原 index。
2. **凍結 greedy 的遞迴上限**：≥ ~1000 屬性時拋出 RecursionError，改用迭代版，結果相同。
3. **scheduler 重排佇列的 O(n²)，以及 `--stop-after-jobs` 被重排繞過**：改成只把剛被分類為可重試的 job 放回佇列。
4. **arm metrics 全掃描的成本**：改為每 600 秒或最終時才掃描。
5. **V2 目錄混入 V3 結果的風險**：見上表第 13 步。
6. **micro benchmark 用錯結果屬性名**（selected vs selected_reduct）：在 micro 階段開始前修正，並做 smoke 驗證。
7. **測試本身的錯誤**：greedy 測試的 `cap == 4096` 斷言寫在迴圈外而沒有作用，已移進迴圈；parity 測試的 task 數太少，1/2 > 5% 會觸發停止規則，已改為 30 個 tasks。

## 3. 尚未完成或不能在本機完成
- 取回並整合遠端 `dc2a706`（acceptance record + 額外 launcher）：**阻擋 V3 Release**。
- 遠端 V2 pilot：由原執行者停止並封存，之後以 `remote_run_v3.sh audit_v2` 做唯讀稽核，取得實際 checkpoint 數。
- memory tier 校正：需要遠端 per-arm RSS（V3 的 ArmMeter 會提供每個 arm 自己的峰值）。
- ARM64（DGX Spark）的容器驗收。
