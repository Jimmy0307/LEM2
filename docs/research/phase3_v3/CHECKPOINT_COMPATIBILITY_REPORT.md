# Checkpoint Compatibility Report（gate 13；決策 Q2 / Q9）

## 1. 原則
- V2 pilot 的所有 checkpoint 一律保留，不修改。稽核工具 `phase3.checkpoint_audit` 只讀取被稽核的 run，並且拒絕把 OUT 放在該 run 底下。
- 正式 V3 結果是**獨立的 run**。V3 runner 若在輸出目錄看到不屬於 V3 的 `RUN_MANIFEST.json`（例如 V2），**啟動時就拒絕**，不會先算任何東西；若遇到不帶 `execution_version` 的 budget checkpoint，也會拒絕。
- `--accept-v2-checkpoints` 只用於相容性稽核，不用於正式 run。

## 2. 本機稽核結果（V2 本機 e2e run：iris / openml_1480 / ecoli，seeds 1–2，3 protocols，evidence all）
| 項目 | 結果 |
|---|---|
| checkpoint 檔案（實際數量） | 504（每個 dataset 168） |
| 判定 | COMPATIBLE_V2 504 / 504；UNREADABLE 0；INCOMPATIBLE_PARAMS 0；INCOMPLETE 0 |
| 暫存或殘留檔、STOP marker | 0 / 0 |
| RUN_MANIFEST | params a55bfdfb…；prereg phase3-feature-iid-v2-20261204；無 execution_version（= V2） |
| 抽樣以 V3 重算（16 個 budget） | runner 失敗 0；55 個 arm 都是 OK；1,718 個欄位逐欄比對，差異 0；success set 沒有變化 |
| Resume 測試（openml_1480 seed1 80_20 RANDOM，刪除 F4、保留 F6） | 預設：exit 1、啟動時拒絕、未重算、V2 檔案未動 ✔；`--accept-v2-checkpoints`：exit 0、只重算 F4、V2 檔案未動、與原 V2 F4 逐欄比對 240 個欄位差異 0 ✔ |
| 狀態 | **COMPATIBLE** |

另外，V3 code 的 `assemble` 對 V2 run 正常產出，HISTORICAL_PARITY 36/36 EXACT_MATCH，與對 V3 run 的輸出逐檔相同（只差 V3 新增的 `elementwise_check` 欄與時間欄 `seconds`）。

## 3. 遠端 V2 pilot checkpoint（待辦，不在本機做）
- 必須由原遠端執行者先依 Q3 停止並封存 V2 pilot，本機不操作遠端程序。
- 封存後在遠端以唯讀方式掛載並執行：
  ```
  docker/phase3/remote_run_v3.sh audit_v2 <V2_PILOT_RUN_DIR> <OUT>
  ```
  （`checkpoint_audit --sample 32 --resume-test`，V2 目錄以 `:ro` 掛載）
- 輸出包括 `CHECKPOINT_INVENTORY.csv`（逐檔）與 `CHECKPOINT_AUDIT.json`。其中 `checkpoint_files` 與 `per_dataset` 就是原始 pilot 停止時的**實際數量**（Q2：不是 134）。
- 稽核結果只當作相容性與 resume 能力的證據；V2 pilot 的統計**不**併入 V3 結果（Q9）。

## 4. 不相容時的處理
| 判定 | 意義 | 處理 |
|---|---|---|
| INCOMPATIBLE_PARAMS | params SHA 或 prereg 不同 | 記錄並保留，不得 resume |
| INCOMPLETE | `complete` 不為 true（寫到一半） | 記錄；V3 不使用 |
| UNREADABLE | JSON 損毀 | 記錄檔名與錯誤；保留原檔 |
| recompute 有差異 | V3 與 V2 數學結果不同 | **阻擋 Release**，逐欄列在 `mismatches` |
| success set 變化 | 狀態不同（例如 V2 timeout、V3 OK） | 另列，不視為數學差異 |

## ARM64 remote audit invocation fix (2026-12-07)

The real 415-checkpoint V2 archive at the workstation passed the inventory checks on `31e063d3`, but all 32
sampled recomputations were refused by the local smoke size guard: the audit launcher did not pass a contract
or set remote execution for its runner subprocesses. This was an invocation failure, not a measured numerical
mismatch. The failed report and the original acceptance are retained in the remote OUT history.

The audit now accepts `--contract`, validates its execution/scientific/resource hashes and frozen arm timeout,
and forwards both the contract and explicit remote mode to recomputation and both resume-test paths.
Without an explicit contract, local guards remain active even if a parent has a remote-mode environment flag.
The V3 launcher and optional acceptance audit pass the same V3 contract. Reports record audit commit/contract,
per-sample progress and child error tails. All sampled checkpoint paths must be present in the comparison;
a zero-field comparison with missing checkpoints cannot pass.

This changes only audit invocation and its verification coverage. No core algorithm, dataset, sample seed,
scientific parameter, timeout or compatibility treatment of resource-outcome changes is altered. The V2 run
remains read-only; the corrected audit recomputes into scratch directories outside it. New regression tests
cover remote/local guards, contract rejection, missing-source refusal, V2 resume refusal and comparison coverage.

遠端修正：僅在明確提供且驗證通過的 contract 下，對 audit 重算與續跑子程序啟用 remote mode。
未提供時保留 local smoke 保護；不更動科學設定或凍結來源。這次失敗紀錄保留，修正 commit 需重新
執行 acceptance 與 audit，不能沿用舊 commit 的 PASS 紀錄，也不會自動啟動 pilot。
