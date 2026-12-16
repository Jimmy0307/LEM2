# V5 獨立運算與驗證狀態：2026-12-16

## 執行與恢復

使用者授權獨立的大型 Reduct-only 運算與正式驗收，Pilot／Full 仍須通過既有放行門檻。V5 執行版 commit 為 `34d659dca7ef144d797d4b631d67d92a0e3f9405`，輸出位於 Spark `/home/ntustuser1/LEM2/v5_runs/reduct_20261215_34d`；現有 Census 沒有被修改或重啟。

2026-12-15 09:20（台北時間）獨立服務啟動，單一 seed 計畫有 11,550 個適用 exact 控制組工作、18,150 個預期 scope，均是去重前數量，不代表實際不同輸入數。契約設定 2 workers、每 job 3,600 秒、8 GiB RSS 取樣上限；service cgroup 限 2 核心、20 GiB 記憶體與 8 小時。結果與 gate 保持 `NOT_GRANTED`。

該服務在 2026-12-15 11:34:45 停止，當時使用者服務管理程序也關閉其他使用者服務並進入 shutdown；沒有證據可判定為單獨手動停止 V5。最後進度寫入於 11:15:52：3,047 個 job `COMPLETE`。停止前快照 `PROGRESS_before_resume_20261216.json` 的 SHA-256 為 `2e157c2dea1a8abed8bbdfc15bd9e0208b6172c37bd57b5731ffc91259bc98cc`。

2026-12-16 10:13 已在同一獨立輸出目錄、同一 commit 與契約啟動 `lem2-v5-reduct-20261216-resume34d.service`。它先重讀並驗證既有 checkpoint，重複事件不能計成新 job。10:13:47 有 3,047 個不重複 job 曾完成；恢復工作仍在進行，不能把此數字當成 50 資料集全部完成。帳號 `Linger=no`，未變更；若所有使用者工作階段結束，服務可能再次停止，須檢查 checkpoint 與狀態後恢復。

為避免 SSH 工作階段關閉時使用者服務管理程序再次結束，已在本機啟動有界的 SSH 工作階段保留程序，僅維持已授權帳號的登入並查詢此 V5 unit 狀態；不啟動、停止或修改服務。它在 unit 結束或最多約 8 小時 15 分後退出，密碼不寫入磁碟。2026-12-16 10:20 已確認 Spark 使用者有額外登入工作階段且 `Linger=no` 不變。此機制仍依賴本機、網路與 SSH 連線持續可用，並非持久性保證；本機狀態記錄為 `C:/Users/user/.codex-stable/worktrees/lem2-v5/spark-session-hold-20261216.json`。

## 科學檢查

首次真實資料獨立驗證為 Iris、seed 1、80_20、SOURCE、FULL、F2。三個 client 的完整候選集合均與凍結版窮舉一致，最小基數分別為 3、4、1；這只是三個範圍的檢查，不能外推至整個佇列。證據為輸出目錄的 `FIRST_REAL_INDEPENDENT_VALIDATION.json`，SHA-256 `a24d1dcf26848ed5d0eaa768e7c8ea84da28bb82dfef7eafe68fd456e9298684`。

另一個 Iris、seed 1、64_16_20、SOURCE、FULL、C1 案例，其完整候選集合、5 條規則的順序與條件、support、逐筆預測、candidate coverage／conflict／no-rule，及六種策略的 accuracy、balanced accuracy、macro F1 均與凍結版一致。證據為 `REAL_C1_PIPELINE_PARITY.json`，SHA-256 `11c85675dff81e3a7a8705ed9b0ed85c834f689de91a4bd4d2867183d1cbdf41`。這不是正式驗收，也不代表其他資料集或 F2/F1/F3/F4 已通過完整規則及預測驗收。

另選取 10 個不同資料集、涵蓋 C1/F1/F2/F3/F4 的已完成 SOURCE／80_20 工作，以適用的 F4 預算、否則 F2 預算核對；共 14 個 scope 的完整候選集合均通過凍結版獨立窮舉。這是刻意選取的小型診斷樣本，並非隨機抽樣或全量驗收。證據為 `DIVERSE10_REAL_REDUCT_VERIFICATION.json`，SHA-256 `1fb7bcaa24a14d76cad5cde287a518b8c071523f4a8fe0bd2d23c0ac6116b30a`。

## 正式驗收阻擋

2026-12-15 與 12-16 的唯讀檢查均顯示 Docker 預設 endpoint 回覆 permission denied；既有正式 Docker launcher 無法使用目前帳號啟動。輸出目錄保留 `FORMAL_ACCEPTANCE_PREFLIGHT.json`，狀態為 `BLOCKED`，SHA-256 `ae65868437bf190ef63d0e146f223932bc17289564205d1f0d3de74c09f05f5e`。V5 尚未建立可替代既有正式 gate 的獨立驗收憑證，V3.1 原有六筆 parity 差異仍未釐清。不得把本次原生服務或診斷測試宣稱為正式驗收通過；未使用 sudo、未修改權限或啟用 linger。
