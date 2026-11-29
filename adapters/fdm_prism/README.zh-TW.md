# PRISM_Lung 的 FDM API v1 Adapter

[English](README.md)

此獨立 Wheel 透過 FDM Entry Point 註冊 `prism`，使用 `xinwen0317/PRISM_Lung` 的 **custom** backend，固定版本為 `1bc47e0f0849afba1217cac49b87f73b9d3fa887`。沒有實作尚未提供的第三方 GitHub backend，也不宣稱重現某篇完整論文。不修改 FDM Core 或凍結的 LEM2 結果。

## 安裝與執行

使用 Python 3.12 的獨立虛擬環境。PRISM_Lung 完整追蹤快照已放在 `vendor/PRISM_Lung`，包含原始碼、測試、說明與合成範例；不含其 .git、虛擬環境、真實資料或執行結果。`federated-prism` 直接由這份原始碼安裝。

Jimmy 只需要 Clone 這個 FDM 分支，不必另外取得 PRISM_Lung 存取權。原始來源版本仍保留在 PROVENANCE.json，方便追溯。

```bash
git clone --branch feature/prism-adapter https://github.com/Jimmy0307/LEM2.git fdm-prism-review
cd fdm-prism-review
python3.12 -m venv .venv
.venv/bin/python -m pip install -r adapters/fdm_prism/vendor/PRISM_Lung/requirements.txt
.venv/bin/python -m pip install -e adapters/fdm_prism/vendor/PRISM_Lung
.venv/bin/python -m pip install -e '.[test]' -e ./adapters/fdm_prism
PYTHONPATH="$PWD" .venv/bin/fdm algorithms
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q \
  tests/test_federated_decision_making_package.py adapters/fdm_prism/tests
```

命令從 FDM repository 根目錄執行。修改 case JSON 的 `algorithm` 為 `prism`，設定支援的 scenario 與 PRISM 專用參數。範例只包含合成資料；真實資料必須明訂 CSV、target 與 features。結果寫入獨立 FDM 目錄，不轉換或混用舊 PRISM／LEM2 Checkpoint。

Adapter 固定執行套件版本，並遞迴核對 `federated_prism` 全部 Python 原始碼 hash。即使套件版本未變，程式遭修改也會在 Checkpoint 身分／續跑核對前拒絕執行。升級需重新驗證並版控 Adapter。可建置 Wheel，不將工作站路徑寫入套件。

## 範例實際跑哪些設定

| 設定 | 本次範例 |
| --- | --- |
| Dataset | 60 列合成資料 |
| Features | `x`、`z`、`category`，明訂 3 欄 |
| Seed | **只有 38**，不是 Seed 1–42 |
| Split | `64_16_20`，與 `60_20_20` 不同 |
| Clients | CLI 聯邦情境固定 3 個；集中式 1 個 |
| 前處理 | equal_width、3 bins、min_coverage=1 |
| 單一 case | FED_IID、PRISM |
| 批次 manifest | 4 個 Scenarios × PRISM／majority，共 8 個模型 |

`case.json` 執行一個模型。驗證八模型批次、續跑與四組配對比較：

```bash
.venv/bin/fdm batch --manifest adapters/fdm_prism/examples/jobs.json --output outputs/prism_review
.venv/bin/fdm batch --manifest adapters/fdm_prism/examples/jobs.json --output outputs/prism_review
.venv/bin/fdm compare --results outputs/prism_review --baseline majority --csv outputs/prism_review/paired.csv
```

預期：`prism` 顯示 AVAILABLE、39 項測試通過；首次批次 8 個 SUCCESS，再次執行 8 個 SKIPPED_VERIFIED，比較產生 4 組配對。這是整合驗收，不代表已重現歷史 PRISM 或完成 188 Dataset／42 Seeds。正式 Benchmark 需另行審定資料、Features、Seeds 與 Split，不混用不同切分的配對結果。

## 介面與內容保留

支援 CENTRALIZED、FED_IID、FED_A05、FED_A01。FDM 提供訓練資料及有順序的 clients；Adapter 核對 client 列的多重集合與 train 一致，不自行切分。集中式訓練一個模型，聯邦需至少兩個真實 client 模型。

參數：`bins`（整數 >=2，預設 4）、`method`（equal_width／histogram_equalization，預設前者）、`min_coverage`（正整數，預設 1）、`categorical_columns`（明訂數字編碼的名目特徵，預設空）。FDM 讀取明訂欄名的 CSV，不會自動執行舊 PRISM 的字串正規化／complete-case loader；跨框架比較前需準備相同、可追溯的資料列。拒絕缺值、非有限數值及未知參數，不套用 LEM2 約簡或投票法。Predict 只接受明訂 features，不接觸 target。

直接重用 PRISM_Lung 的 SharedPreprocessor、CustomPRISM、穩定 UNION 與 FIRST_MATCH。離散化與 HE 只由訓練 clients 擬合；HE 會集中訓練數值，屬離線模擬，不是隱私保護協定。保留 min_coverage 語意、本地規則順序與 support、UNION 首次出現順序、完整來源記錄，以及訓練多數類 fallback。

FDM 的切分、分層 IID 與 Dirichlet 分配，與 PRISM 原本未分層 splitter 不同。因此相同 seed 不代表重現歷史 grid。對照測試會給兩者完全相同的 train、clients、test 列；切分差異另由 FDM receipt 記錄。

輸出包含所有命中規則的候選類別及明確規則 coverage。FDM 的 `conflict` 指測試列上命中多個類別，並非 PRISM 相同 IF 的衝突比例。原始 IF 衝突、規則、各 client native export 與前處理狀態保存在 `model_diagnostics`。Fallback 不算規則 coverage；只使用 FIRST_MATCH，test 標籤僅在 fit 完後評估。

## 驗證與交接

測試比對原 PRISM 直接執行與 Adapter 的有序規則、support／來源、前處理、逐列預測、coverage／candidates、分類與 IF 衝突指標。另驗證無洩漏、錯誤輸入、依賴漂移、Wheel 註冊、batch／續跑及 majority 比較。實際通過項目與限制見 VALIDATION.md。

不替 PRISM_Lung 或 FDM 指定新授權；第三方未提供的 backend 仍停用。公開再散布前須由維護者確認權利。不要提交原始第三方資料、憑證、環境或大量結果。

PR 目標為 `research/modular-platform-handover-20261123`，由合作者審查；此整合不代表已合併或完成大型 Benchmark。

若也要在原始碼 checkout 中使用舊 LEM2 引擎，執行 `PYTHONPATH="$PWD" .venv/bin/fdm algorithms`。純 Core Wheel 未提供 legacy engine 時，LEM2 顯示 MISSING_ENGINE 是預期行為，PRISM 可獨立執行。

## 直接修改內附演算法

在本分支修改 `vendor/PRISM_Lung/federated_prism/` 即可；`sources/original` 保留作為原始證據。審查改動後，明確更新來源 hash 並重新驗證：

```bash
.venv/bin/python adapters/fdm_prism/tools/source_pin.py --write
(cd adapters/fdm_prism/vendor/PRISM_Lung && ../../../../.venv/bin/python -m unittest discover -v)
.venv/bin/python -m pytest -q tests/test_federated_decision_making_package.py adapters/fdm_prism/tests
```

更新 hash 只記錄修改後的內容，不等於證明演算法結果一致。Commit 前須檢查 Diff 與對照測試。Pin 改變會產生新的 Checkpoint 身分，舊結果保留；若刻意修改演算法，需版控並說明新方法，不能宣稱結果不變。修改來源後須重新建置 Wheel。
