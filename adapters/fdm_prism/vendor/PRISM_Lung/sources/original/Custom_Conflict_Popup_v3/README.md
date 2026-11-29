# PRISM 衝突與 Coverage 分析視窗：外部 CSV 版

## Local Accuracy（保存的本地模型，共同測試集）

新 `local_accuracy_<時間戳>/views/train_XX/` 可提供 `local_accuracy_index.json`。
Attribute Client 表會顯示正確筆數／測試總筆數及 Local Accuracy，並列
有效 Client 數、等權 Local 平均、同一測試集 Global Accuracy 及
Global−Local 差距（百分點）。部分有效時明確標示有效數／C，不視為全Client平均。
沒有證據的舊資料夾顯示 N/A，不會即時重訓或借用 Global 規則。

Local 使用各自原規則順序 first-match，未命中使用該 Client 訓練多數類別，
票數平手採標籤字典順序。每個 Client 使用同一 global bins 與 global test，
這是 shared-test evaluation，不代表各Client自身分布的測試表現。
請開新結果內 `open_popup.py`；dataset／比例／C／bins／seed 切換會同步更新。

## 多變量分析與逐 Client 分箱

新分析資料夾 `multivariate_conflicts_<時間戳>/views/train_XX/` 保留原熱圖、
Coverage、全域分箱及舊迴歸連結，另加 `multivariate_link.json` 和
`client_bins_index.json`。開新結果內的 `open_popup.py` 可直接載入。

「迴歸分析」對新結果提供 Client 數／設定 bins／訓練量／分箱特徵四頁；
主圖是固定其他設定的逐模型實測散點與同批散點的未調整線性參考；
既有四比例條件模型移至獨立「模型比較」頁，不與實測主圖混畫。完整類別主效應容許非線性；
二次曲線及交互作用另列敏感度。某個特徵共線或缺IQR不會停用其他頁。

「Attribute 分箱明細」上方列實際 Client ID、訓練筆數與占比，依當前seed
顯示，不跨seed平均。可選全部 clients 合計或指定 Client 查看原global
edges內的筆數；沒有為Client重新切箱。缺索引時只顯示可核對總筆數，
不平均分攤全域counts。主視窗切換來源／dataset／C／bins時，已開啟的新
明細視窗會同步上下文；切seed即時更新。全域IQR與CV不因選Client而變動。
舊結果沒有新索引時仍使用原明細與迴歸功能。

## 2026-11-12：保存模型補算與迴歸入口

新增「迴歸分析」按鈕，讀取獨立補算結果，不在查看器 fit 模型或訓練 PRISM。
先開 `run_preview.py`，再選擇新結果中的 `views/<來源批次>/train_XX/`。
該資料夾須同時保留兩份原摘要 CSV、Target CSV、Attribute JSON 與
`regression_link.json`；迴歸連結指向同批分析的逐模型表與已保存計數迴歸。
子視窗可選 dataset 及訓練比例；ALL 表示同一固定測試批次四比例的比較，
不合併其他歷史批次。顯示箱數 CV／衝突散點、基準與擴充模型的留 seed
預測誤差、有效模型數／seed 數、排除原因及固定控制條件。
舊資料沒有迴歸連結時明確顯示未提供，原功能仍可使用。

低訓練比例可增加非負整數 `unused_rows`：核對
`train_rows + test_rows + unused_rows == cleaned_rows`；舊 CSV 未提供時預設 0。
不要把 cleaned_rows 改成實際訓練＋測試量來通過檢查。

補算入口位於專案 `audit/coverage_conflict_tools_20261112/run_all.py`。
使用 `/home/xinwen/projects/federated_prism_project (2)/project/.venv/bin/python`，
每次執行建立新時間戳結果；讀取原邊界與精確保存的索引，不重新 fit 分箱。
完成後的 REPORT.md 第一頁提供實際可選資料夾。續跑用該新結果的 run_all.py
搭配 `--resume <同一結果路徑>`，先核對來源與程式指紋。
這些都是探索性關聯，五個 seed 不支持把不同設定當成獨立病人的顯著性推論。

## Attribute 分箱明細

選好 dataset、client 數與設定 bins，再按「Attribute 分箱明細」。
這個子視窗使用開啟時選定的設定，並可切換 seed。若主視窗換設定，請重新開啟明細。
逐欄位顯示類型、實際區間／類別數、非空數、原單位箱寬與相對箱寬；
點選一列可查看各箱邊界、寬度及訓練筆數，包括空箱。
類別欄位保留原類別，寬度顯示 N/A。

### 分箱差異指標

- **箱數差異 CV**：數值欄位的實際非空箱數之母體標準差除以平均值。
  例如 3、3、3 的 CV 是 0；1、3、5 的平均也為 3，但 CV 約 0.544。
  類別欄位的有效類別數單獨展示，不混入此指標。
- **相對箱寬 CV**：先算每個數值欄位的「非空箱平均寬度 ÷ 該欄位原始訓練值 IQR」，
  再對這些相對寬度算 CV。IQR 是第 75 百分位減第 25 百分位。
  欄位 IQR 缺失、為 0、無非空箱或非空箱均為零寬時，該欄位顯示 N/A；
  任一數值欄位無有效相對寬度時，不顯示整體相對箱寬 CV。
- 兩種 CV 都須至少兩個有效欄位、且平均大於 0。這兩個指標描述不同現象；
  即使箱數相同，相對箱寬仍可能不同。等寬分箱若除以全距，比例通常等於 1/k，
  在相同 k 下會消除欄位間差異，因此此處不採用全距作分母。
- 這些是描述性統計。和衝突比較時請固定資料集、訓練量與 client 分配，
  並控制平均非空箱數；相對箱寬也可能反映原始分布或極端值。

### 明細資料來源

在原本兩份 CSV 的同一個結果資料夾放置選用的 `attribute_bins_by_model.json`。
目前附帶的舊 CSV 不含逐欄位資料，預設會顯示「未提供」。
實驗端須從同一個已訓練模型的實際分箱邊界與訓練命中計數匯出；
如果保存了邊界及每箱筆數，可以直接整理，不需重訓。
若有不同訓練比例，請各自在對應比例的結果資料夾保存明細。

以下只示範 JSON 格式，內容是合成資料，不是實驗結果：

```json
[
  {
    "dataset": "pima",
    "backend": "custom",
    "clients": 5,
    "bins": 3,
    "seed": 38,
    "attributes": [
      {"name": "numeric_example", "kind": "numeric",
       "edges": [0, 10, 20, 30], "counts": [100, 0, 514], "train_iqr": 5},
      {"name": "category_example", "kind": "categorical",
       "categories": ["A", "B", "C"], "counts": [340, 274, 0]}
    ]
  }
]
```

`dataset/clients/bins/seed` 須對應該資料夾的成功 custom 模型；
不分箱的模型使用 `"bins": null`。每個模型只出現一次。
`edges` 必須是有限且非遞減的實際邊界，長度比 `counts` 多一；
依原本的分箱規則計數，保留零筆的區間。端點表只顯示邊界，不推測端點包含規則。
`categories` 與 `counts` 等長且順序對應。筆數使用同一模型的合併訓練集，
不要用測試集，也不要把各 client 的非空箱數相加。
`train_iqr` 是選填，應從同一批分箱前訓練資料計算，並固定百分位數算法。
缺少 IQR 時仍可看箱寬與箱數，不推填相對箱寬。

本版不再內嵌實驗數據。只讀已保存結果，不訓練模型、不重新分箱。
延續原介面：中文、綠黃紅熱力圖、黑白選取框、條件趨勢與 local 資料量。
新增指標名稱依要求顯示為 **Overall Coverage** 與 **Target covarage**。
Target 可選類別；兩者都顯示跨有效 seeds 的平均、sample SD 與有效 seeds 數。

**隨附的舊實驗 CSV 尚無 Coverage 統計。本版不會捏造數字；這兩項會顯示未提供／灰格。**
原附帶資料仍保留；2026-11-12 新增獨立補算入口（見文首），可讀取專案已保存模型。
補算不修改訓練程式。

## 第一次使用

請解壓整個資料夾，保留 run_preview.py、csv_data.py 和 data/ 在同一位置，不要只複製 run_preview.py。

data/ 包含 models.csv、summary_by_configuration.csv，以及只有表頭的 target_coverage_by_model.csv。
在 VS Code 開啟 run_preview.py，選專案 Python 環境，按 Run Python File in Terminal。
預設讀取「程式所在目錄/data」，不依賴終端機的目前工作目錄。
隨附真實 custom 資料：4410 個成功模型、882 個五 seed 設定。

套件：matplotlib。若尚未安裝，執行 python -m pip install -r requirements.txt。

Ubuntu/WSL 若缺少 Tkinter 或中文字型：
sudo apt install python3-tk fonts-noto-cjk fontconfig
fc-cache -f

Tkinter 套件需對應使用的 Python 版本；WSL 需要 WSLg 等桌面顯示。
Windows 官方 Python 通常已附 Tkinter，會優先選微軟正黑體等可用字型。

## 未來更新資料

方法 A：以新實驗結果取代 data/ 內兩份同名 CSV，按視窗「重新載入」。
方法 B：按「選擇資料夾」，指定新報告目錄；裡面須有兩份同名 CSV。
方法 C：使用命令列指定來源：
python run_preview.py --data-dir "/你的實驗報告目錄"

也可修改 run_preview.py 開頭的 DEFAULT_DATA_DIR。

請一起更新 models.csv 與 summary_by_configuration.csv，保持欄位名稱和統計定義相容。
若有 Target 統計，也要一起更新或移除舊的 target_coverage_by_model.csv，避免混用批次。
不須修改程式裡的 client/bin 上限或 dataset 清單。

- Dataset 從 CSV 自動建立，新 dataset 不需要寫進程式。
- Client/bin 值從成功模型自動建立，不固定 2～10／2～20。
- 不連續值也支援，例如 bins 2、5、10、30；拉桿依序選取實際值，不補出中間數據。
- Seeds 數由實際資料決定，不固定五個；SD 由逐模型資料重算核對，單一 seed 的 SD 為 N/A。
- bins=N/A／NA／空白會視為不分箱並停用拉桿。同一 dataset 不可混合數值 bins 和 N/A，請分開實驗。
- 從已出現的 client/bin 值組成熱力圖；缺少組合標灰，顯示尚無資料，不補為零。
- 大矩陣會減少座標刻度和非選定格子的文字，選定格子的細節仍在左側顯示。
- 載入失敗保留目前畫面，不用錯誤 CSV 取代已驗證的資料。

CSV 只是保存結果。擴大上限仍須先用實驗程式訓練新增設定，視窗不會靠拉桿產生新結果。
目前以 dataset/client/bin/seed 識別模型。若之後另加訓練比例等變因，應分開報告目錄，或先擴充 schema；不能把相同識別的不同實驗直接混合平均。

## 接受的 CSV

使用目前 expanded_conflicts 輸出的 models.csv 與 summary_by_configuration.csv 格式。
可使用包含兩 backend 的原始檔，讀取器只納入 backend=custom；也可使用已篩選但保留欄名的 custom 檔。
資料不會寫回來源 CSV。

- models.csv：至少包含 dataset、backend、clients、bins、seed、status、conflict_groups、conflict_ratio、shared_IF_groups、full_IF_groups、global_rules、original_rows、cleaned_rows、train_rows、test_rows。
- summary_by_configuration.csv：至少包含 dataset、backend、clients、bins、successful_models，以及 conflict_groups／conflict_ratio／shared_IF_groups 各自的 _mean、_sample_SD_ddof1 欄位。
- Local 詳細摘要使用 local_training_rows_min、local_training_rows_max、local_training_rows_mean、local_actual_classes_min、local_actual_classes_max。未提供的欄位顯示「未提供」，不推填個別 client 的實際筆數。
- client_records 若有提供，會核對實例數與 local 平均加總。
- 分母為零時 conflict_ratio 留空或 N/A，不改成零。

逐模型數據是平均與 SD 的核對依據。若兩份 CSV 的設定、seed 數、平均或 SD 不一致，會明確拒絕載入。
重複模型、重複摘要和衝突的資料／切分指紋同樣會報錯。
未提供指紋時無法核對該項；這兩份 CSV 本身也不足以證明跨批次演算法版本一致，仍需保留原批次的設定與版本證據。

## 介面

左側可選來源資料夾、重新載入、選 dataset／指標、調整 client／bin。
右側熱力圖呈現全部已載入組合，下方呈現穿過選定格子的兩個條件切片。點擊格子也可選取。
陰影是 sample SD，非信賴區間。原有衝突／共用 IF 指標維持綠色低值、紅色高值，色階對目前 dataset/指標固定；跨 dataset 色階不相同。
Coverage 固定 0～100%，紅色低值、綠色高值；陰影截至 0～100%，數值 SD 本身不截斷。
本地資料量只提供摘要，不是逐 client ID 明細。
增加 clients 與減少 local 筆數同時發生，不能只靠此圖拆開原因。

## 檢查及匯出

python run_preview.py --self-check
python run_preview.py --font-check
python test_csv_loading.py
python run_preview.py --preview figure_preview.png
python run_preview.py --data-dir "/新報告目錄" --preview selected.png --dataset pima --clients 15 --bins 30

preview 只匯出圖表，不是整個桌面視窗截圖；若指定值未出現在 CSV，命令列預覽會選最近的已存在值，實際設定會標在圖上。
視窗的「匯出目前圖表」支援 PNG／SVG。

本環境可驗證 CSV 讀取、統計與繪圖，但沒有桌面顯示，未啟動原生 Tk 視窗。
包含 23 項載入、計算與繪圖測試。擴大參數與 Coverage 測試使用暫存合成資料，不會混入隨附真實 CSV。

## Coverage 定義與資料格式

規則由 training set 產生，評估於同一模型保存的 test set；本版以 union 後的明確 global rules 為範圍。
不可把沒有命中時的 default 類別當成規則覆蓋。IF 中所有 AND 條件都須滿足，並保留原本的邊界、缺值處理方式。

- Overall Coverage = 至少命中一條規則 IF 的測試筆數 / test_rows。THEN 是否正確不影響此指標。
- Target covarage(c) = 真實類別為 c，且命中至少一條 THEN=c 規則 IF 的測試筆數 / 真實類別為 c 的測試總筆數。
- 每筆資料各指標只算一次，不能累加規則支持數。
- 命中 THEN=c 的規則後仍可能被 FIRST_MATCH 的其他規則先選中，因此 Target 不等於 Accuracy 或 Recall。
- 分母為零填空白或 N/A，不能填 0%。某類別有測試資料卻沒有 THEN 為該類別的規則，則為 0%。
- CSV 比例用 0～1，不能填 85 或 `85%`；畫面會轉成百分比。
- 每格先算各模型比率，再將有有效分母的 seeds 等權平均；不合併各 seed 分子／分母。不對類別取平均。
- 不改動原衝突定義、規則、預測策略或資料切分。

### Overall：models.csv 新增欄位

| 欄位 | 意義 |
|---|---|
| overall_test_covered_rows | 至少命中一條明確規則的測試筆數，非負整數 |
| overall_test_coverage | 可選比例；若填寫會核對是否等於 covered_rows/test_rows |

分母直接使用原有 test_rows。缺少 covered_rows 時顯示未提供，不接受只有比例卻沒有分子的資料。
不須為 Coverage 修改 summary_by_configuration.csv：查看器會從逐模型重算。
若摘要額外提供 overall_test_coverage_mean 或 overall_test_coverage_sample_SD_ddof1，則也會核對。

### Target：target_coverage_by_model.csv

每列是一個模型的一個類別，必需欄位：

```text
dataset,backend,clients,bins,seed,target_class,target_test_rows,target_test_covered_rows
```

可選欄位 target_test_coverage：若填寫會核對 covered_rows/target_test_rows。
所有欄位與 models.csv 的模型身分對齊；backend=custom 才納入。
類別是原始標籤的文字形式，不可在不同檔案中任意變成不同代碼。
可以暫時只補部分模型，但對每個已補模型必須保存全部實際測試類別，類別分母加總必須等於 test_rows。
測試中不存在的已知類別也可保存一列 0/0，其比率留空。
重複模型／類別、未知模型、負值、分子大於分母、錯誤比例及類別總量不符都會拒絕載入。
若有 Overall 分子，還會核對全部 Target 分子總和不得超過 Overall 分子。
這些數值檢查不能證明語意正確；必須由原規則與正確測試切分產生統計。

### 在實驗程式接入計算

coverage_metrics.py 提供 compute_test_coverage，依現有 rule matcher 產生的布林命中矩陣計算：

```python
from coverage_metrics import compute_test_coverage

# if_matches.shape = (測試筆數, global 規則數)，dtype=bool。
# if_matches[i, j] 表示測試列 i 是否符合規則 j 的完整 IF。
# rule_classes[j] 是該規則的 THEN；y_test 是真實測試標籤。
overall_fields, class_rows = compute_test_coverage(
    if_matches, rule_classes, y_test
)
model_row.update(overall_fields)  # 再寫入 models.csv，CSV header 也要包含新欄位。

identity = {name: model_row[name]
            for name in ['dataset', 'backend', 'clients', 'bins', 'seed']}
target_rows = [{**identity, **row} for row in class_rows]
# 將全部模型的 target_rows 寫入 target_coverage_by_model.csv，UTF-8 BOM。
```

此段是接入方式，不是完整訓練入口。將函數模組放在實驗程式可匯入的位置，使用現有的 rule matcher，不可重新 fit 分箱或用測試集產生規則。
獨立補算入口會核對同模型的完整規則、測試切分與分箱，不呼叫原訓練入口。
只有兩份摘要 CSV 的資料夾仍無法恢復規則命中，會標示缺少證據。

### Coverage 圖表預覽

```bash
python run_preview.py --preview overall.png --metric overall
python run_preview.py --data-dir "/含 Coverage 的結果目錄" --preview target.png --metric target --target-class ckd
```

不提供命令列參數時仍直接開啟彈窗，可在 VS Code 按 Run Python File。

## 實測散點版分析頁

「實測散點＋線性趨勢參考」每點保留原seed×設定，不先平均、沒有座標jitter。
同批有限散點做OLS直線，只畫在觀察橫軸範圍；旁列固定條件、n、seeds、斜率、
R²及原單位解讀。R²只是這批資料配適程度，不是顯著性或因果證據。
分箱特徵選平均非空箱數、非空箱數變異係數、相對箱寬變異係數；固定訓練比例，
保留全部C/k，明確標示沒有調整其他變量。控制平均箱數／控制設定bins等原結果
在「控制其他變量」頁列出，含控制項、估計變化、留seed MAE及限制。
「模型比較」保留四條原估計線：逐設定圓形、二次三角形；基準實線大空心標記，
交互作用虛線小實心標記，標題註明全部四比例及標準化平均範圍。
修改後請關閉舊Python視窗，再Run原批次open_popup.py；舊視窗不會熱載入程式碼。

## 等寬／等頻配對熱力圖

新配對結果的 `open_popup.py` 使用本目錄的正式 `run_preview.py`。
資料夾有 `paired_binning_link.json` 時，啟用「等寬／等頻／配對差值」及
訓練比例選單；沒有此連結的舊資料夾維持原載入方式。

第一批配對只執行 Pima、80%、C=10、設定 bins=7、seeds=38–42。
等寬保留舊完整網格；等頻及差值只在這一格有結果，其他格以灰色顯示。
灰色不是0，具體原因及有效 seeds／配對數在左側點選明細。
點選格子會列出兩方法逐 seed 值、等頻減等寬、平均及 sample SD。
共用 IF 衝突比例與全 IF 衝突占比是不同指標，可分別選擇。

兩方法同 dataset／訓練比例／指標使用相同色階；配對差值以 0 為中心
對稱，比例差用百分點，負值表示等頻較低。真實零差值仍顯示0.0。
Attribute、逐 Client 明細及散點分析保留原等寬模型；等頻逐 Client
Accuracy、分箱邊界與計數在配對批次的詳細表及方法／seed 資料夾。

### Pima 完整等頻網格

完整批次的 `paired_binning_link.json` 使用 `kind=full_grid`，讀取經驗證的
逐模型兩方法指標和配對指紋，不再限於 pilot 五個模型。來源為 Pima、custom、
80%、C=2–20、設定 bins=2–20、seeds=38–42，共361格／1,805組配對。
新批次 `open_popup.py` 預設 Pima／80%／配對差值；原入口預設行為保留。
「等寬／等頻逐 Client Accuracy」可選 seed，並排顯示每個 Client 的
訓練與測試筆數、正確筆數、Accuracy、備援筆數和差值；均用同一 shared test。

每格先算同 seed 的等頻減等寬，再取有效配對平均。點選明細分開顯示
「已核對配對」與「此指標有效配對」，因此比率分母為0時不會把配對缺失
和不可計算比例混淆。缺少模型時列原因；其餘可用指標繼續顯示。
續跑用新批次 `resume_run.py`；新批次實驗入口為 `run_all.py`。

### 熱力圖排版與選格同步

每個有效格只顯示一行、一位小數，實測零值顯示 `0.0`；灰格不加文字，
改用灰色圖例及左側明細解釋。Accuracy／Coverage單位在色條，比例差值
標為「百分點」。只有全部有效格的樣本數相同，才在副標題顯示一次。

圖區跟隨視窗改變大小。文字保持可讀字級，放不下全部數值時只標選中格；
連選中格也放不下時，將其數值顯示在副標題，不讓文字跨格。放大後恢復
完整標註。Clients／bins只用整數刻度，窄視窗會減少刻度數；離散資料保留N/A欄。

滑桿吸附到整數設定後，同一回呼同步更新文字、黑框、明細與兩個趨勢圖；
不再先改滑桿標籤、延後85毫秒才更新其餘畫面。點格子會一次更新兩軸。
關閉舊視窗，再Run原完整網格的 `open_popup.py`，即可載入正式V3的新排版。
