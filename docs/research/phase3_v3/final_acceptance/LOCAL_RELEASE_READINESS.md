# Local Release Readiness（2026-12-07）

## 判定：**LOCAL_READY**
在本機能驗證的範圍內，V3 最新版本可以執行，結果與 V2 一致，資源行為也可以控制。沒有發現程式缺陷。
**這不是 Release 判定。**最終 V3 Release／tag 仍要等下面「不在本機範圍」的兩項完成（dc2a706 整合、ARM64 acceptance）。

- 驗證基準：commit `d3d772db`（14 個 gate）。之後的 `31e063d3` 與本文件所在的 commit 只新增文件和兩支獨立的 benchmark 工具（`phase3/bench_scale.py`、`phase3/bench_scale_report.py`，沒有任何 runtime 模組 import 它們）。`git diff d3d772db..HEAD` 在 docs 與這兩支工具以外**沒有差異**；凍結目錄相對 `6ff5cfa0` 的差異也是 0 行。
- 分支 `research/phase3-v3-optimized-20261207` 已依使用者要求推到 GitHub（`31e063d3`，新分支，**沒有 tag**）。V2 分支與 `phase3-remote-v2-20261204` 都沒有變動，main 也沒有修改。

## 判定依據
| 項目 | 結果 | 證據 |
|---|---|---|
| 14 個 acceptance gate（d3d772db，乾淨 worktree） | 全部 PASS | `FINAL_HEAD_ACCEPTANCE.md` |
| x86_64 image 以 HEAD 重新 build，容器 acceptance 對應最新 commit | PASS：`lem2-phase3:v3-d3d772db`，record 中 commit 為 `d3d772db` | `evidence/CONTAINER_ACCEPTANCE_RECORD_d3d772db.json`、`IMAGE_ID_d3d772db.txt` |
| 凍結目錄、params／scientific SHA、Contract | 不變（0 行、`a55bfdfb`、`205b8f94`、`ba00798e`） | `evidence/INTEGRITY_d3d772db.txt` |
| sklearn 造成的 2 個測試失敗 | 已釐清：根目錄沒有宣告這個測試依賴；以 repo 自己宣告的 `scikit-learn==1.5.2` overlay 執行可通過；V2 與 V3 相同；不修改 | `FINAL_HEAD_ACCEPTANCE.md` §4 |
| 真實大型資料的科學一致性 | **0 個失敗**：V2 vs V3 逐 arm（rows／reducts／meta／rules／global_reduct）與 budget 欄位 286 項 IDENTICAL；F3==C1 43 項 PASS；精確約簡 primitive 在凍結版能完成的所有案例都相同；8 個案例因凍結版被 censor 而無法比對 | `SCIENTIFIC_PARITY_REPORT.csv` |
| Checkpoint 完整性 | V3：25/25 個完成的單元 roundtrip OK，arm 檔數正確，resume 後完全相同且沒有重算。V2：18/18 roundtrip OK | `REAL_DATA_SCALING_BENCHMARK.csv`（`checkpoint_integrity`） |
| OOM／記憶體 | 0 個單元因記憶體被停止；最大程序峰值約 2.2 GB（full 規模）；50k 以下 V3 與 V2 差距在 ±3% 以內，100k 以上 V3 低 3–14% | `MEMORY_SCALING_REPORT.md` |
| Scheduler 並行 | 1／2／4 workers 全部完成（24/24 tasks、2,724 models OK），輸出與 1 worker 完全相同；wall 時間 24m05s → 12m04s → 6m04s | `SCHEDULER_VALIDATION.csv` |

## V2／V3 差距（真實資料；工程抽樣，不是研究結果）
詳見 `V2_V3_PERFORMANCE_COMPARISON.csv`。V2 被 censor 的單元只報告**下界**；V2 沒有執行的單元不報告倍數。
- **精確約簡 primitive**（中央訓練表）：所有凍結版能完成的案例都相同，加速 20×（k=6）到 39,056×（10k×16）。凍結版被 censor（600 s）的案例：下界 547×–1,352×，V3 只需 0.04–0.66 s，包括 1M 列×16。
- **端到端 budget job**（6 個 arm）：

| 規模 | F6 | F12 | F16 |
|---|---|---|---|
| 1k | 1.5–1.7× | 19–24× | 249–354× |
| 10k | 1.5–2.0× | 7.0–7.2× | ≥5.0×、≥40.5×（V2 censor） |
| 50k | 2.1–3.1× | 6.5×；Higgs ≥2.1×（V2 censor） | V2 未執行 |
| 100k | 2.0–2.6× | covertype 6.1× | V2 未執行 |
| full | 2.0–2.5× | covertype ≥1.16×（V2 censor） | — |

- 為什麼端到端的倍數比 primitive 小得多：在大列數時，約簡已經不是成本來源（core＝全部特徵，只評估 1 個子集）。剩下的時間 86–94% 花在**凍結的 LEM2**（`roughset/core.py:complex_block` 等），V2 與 V3 都一樣（`evidence/LEM2_PROFILE_*.txt`）。
- 本機 V3 也在 1,800 s 上限被 censor 的有：covertype full F16、Higgs 50k F16、Higgs 1M F12。

## 已知限制（不阻擋 LOCAL_READY）
1. **凍結 LEM2 是大型資料的瓶頸。** `complex_block` 每次呼叫都先複製整個 universe 成 Python set，再做交集，成本與列數成正比（covertype full：9,931 次呼叫，每次約 23 ms，佔 86%）。
   - **修正方案（只是提案，本輪不實作）**：在 `phase3/fast/` 實作 bitset（或從最小的 block 開始交集）的 LEM2 快速路徑，集合語意完全相同。比照 reduct 的做法，用 oracle 逐規則和凍結版比對，加上 ablation 開關與 gate 3／12 的全欄比對，才能啟用。
   - 遠端影響：Higgs 的高 k、大列數 budget 可能有 arm 超過遠端的 3,600 s，而記為 RESOURCE_BLOCKED。這是契約內的處理方式，不是崩潰。
2. **Memory tier 仍是暫定值**：本機 full 規模實測 ≤2.2 GB/程序，L tier 預留 8 GiB，偏保守。正式校正要等遠端 `arm_peak_rss_mb`。
3. **小 job 的 scheduler 開銷**：在 S tier、budget 粒度下，1 worker 時 CPU 使用率只有 43%（輪詢與啟動程序的延遲）。契約預設 S tier 用 task 粒度，可以避開；4 workers 時接近線性。
4. **量測條件**：
   - benchmark 的 V2、V3 與 primitive 三條 lane 同時執行（32 核、單執行緒）。
   - 前 21 個端到端單元與 scheduler 驗證同時進行。
   - 主機在 02:51 UTC 前曾休眠或重啟：端到端從 jsonl 接續，沒有完成的單元從頭重新量測；primitive phase A 整個重跑。
   - 以上都記錄在 `evidence/BENCH_RUN_STATUS.txt`。

## 不在本機範圍（仍待完成）
- 遠端 `dc2a706` 尚未取回、整合；整合後必須重跑 gate 1–14。
- **ARM64（DGX Spark）acceptance 與 OOM drill 尚未執行。**
- 遠端 V2 的凍結、封存與 `audit_v2`（由原執行者依 Q3 進行），之後依序 `acceptance → oom_drill → audit_v2 → pilot`（同一個 OUT）。
- 不得自行啟動 50 datasets pilot、42 seeds 或最終 tag。
