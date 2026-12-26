# 13 驗收決策紀錄（Final Acceptance Decision Record）

| 欄位 | 內容 |
|---|---|
| 日期 | 2026-12-23 |
| 分支／PR | `research/closure-norule-partition-20261223`／[#11](https://github.com/Jimmy0307/LEM2/pull/11)（Draft，未合併） |
| 實驗程式 | code hash `c6620f2a7f1d82d5`，本輪未變 |
| 決策狀態 | **提議**，待研究者與指導教授確認 |

## 決策

| 範圍 | 狀態 | 意思 |
|---|---|---|
| **本次研究（Research-scoped）** | `PASS WITH LIMITATIONS` | 更正後的結論與證據相符，可用於教授會議與論文初稿 |
| **整個 Repository** | `PARTIAL` | Linux 完整測試有 32 個既有失敗，沒有修改或刪除任何測試 |

兩者分開判定。研究範圍通過**不會**讓整個 Repository 通過。

## 本次研究的判定依據

| 條件 | 結果 | 證據 |
|---|---|---|
| 沒有未處理的 Critical 問題 | 通過 | `11`：1 項 Critical，已更正 |
| Major 問題已更正或揭露 | 通過 | `11`：9 項 |
| 分割互斥且完整 | 通過 | `02`：588 個分割 |
| 沒有測試資料外洩 | 通過 | `11` 第 4 節 |
| 數學核心未變、回歸通過 | 通過 | 核心與 `71a52c61` 相同。完整測試在 Linux 重跑，唯一的失敗是下述 32 個 |
| 本研究的測試 | 通過 | 82 passed（Windows）；Linux 完整測試中也全部通過 |
| 新表格可重現 | 通過 | 從 GitHub 全新 clone，在 Linux 重建 `T35`–`T40`，內容無差異 |
| 新文件數字經獨立核對 | 通過 | 另一個 AI 審查者逐項比對 CSV；找到的 9 項問題已更正，或屬欄位說明而未影響文件 |
| 事後重算與正式結果一致 | 通過 | 1,764 個 Federated 設定與 588 個 Centralized 分數全部相符 |
| 探索性結果已標示 | 通過 | `12` D 節 |

## PASS 不包含的主張

1. 沒有證明提出了新演算法。
2. 沒有在全新資料集上驗證。Label skew 的機制與篩選效果仍屬探索性。
3. 沒有證明受訪者互不重複，只驗證了資料列。
4. 沒有隱私保證，也沒有真實的多機構部署。
5. 只涵蓋 3 個 Client 與三等寬離散化。

## 完整測試紀錄（commit `e8b37122`）

| 平台 | 結果 | 與基準比較 |
|---|---|---|
| Linux，Python 3.12 | 32 failed，1928 passed，17 skipped | 失敗名單逐一相同 |
| Windows，Python 3.12 | 10 failed，7 errors，1815 passed，25 skipped | 失敗名單逐一相同 |

此後只修改文件與證據清單。

## 32 個既有失敗

- 全部是 phase3 v3／v3.1 的封版契約測試，例如 `contract was frozen for different analysis parameters`。
- 在未修改的起點 `15b4adfd` 上已存在，名單逐一相同：`evidence/FAILURES_LINUX_BASELINE.txt` 與 `FAILURES_LINUX_FINAL.txt`。
- 本研究不使用這些模組。

| 選項 | 判斷 |
|---|---|
| 刪除或略過測試 | **否決**：只是為了取得 PASS |
| 重新凍結契約 | **否決**：等於改寫封版歷史 |
| 保留失敗，維持 `PARTIAL` | **採用** |
| 日後另立新版契約，舊版標為歷史 | 可行，由研究者另案決定 |

## 何時需要重新判定

- 數學核心或 code hash 改變。
- 發現新的 Critical 問題。
- 新資料集的結果與 `12` A 節的發現矛盾。

## 簽核

| 角色 | 決定 | 日期 |
|---|---|---|
| 研究者 | ☐ 同意　☐ 修改　☐ 不同意 | |
| 指導教授 | ☐ 同意　☐ 修改　☐ 不同意 | |
