# 10 最終驗收

> 本文件是第一輪結案的紀錄。學術審查後的正式判定見 [13 驗收決策紀錄](13_ACCEPTANCE_DECISION_RECORD.md)。

## 狀態：`PARTIAL`

研究內容全部完成。唯一未滿足的條件是「測試通過」：Linux 完整測試仍有 **32 個失敗**。它們在未修改的起點 `15b4adfd` 上就已存在，名單逐一相同。

- **原因**：全在 phase3 v3 / v3.1 的排程與稽核測試。這些測試比對封版契約中的程式與參數雜湊，而起點分支的 phase3 程式與契約不符，錯誤訊息例如 `contract was frozen for different analysis parameters`。
- **為什麼沒有修**：要通過就得重新凍結已封版的契約，等於改寫歷史證據。
- **對本研究的影響**：本研究不使用這些模組。數學核心、golden、exact engine、bitset、聯邦合併與評估的回歸測試在 Linux 上全部通過（578 passed，0 failed）。

## 驗收項目（第 12 節）

| 條件 | 結果 | 證據 |
|---|---|---|
| Random permutation 三 Client 分割已驗證 | 通過 | `02`；588 個分割全部互斥且完整 |
| IID / Non-IID / Bootstrap 概念與實作已區分 | 通過 | `02` 第 1、2 節 |
| 群組識別的可驗證程度已揭露 | 通過 | `02` 第 2、5 節；`SUBJECT_DISJOINT_UNVERIFIABLE` |
| NoRule 根因有可追蹤的分解 | 通過 | `03`；`RAW_cases.csv.gz` |
| Rule filtering 與 coverage 對照完成 | 通過（結果為負面） | `04` |
| Local-only / Federated / Centralized 對照完成 | 通過 | `05` |
| 統計與不確定性已報告 | 通過 | `06` |
| 數學回歸與測試通過 | **部分**：數學回歸通過；完整測試有 32 個既有失敗 | 上節 |
| 主要圖表能重新生成 | 通過 | 由 GitHub 全新 clone 重建，CSV 與 22 個圖檔逐位元相同，XLSX 內容相同 |
| 報告與驗收證據一致 | 通過 | 02–06 的表格由 CSV 產生；測試檢查彙整表與原始結果一致 |
| 成果提交至隔離分支 | 通過 | `research/closure-norule-partition-20261223`，未合併 |

## 測試紀錄

程式 commit：`71a52c61`。此後只新增文件與證據檔。

| 平台 | 指令 | Exit code | 結果 | 起點基準 |
|---|---|---:|---|---|
| WSL Ubuntu，Python 3.12.3 | `python -m pytest tests -n 4 -q -rfE` | 1 | 32 failed，**1926 passed**，17 skipped | 32 failed，1846 passed，17 skipped |
| Windows 11，Python 3.12.10 | `python -m pytest tests -n 6 -q -rfE` | 1 | 10 failed，7 errors，**1813 passed**，25 skipped | 10 failed，7 errors，1733 passed，25 skipped |
| Linux 數學回歸 | `pytest` 7 個檔案（見 `EVIDENCE_MANIFEST.json`） | 0 | 578 passed，2 skipped | — |
| 本研究新增測試 | `pytest tests/test_closure_20261223*.py` | 0 | 80 passed，覆蓋率 81% | — |

Windows 的失敗也與基準逐名相同：7 個 errors 來自無法在 Windows 載入的測試檔（POSIX 模組、資料快取雜湊），10 個 failures 在 `test_exact_engine.py` 與 `test_reference_baseline.py`，這兩個檔案在 Linux 上全部通過。名單在 `evidence/FAILURES_*.txt`。

## 獨立審查

另一個 AI 審查代理在不知道我方結論的情況下，重新實作 car 與 glass 的 seed 1，結果一致，也沒有發現資料洩漏或計分錯誤。它提出 2 個 HIGH：

1. C2 的「Conflict 不變」是定義造成的 → 已對全部 seeds 補做稽核（T33、T34），並改變結論。
2. H2 的合計占比由 yeast 主導 → 已在 `03`、`06`、`07` 明確說明。

這不等於人類同儕審查。

## 未完成與限制

1. 32 個 phase3 契約測試：需由研究者決定是否封存這些測試，或另立新版契約。
2. 沒有在**全新**資料集上確認。尤其 α=0.5 的策略改善屬探索性。
3. 受訪者層級的互斥無法在主要資料集上驗證。
4. 只測 3 個 Client；沒有隱私保護機制，也沒有真實網路環境。
5. 沒有更新既有 Dashboard。

## 下一步

見 [14 下一步研究決策](14_NEXT_RESEARCH_DECISION.md)。
