# Federated PRISM

[English](README.md) · [演算法擴充說明](docs/algorithms.zh-TW.md)

本專案將 lung 工作站保存的 custom PRISM 與實驗定義，整理為共用前處理、本地規則訓練、
穩定 Union 聚合、FIRST_MATCH 預測及測試集評估流程。介面為未來演算法預留擴充方式，
不假設所有演算法都具有相同規則語意。本 repo 不宣稱完整重現任何一篇論文，也不將 PRISM 說成 DRSA 的延伸。

**來源補齊（2026-11-29）：**原始 adapter、簡化熱力圖彈窗及獨立 HE viewer 已依原始位元組
保存於 `sources/original/`，附來源 manifest 與歷史驗證證據。來源 ZIP 的 SHA-256 為
`8576870a78a258a9118b1cb538f5f1227964fc16df8e58633322a796e61dc0b0`。
指定版本的第三方 PRISM 沒有明確授權，依原包限制不納入；框架的 `github` backend 仍停用。
補回 adapter 檔案不代表兩個 backend 已完成可執行與等價驗證。

執行 `python open_original_popup.py` 可開啟原本的**簡化熱力圖彈窗**，預設讀取合成示範資料。
讀取既有結果可用單行指令：
`python open_original_popup.py --results /完整路徑/train_80 --dataset pima --clients 10 --bins 7`。
`python open_original_popup.py --preview /tmp/prism-preview.png` 可不開視窗直接出圖。
既有 `open_popup_simple.py` 仍是框架的 CSV 表格檢視器。
熱力圖另安裝 `requirements-popup.txt`；桌面需具對應 Python 的 Tk 套件與中文字型。
此 repo 不包含完整實驗結果或真實資料集。詳見[來源整合說明](docs/source-recovery.zh-TW.md)。

## 流程與結構

```text
有標頭 CSV → 完整案例清理 → train/test 與 client 分配
  → 僅用訓練資料建立等寬／HE → 本地 custom PRISM
  → 保序 Union 並保留所有來源 → FIRST_MATCH 與訓練集多數類別備援
  → 分類、coverage、完整 IF 衝突及預測歧異評估
```

```text
federated_prism/
  datasets.py                CSV 清理、標籤與來源指紋
  partitioning.py            切分、client 分配與歷史索引匯入
  preprocessing.py           訓練集等寬／經驗 CDF HE
  equal_width.py             原工作站等寬核心，內容不變
  algorithms/               介面、custom adapter／核心、缺件的 GitHub 保留位置
  aggregation.py            保序 Union、精確識別、來源及 IF 衝突
  inference.py              原 FIRST_MATCH，內容不變
  evaluation.py             shared-test 評估
  experiments.py            設定展開、執行與指紋續跑
experiments/configs/        smoke、工作站驗證與歷史設定紀錄
experiments/verify_workstation.py
visualization/popup.py      新建 CSV 摘要檢視器
examples/                   合成資料與小型摘要
tests/                     回歸 fixture 與測試（目錄為 tests/）
docs/                       來源、資料目錄、驗證紀錄及擴充說明
run_experiment.py           VS Code／終端實驗入口
open_popup_simple.py        VS Code／終端彈窗入口
```

## 環境與啟動

驗證使用 **Python 3.12.3**、NumPy 1.26.4、pandas 2.2.3、scikit-learn 1.5.2、SciPy 1.17.1。
程式語法需求為 Python 3.11+；`pyproject.toml` 允許的其他套件組合尚未做回歸驗證。
`requirements.txt` 固定本次驗證的科學運算套件版本。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e .
python run_experiment.py
python run_experiment.py --config experiments/configs/smoke.json
python -m unittest discover -v
```

VS Code 開啟 repo 資料夾，以 **Python: Select Interpreter** 選取環境後，
開啟 `run_experiment.py` 並按 **Run Python File**，只執行兩項 smoke 工作。
`open_popup_simple.py` 可同樣啟動範例彈窗。設定中的相對資料、分割索引、輸出與設定檔路徑，
以及資料讀取函式中的相對 CSV 路徑，都以 repo 根目錄為基準，不依賴啟動時的 cwd。

## 設定與資料

複製 `experiments/configs/smoke.json` 後修改，例如：

```json
{
  "datasets": [{"name": "my_data", "csv_path": "/path/to/data.csv", "target_column": "target", "drop_columns": ["id"], "categorical_columns": ["nominal_code"]}],
  "clients": [3], "bins": [4], "seeds": [42], "train_fractions": [0.8],
  "backends": ["custom"], "methods": ["equal_width", "histogram_equalization"],
  "workers": 1, "stratify": false,
  "parameters": {"custom": {"min_coverage": 1}}, "output_dir": "results/my_run"
}
```

各 list 維度形成笛卡兒積，總工作數由設定計算，不自動啟動完整網格。
`workers` 控制 process 數；執行時顯示成功數、失敗數與耗時。至少完成兩項未使用快取的工作前，
ETA 顯示 `unknown`，之後以整體完成速率估計，並非依各資料集效能預測。重複工作會被拒絕；
大型網格必須由使用者自行指定設定。

CSV 必須明確指定標頭及 target。清理沿用原通用 loader：字串去前後空白，辨識 `?`、空字串、
pandas 預設缺值等標記，僅在整欄所有非缺值都可轉數字時轉型，再刪除保留欄位中有缺值的資料列。
標籤轉成字串，不重新命名或二元化；不刪重複資料。`categorical_columns` 可明確將數字編碼的類別欄
保留為字串，例如 CTG 的 `Tendency`。清理及標籤處理在切分前完成，沒有學習式缺值填補。

新切分使用 `train_test_split(test_size=1-train_fraction)`，可選 label stratification；
client 分配使用 `default_rng(seed).permutation(train)` 後 `array_split`，client 大小盡量相等，
不另外依類別分層，至少需要兩個非空 client。舊獨立 splitter 限制 2–5 clients；整合版放寬為任意
有效數量，原本有效數量的亂數操作不變。

精確重用歷史切分時，設定頂層 `partition_path`，JSON 內容為清理後資料列的 `train`、`test`、
`clients`，可另含 `unused`。程式驗證所有資料列分配、集合互斥、client 數及訓練比例。
歷史批次使用的固定 shared-test／訓練子抽樣排程**不由新 splitter 重建**，應匯入原索引。
`historical_defaults.json` 僅供參考，不能直接執行：clients／bins 2–20、seeds 38–42、80% 訓練、
不分層、custom minimum coverage 1、兩種前處理及六 workers。安全的可執行預設為 smoke 設定。

`docs/datasets.json` 保存五個新增資料集的本機路徑、CSV SHA-256、欄位順序、nominal 欄位、
UCI 來源 URL／DOI、封存的授權聲明、下載時間及來源指紋，不含樣本資料。
工作站既有 CSV 位於 `/home/lung/prism_runs/he_20261119_141959/data/<dataset>/clean.csv`，
設定絕對路徑即可使用，不必移動歷史檔。其他機器可依目錄中的原始 archive URL 取得資料，
依來源格式與欄位順序完成各資料集專用擷取，再匯出有標頭 CSV；精確重現時須核對指紋。
runner 不自動下載資料、不猜測試算表欄位角色；API 鏡像與原始 archive 的數值可能不同。
舊資料仍在 `/home/lung/prism_runs/legacy_he_20261119_152533`，此次沒有重新核實舊資料集的授權與擷取。
repo 僅附自產合成資料。

## 前處理與 backend 定義

**等寬：**依所有訓練 clients 的 numeric min/max 以 `linspace` 建立邊界。內部分界相等值進較高箱，
測試資料超出訓練範圍時進兩端箱；訓練常數欄位固定為箱 1。nominal 欄位保持字串。

**HE（`histogram_equalization`）：**只用選定訓練列建立經驗 CDF：
`F_train(x)=count(train <= x)/n_train`，包含重複值的計數。訓練與測試共用同一 CDF，
再於 [0,1] 等寬分箱，內部分界相等值進較高箱，`u=1` 留在最後一箱；訓練常數欄固定為箱 1。
這不是依 rank 分配的 quantile／equal-frequency 分箱。目前批次實作會集中訓練數值以擬合 CDF，
並非具隱私保證的分散式 HE 協定；未啟用 equal-frequency 方法。

**custom：**保留 strict-purity、逐類別 separate-and-conquer PRISM。候選條件先最大化精確類別機率
（`Fraction`），再比較 target-positive support，維持原 deterministic tie 順序。只移除已覆蓋的正例，
負例保留；每條 conjunction 的每個 attribute 最多用一次。無法形成純規則時丟棄候選並停止該類別。
`min_coverage` 是選條件時的正例支持門檻，不是訓練後篩選；單類別 TRUE 規則維持原行為。
規則類別、順序、停止診斷與剩餘樣本 support 皆保留。

**GitHub：**原 adapter 已補回至 `sources/original/project/github_prism_adapter.py`。
manifest 指定 Brett-Kennedy/PRISM-Rules 的 commit
`43ba1c7e352118629b73ba41f17a286dc07e67e0`。預設參數為
`min_coverage=10`、`min_prob=0.75`、上游 `nbins=3`；歷史證據記錄以可逆 token 避免箱號重分箱。
第三方程式本體與上游 README 依原包授權限制未納入，框架 backend 因此仍停用。
此次沒有重新執行歷史 GitHub 測試或宣稱兩 backend 等價。詳見 `docs/NOTICE.md`。

## 規則格式與預測

backend 介面涵蓋 `fit_local`、`predict`、`export_rules`、`supports_common_rules`。
`RuleExport` 在語意可完整保留時提供共用 equality-conjunction 規則，另保留獨立的 native export 與
backend metadata。參見[中文](docs/algorithms.zh-TW.md)／[英文](docs/algorithms.md)擴充說明。
未來不同語意的 backend 可不提供共用格式；本 Union 流程會拒絕這類輸入，不改寫其語意。
本次沒有新增其他學習演算法。

global `rules.json` 保存原條件順序、THEN `label`、首個來源的 `support`、`rule_id`、`order`、
前處理指紋及所有 `sources`。每個來源都保留 client ID、local rule ID、個別 support 與 native rule。
`local_exports.json` 另存所有本地 native 規則、backend、參數、前處理狀態及 custom 診斷。
Union 依 client／本地規則到達順序，保留第一個相同完整 IF+THEN；不加總 support，個別 support 存於來源中。
相同 IF、不同 THEN 仍保留不同規則。IF 識別包含 attribute、operator、型別與精確值，以及完整前處理狀態
SHA-256，沒有近似數值 key，可區分不同邊界與 CDF 版本。
FIRST_MATCH 採第一條明確命中規則；未命中時以全體訓練資料多數類別備援，同票依字串排序。
本地模型評估則使用該 client 訓練多數類別備援。

## 結果與分母

`summary.csv` 每個要求的工作一列，包含失敗。成功列標示 backend、設定、指紋及結果資料夾。
`result.json` 保存指標；`predictions.csv` 保存清理後測試列原索引、真實類別、預測、明確命中狀態及
第一個 global rule ID（`-1` 為備援）。`target_coverage.csv` 保存各類別分子與分母。
`partition.json`、`preprocessing.json`、`rules.json`、`local_exports.json`、`local_metrics.json`、
`conflicts.json` 可追蹤來源。CSV 空值／JSON `null` 代表不適用。

| 指標 | 定義／分母 |
| --- | --- |
| Accuracy | 預測正確筆數／全部 shared-test 筆數，包含備援 |
| Balanced accuracy | shared-test 中實際存在類別之 recall 平均 |
| Overall Coverage | 至少一條明確規則命中筆數／測試總數；備援不算命中 |
| Target Coverage（y） | 真實為 y 且至少被一條 THEN=y 命中的筆數／真實為 y 的測試筆數；不受 FIRST_MATCH 贏家影響，零分母為 null |
| 規則 IF 衝突 | 相同完整 IF、不同 THEN；`conflict_ratio`＝衝突 IF 群組／全部相異 IF 群組 |
| Shared-IF 衝突比例 | 衝突 IF 群組／由多個 client 支持的 IF 群組；零分母為 null |
| 預測歧異 | 同時被不同 THEN 規則命中的測試筆數／全部測試筆數；可來自不同 IF，與 IF 衝突分開統計 |
| Local Accuracy | 各 client 本地模型在**同一份 shared held-out test**上的正確率，備援取該 client 訓練多數類別 |

`local_mean_accuracy_shared_test` 是上述本地正確率平均，不代表各 client 自身資料分布的表現。
本次未新增 client 自身分布的測試集。

## 續跑與彈窗

續跑核對語意設定（含 CSV/schema、backend 參數及切分選擇）、CSV 內容、外部 partition 內容、
framework 全部來源程式指紋、Python 與套件版本。結果以內容指紋分資料夾，成功 completion 保存每個
artifact 的 hash；遺失或修改會重算。workers／輸出位置不影響模型語意。
舊批次快取不會自動套用；原 runner 與快取仍可留在原處使用，未提供新舊快取轉換。
不要同時以兩個 process 向相同輸出目錄啟動完整 runner。

```bash
python open_popup_simple.py
python open_popup_simple.py --results /absolute/path/to/results/summary.csv
python open_popup_simple.py --results /home/lung/prism_runs/he_20261119_141959/views/equal_width/train_80/cardiotocography/models.csv
```

新 viewer 將有標頭 CSV 顯示為可捲動表格。需安裝對應 Python 的系統 Tk 套件（通常為 `python3-tk`）及
繁體中文字型（例如 `fonts-noto-cjk`），並使用圖形桌面或 SSH X forwarding。可用 `--font` 換字型。
預設開啟 `examples/summary.csv`，大型結果仍讀外部路徑。此入口是表格檢視器；原簡化熱力圖另由 `open_original_popup.py` 開啟。
先前驗證涵蓋 CSV 解析與 Python 編譯；此次另驗證原彈窗離線出圖，未進行人工 GUI 互動驗收。

## 驗證、可重現性及限制

```bash
python -m unittest discover -v
python -m experiments.verify_workstation --bundle /home/lung/prism_runs/he_20261119_141959
```

第一項可攜測試對照以原模組產生的合成 baseline，檢查規則內容／順序／support、custom 診斷、逐筆預測、
來源保留、零分母、衝突與歧異區分、訓練限定轉換，以及變更設定／損毀 artifact 後的快取失效。
第二項限定工作站，讀取兩個 CTG 歷史模型（10 clients、7 bins、seed 38、1700 訓練／426 測試），
先核對歷史 artifact hash，再逐項比較本地／global 規則、來源、逐筆預測、target coverage、
分類／IF 衝突指標與 shared-test Local Accuracy。
等寬：461 條本地／311 條 global，accuracy 0.8685446009389671，14 個 IF 衝突群組。
HE：390 條本地／319 條 global，accuracy 0.8262910798122066，3 個 IF 衝突群組。
兩者 Overall Coverage 都為 1.0。僅做代表性驗證，沒有重跑網格。
機器可讀驗證紀錄位於 `docs/validation.json`。

client 數限制放寬與明確 categorical schema 是有意的整合變更。custom 核心、等寬核心、FIRST_MATCH
與保存來源內容逐位元相同。原 adapter 與 GUI 已補回來源及版本證據，仍缺第三方執行本體／明確授權；
兩 backend 等價性及 GUI 人工互動驗收仍未完成。未包含各資料集專用擷取器或固定測試集的訓練子抽樣產生器。
不宣告未知第三方 backend 的授權。本專案是模擬聯邦批次流程，不提供部署協定或隱私保證。

Git 不納入環境、cache、大量逐模型產物、原始資料、歷史結果、權重或壓縮檔；
`sources/original` 例外保存小型歷史驗證證據（含合成出圖）與選定 audit 原始程式；
沒有刪除舊實驗資料。歷史入口維持原位置；`docs/source_manifest.json` 保存來源指紋，供日後補回完整版本。



## 補回的原始來源

本文先前提到 adapter／GUI 缺件，指工作站舊快照；目前 `sources/original` 已補回這兩項，仍缺第三方執行本體。獨立 HE viewer 保留歷史路徑，僅保存來源，尚未接上新 runner。
