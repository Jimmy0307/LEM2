# Centralized vs Fed IID：程式、衝突與 Feature Count 審查

**整理日期：** 2026-12-07  
**範圍：** 重讀 11/30–12/06 的既有 code review、83-dataset replay 與 seed-38 feature pilot；只分析已存在輸出，不啟動新訓練。  
**核心判斷：** Fed IID 與 Centralized 在部分資料集互有勝負。現有 replay 的平均方向偏向 Fed IID，伴隨 coverage 上升、NoRule 下降，也伴隨更多 candidate conflict。這些是同時觀察到的變化，尚不能當成單一機制的因果分解。Feature count 會改變這些輸出，但兩個小型 pilot 的方向不同，不能主張 features 越多 conflict 一定越高。

![Centralized 與 Fed IID 的配對平均、coverage/conflict、以及固定 seed 的 feature pilot](../teacher_dashboard/figures/centralized_fed_iid_review.png)

[開啟 SVG 圖](../teacher_dashboard/figures/centralized_fed_iid_review.svg) · [開啟圖表說明頁](../teacher_dashboard/figures/centralized_fed_iid_review.html) · [重建分析圖的唯讀腳本](analyze_centralized_fed_iid.py)

## 一眼看懂兩條模型路徑與資料怎麼流

![Centralized 與 Fed IID 程式流程圖：同一 split 與 Train-only cuts，對照 pooled induction 和 client-local induction/UNION，再用同一 held-out Test 評估](../teacher_dashboard/figures/centralized_fed_iid_flowchart.png)

[流程圖 HTML](../teacher_dashboard/figures/centralized_fed_iid_flowchart.html) · [流程圖 SVG](../teacher_dashboard/figures/centralized_fed_iid_flowchart.svg)

![Centralized 與 Fed IID 資料流圖：從 raw row IDs、shared split、transformed Train/Test，到兩份 rule table、逐列 candidate state 及各項指標分母](../teacher_dashboard/figures/centralized_fed_iid_dataflow.png)

[資料流圖 HTML](../teacher_dashboard/figures/centralized_fed_iid_dataflow.html) · [資料流圖 SVG](../teacher_dashboard/figures/centralized_fed_iid_dataflow.svg)

流程圖中 Centralized 是 pooled training rows 上一次 global reduct/LEM2 induction；Fed IID 是 class-wise round-robin 分 client、各自 local reduct/LEM2 後再 exact-key UNION。兩者共用 held-out Test IDs。資料流圖另外標出 conflict 的兩種分母：overall conflict 除以全部 Test rows；conditional conflict 只除以有 rule coverage 的 Test rows。兩圖範圍是 11/30 code review 與既有 replay，不代表 V3 遠端執行追蹤。

## 給教授的直接回答

| 原始問題 | 目前可回答的內容 | 證據等級與限制 |
|---|---|---|
| 為什麼 Centralized 可能優於 Fed IID？ | 每個 client 各自找 reduct、誘導規則再 UNION，會產生不同於 pooled-table induction 的規則集合。Fed UNION 有時會增加覆蓋，也可能引入同 antecedent、不同 decision 的候選衝突；若集中式覆蓋較好且規則較一致，就可能在個別資料集勝出。Wine F6、seed 38 是小型例子：Centralized 83.33%，Fed IID 75.00%。 | Code review + 一個固定 split 的小 pilot；只是機制線索，不是歷史勝負的因果證明。 |
| 為什麼 Fed IID 也會在平均上較好？ | 83 資料集 × 3 seeds replay 中，Fed IID 平均高 2.25 pp；249 個 dataset-seed 配對中，Fed IID 高 127 組、Centralized 高 66 組、平手 56 組。Fed IID 平均 coverage 高 24.85 pp、NoRule 低 24.85 pp；但 conditional conflict 較高，rule-covered accuracy 較低。這與減少 default fallback 可抵銷較多衝突相容。 | B：重用 CSV 的描述性重分析。Export 缺 Protocol、Feature_Set、model Commit_SHA 和逐列 hash；不能推廣為完整 186/188 datasets，也不能做 row-level causal decomposition。 |
| Conflict 很低會不會是因為 features 少？ | 有可能，但要先看分母。Breast Cancer F6 的 Fed IID overall conflict 是 4.42%，coverage 僅 75.22%；covered rows 中 conflict 是 5.88%。F12 coverage 升到 100%，overall/conditional conflict 都是 17.70%。 | A artifact / B result：固定 seed 38 的兩資料集 pilot；feature pilot 的 Accuracy 可能受後述 default tie 修正影響。 |
| Feature 越多，Conflict 是否越高？ | 不是普遍單調。Wine Fed IID F6→F13 的 overall conflict 由 47.22% 降到 22.22%；Breast Cancer Fed IID F6→F12→F30 則由 4.42% 升到 17.70%→18.58%。 | 只用來源欄位順序的 prefix；Wine/Breast Cancer；較大 feature arms 每組只有 seed 38。不可稱為一般定律。 |

## 1. 上週 Centralized 與 Fed IID 程式審查

審查紀錄：[CENTRALIZED_IID_CODE_REVIEW.md](https://github.com/Jimmy0307/LEM2/blob/research/centralized-iid-feature-conflict-20261130/research_sprint_20261130/CENTRALIZED_IID_CODE_REVIEW.md)；[11/30 sprint branch](https://github.com/Jimmy0307/LEM2/tree/research/centralized-iid-feature-conflict-20261130/research_sprint_20261130)。

### 程式路徑差異

1. **切分與前處理：** code review 確認同一 dataset/seed 共用 split；discretizer 只由 training rows 擬合，再套用到 validation/test。相同 training rows 的一 client 與多 client cut points/轉換值一致。歷史 replay CSV 沒保存逐列 ID hash，因此程式檢查不能代替舊 run 的 row-set provenance。
2. **IID 分配的實際定義：** 不是不分層地隨機分配所有 row。程式先在每個 class 內固定 seed shuffle，再 round-robin 分派；各 class 在 clients 間數量差最多 1，但少數類少於 client 數時，有些 client 仍會沒有該類。
3. **Induction：** Centralized 在 pooled training table 上算 reduct 並誘導一次。Fed IID 對每個 client 個別計算 local reduct 和 LEM2 rules，再 UNION/deduplicate 完全相同的 sorted antecedent + decision。同 antecedent、不同 decision 不會被 deduplicate，因此仍能成為候選衝突。
4. **Support 與預測：** reviewed path 以 pooled training rows 建 global support context；測試列若沒有規則命中會使用 default class。Standard Voting 的 candidate conflict 是同一列命中至少兩種不同 decision；命中多條但 decision 相同不算 conflict。
5. **指標分母：** overall conflict = conflict rows / all test rows；conditional conflict = conflict rows / covered rows；coverage = covered / all test rows；NoRule = no-hit / all test rows。低 overall conflict 可能反映衝突少，也可能反映未覆蓋列多；必須連同 conditional conflict、coverage、NoRule 一起讀。

### 教授追問：Reduct 有沒有實際用到？能不能降低電腦消耗？

**目前 Phase 3 strict pipeline 有實際用到。**預設設定是 `reduct.enabled=true`；`build_rule_system()` 會先在 training rows 上選 reduct，再把選出的欄位清單傳給 `induce_lem2_on_reduct()`。Centralized 在 pooled Train 上計算一次 global reduct；Fed IID 會對每個 client 的 Train 各算一次 local reduct，之後才誘導規則並 UNION。seed-38 feature-scaling CSV 同時包含 `EXACT_REDUCT`、`ALL_FEATURES`、`GREEDY_POS` arms；例如 Breast Cancer F12 / Fed IID 的 exact arm 明記 `EXACT_REDUCT` / `EXACT_CACHE`。這不是只把 reduct 寫進報表：該 arm 中它實際限制 LEM2 後續可用的條件欄位；Test rows 不參與 reduct 選擇。

**但不能把「目前程式會用」推成「每一份歷史彙總都用過」。**本報告 feature-conflict 表格明確選用 `ALL_FEATURES` arms，所以表中 F6/F12/F30 的 Accuracy/Conflict 數字不是 reduct arms 的結果。相同逐 run CSV 有 exact-reduct arms；例如 Breast Cancer F12 / Fed IID 的單一 seed-38 exact arm Accuracy 92.04%、overall conflict 16.81%，all-features arm 為 92.92%、17.70%，但這只是探索性單 seed 結果，且沒有 runtime/RSS 欄位。83×3 replay CSV 對 `Reduct_Mode` 明寫 `NOT_RECORDED_IN_REPLAY_EXPORT`；舊 186×42/full-scale checkpoints 也沒有保存完整 per-run reduct。因此不能把這些歷史 Accuracy/Conflict aggregate 一概標成 reduct-enabled，也不能拿來估 reduct 的成本效果。

Reduct 的目標是找出最小欄位子集，讓訓練表的 positive-region 大小仍等於完整條件欄位集合。若原本有 `p` 個候選欄位而選出的 reduct 只有 `r<p`，後續 LEM2 induction、規則條件比對與推論可能少處理欄位；但程式仍須先讀取候選欄位並計算 reduct，因此**不能由 reduct 定義本身推論整體 CPU 時間或 RAM 一定下降**。Exact minimum-cardinality search 有組合成本；Fed IID 又會在多個 client 重複做 local search。現有評估路徑是在同一執行程序中逐一處理 client tables，沒有量到真實多台 client 分散執行的總電力或跨機資源節省。

| 問題 | 已有證據 | 可以說到哪裡 |
|---|---|---|
| Reduct 是否進模型？ | Strict pipeline 預設 `reduct.enabled=true`；Centralized 與 per-client 分支都將 `selected_reduct` 傳入 LEM2。feature-scaling CSV 同時有 exact-reduct 與 all-features arms；本報告的 conflict 表選的是 `ALL_FEATURES`。 | Pilot 中確有 exact-reduct arms，但報告表格數字來自 all-features arm；83×3 mode 未記錄，舊 186×42/full-scale 沒有完整 per-run reduct。 |
| 使用 reduct 能否少做後續工作？ | 入選欄位取代完整 feature list，控制 LEM2 的條件欄位搜尋。 | 若 `r<p`，下游 induction／規則比對有機會較省；目前沒有同協定「reduct 開／關」的完整端到端成本對照，所以總收益尚未量定。 |
| V3 快速 exact reduct 是否有省時間證據？ | 本機 V3 的同 workload 消融：all-on 30.54 秒；只關閉 `fast_reduct` 為 681.95 秒，wall time 約 22.3 倍。CPU time 為 24.82 vs 678.41 秒；峰值 RSS 為 193.51 vs 194.67 MB。454 個成功 arms、14,116 個比較欄位仍是 0 差異。 | 這證明該 workload 中「快速 exact-search 實作」顯著縮短時間；峰值 RAM 沒有可量測改善。它不是 reduct 開／關比較，也不能外推到大型資料。V3 證據來源為 `research/phase3-v3-optimized-20261207` 的公開 branch。 |

**建議對教授的回答：**「目前 strict pipeline 確實會在 Train 上選 reduct，再用入選欄位跑 LEM2；seed-38 feature-scaling pilot 也有 exact-reduct arms。不過這份報告展示的 feature-conflict 數字選的是 ALL_FEATURES，並沒有用 reduct；83×3 舊 replay 沒記 mode，186×42/full-scale 也沒保存完整 per-run reduct，所以不能把那些結果都說成 reduct 結果。Reduct 可能降低後段規則生成與比對成本，但 exact search 本身可能很貴。V3 同一 workload 的消融顯示快速 exact-search 把時間從約 682 秒降到約 31 秒，峰值記憶體幾乎沒變；這證明搜尋實作較快，不證明開啟 reduct 比不用 reduct 一定省總資源。大型資料仍待量測。」

文獻可支持風險背景，不代替本專案測量：[Bao et al. (2004)](https://doi.org/10.1527/tjsai.19.166) 指出計算 all reducts 有組合 NP-hard 性質；[Qian et al. (2010)](https://doi.org/10.1016/j.artint.2010.04.018) 的加速框架針對 heuristic attribute-reduction algorithms，不能當成我們 exact minimum-cardinality 實作的 benchmark 或正確性證明。V3 的本機效能比較與剩餘的大型資料限制見 [V3 ablation evidence](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/OPTIMIZATION_ABLATION.csv) 及 [V3 implementation summary](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/FINAL_IMPLEMENTATION_SUMMARY.md)。

### 正確性檢查與程式修正

既有 correctness report 記錄 B01–B07 小型等價/不變性檢查通過；追加相容性命令共 15 passed。這些是隔離分支上的既有紀錄，本次沒有重跑測試，也不是大型資料驗證。測試包括 one-client parity、IID partition 後依 row ID recombine、discretization parity、predictor parity、client-order sensitivity 和 local/global POS 小型例子。

Code review 找到 default-class tie 與 numeric-label coercion 問題，修正提交為 [272c94a](https://github.com/Jimmy0307/LEM2/commit/272c94aaa721111ac0bec0918f5bf2ca45c7ec3e)。修正不改候選規則、coverage 或 conflict 定義，但在 default class 平手或 numeric labels 時可能改變 fallback prediction/Accuracy。既有 replay/checkpoints 沒有回寫重算；舊 Accuracy 必須保留 pre-fix 標記。

## 2. 83-dataset replay：平均差異由哪些現象伴隨？

分析檔：[CONFLICT_DECOMPOSITION.csv](https://github.com/Jimmy0307/LEM2/blob/research/centralized-iid-feature-conflict-20261130/research_sprint_20261130/CONFLICT_DECOMPOSITION.csv)。選 Standard Voting、A_ALL_RULES；該 policy 在 code review 的六種 client-order permutations 中保持 prediction invariance。平均以每個 dataset-seed rate 等權計算，而非用所有測試列加權。

| 指標（每個 dataset-seed 的平均百分比） | Centralized | Fed IID | Fed − Central |
|---|---:|---:|---:|
| Accuracy | 65.26 | 67.51 | +2.25 pp |
| Coverage | 44.92 | 69.78 | +24.85 pp |
| Overall conflict | 2.34 | 21.41 | +19.06 pp |
| Conditional conflict among covered | 4.29 | 29.38 | +25.09 pp |
| NoRule / default fallback | 55.08 | 30.22 | −24.85 pp |
| Conflict-only Accuracy | 60.70 | 60.63 | −0.07 pp |
| NoRule default Accuracy | 51.45 | 51.66 | +0.21 pp |
| Rule-covered Accuracy | 78.15 | 72.98 | −5.17 pp |

可支持的描述是：在此 replay 中，Fed IID 規則覆蓋更多 test rows、default fallback 較少；它同時有更多 candidate conflicts，且 covered-row accuracy 較低。兩條路徑的 conflict-only accuracy 和 NoRule default accuracy 均接近。這組平均與 Fed IID 的整體 Accuracy 較高相容，但沒有逐列預測配對，不能精確計算 coverage 與 conflict 各自貢獻幾個 pp。

這個 83×3 replay 是舊結果抽樣重分析：匯出標示每資料集最多 1,500 rows，但未記錄 Protocol、Feature_Set、model Commit_SHA 或 split row hashes。它和[教授原始 QA 的 186×42 歷史結果](https://github.com/Jimmy0307/LEM2/blob/research/phase3-feature-iid-20261203/docs/research/phase3_20261203/PROFESSOR_QA_TABLE.md)是不同樣本及不同統計層級；兩者不可混成同一個估計。原 QA 報告 Centralized 約在 44–49 個資料集勝出，其中依其歷史 CI 計有 21–30 個顯著案例；IID 約在三分之二資料集勝出，且中央勝出的案例常伴隨 IID conflict 增加。

Sprint 另有 181-dataset common-paired mean-only aggregate：六種 policy 的 Fed IID Accuracy 高約 1.47–2.29 pp，Coverage 為 46.63% vs Centralized 27.47%，NoRule 為 53.37% vs 72.53%。但來源表沒有 Protocol/per-seed identifiers/features/model SHA，且 conflict-count 與 conflict-rate 欄位彼此不一致；只當弱方向性背景，不與這裡 83×3 的數字合併。本節補的是可追溯但 metadata 不完整的舊 replay，不代表已補完正式 186×42 的逐列分析。

因這份 replay 沒有 model Commit_SHA，目前也不能確認其 Accuracy 是否已包含 deterministic default tie 修正；如果特定 dataset-seed 有多數類平手，fallback Accuracy 可能受版本影響。故 +2.25 pp 是此舊匯出的描述性數字，應在修正後同 split 重現才能升級。

## 3. Feature count 與低 conflict：固定 split 的小型證據

來源：[FEATURE_SCALING_RESULTS_PER_SEED.csv](https://github.com/Jimmy0307/LEM2/blob/research/centralized-iid-feature-conflict-20261130/research_sprint_20261130/FEATURE_SCALING_RESULTS_PER_SEED.csv) 與 [FEATURE_BUDGET_PAIR_AUDIT.csv](https://github.com/Jimmy0307/LEM2/blob/research/centralized-iid-feature-conflict-20261130/research_sprint_20261130/FEATURE_BUDGET_PAIR_AUDIT.csv)。只選 seed 38、Standard Voting、A_ALL_RULES、ALL_FEATURES。pair audit 顯示 feature ladder 兩端 split row hashes 和 client partition hashes 相同；source/pair hash 因 feature configuration 改變而不同。

| Dataset / features | Model | Accuracy | Overall conflict | Conditional conflict | Coverage | NoRule |
|---|---|---:|---:|---:|---:|---:|
| Wine F6（36 test rows） | Centralized | 83.33% | 5.56% | 6.45% | 86.11% | 13.89% |
| Wine F6 | Fed IID | 75.00% | 47.22% | 48.57% | 97.22% | 2.78% |
| Wine F13（36 test rows） | Centralized | 88.89% | 11.11% | 12.12% | 91.67% | 8.33% |
| Wine F13 | Fed IID | 88.89% | 22.22% | 22.22% | 100.00% | 0.00% |
| Breast Cancer F6（113 test rows） | Centralized | 90.27% | 0.00% | 0.00% | 61.06% | 38.94% |
| Breast Cancer F6 | Fed IID | 90.27% | 4.42% | 5.88% | 75.22% | 24.78% |
| Breast Cancer F12（113 test rows） | Centralized | 87.61% | 2.65% | 3.26% | 81.42% | 18.58% |
| Breast Cancer F12 | Fed IID | 92.92% | 17.70% | 17.70% | 100.00% | 0.00% |
| Breast Cancer F30（113 test rows） | Centralized | 91.15% | 2.65% | 2.80% | 94.69% | 5.31% |
| Breast Cancer F30 | Fed IID | 92.04% | 18.58% | 18.58% | 100.00% | 0.00% |

**怎麼判斷「conflict 低是因為 features 少」：**

- Breast Cancer F6 的 Fed IID overall conflict 只有 4.42%，但只覆蓋 75.22% 的 test rows；覆蓋列中的 conflict 為 5/85 = 5.88%。增加到 F12 後，coverage 到 100%，conflict 也增加至 17.70%。這支持 feature budget 與 coverage/衝突結構有關，但不能只用低 overall rate 宣稱 rule set 比較一致。
- Centralized Breast Cancer F6 的 overall/conditional conflict 是 0%，但 coverage 只有 61.06%，38.94% 仍走 default fallback；因此這個 0% 必須與 coverage 一起報。
- Wine 方向相反：Fed IID conflict 從 F6 的 47.22% 降到 F13 的 22.22%，Accuracy 從 75.00% 升到 88.89%。這否定了在這組程式/資料上 features 一增加，test conflict 必定增加的簡單說法。
- 這些 feature 是來源欄位順序的 nested prefix，不是 random/relevance/noise ordering；較大 feature arms 每組只有 seed 38。不能把資料集差異、欄位內容、feature 數、reduct 和 UNION 效應拆開。

**Accuracy 的修正限制：** feature pilot row 的來源程式 commit 欄位是 aa8be93；tie/default 修正在 272c94a，之後沒有重算舊輸出。因此表中的 Accuracy 只能視為 pre-fix pilot 數字，若 fallback default 在該 split 有平手，該值可能改變。Conflict、coverage、NoRule 的候選命中定義不受 tie-break 改動影響；Accuracy 勝負應等修正後配對重現才升級。

## 4. 文獻根據：支持什麼、不支持什麼

| 文獻 | 對本問題可提供的根據 | 不可拿來聲稱 |
|---|---|---|
| Pawlak (1982), [Rough sets](https://doi.org/10.1007/BF01001956) | Rough-set indiscernibility/approximation framework explains why changing condition attributes can change equivalence classes, positive regions and reducts. 在固定 decision table 且新增條件屬性時，分割會細化；這是 induction 層的數學性質。 | POS/正區域變化不能直接推成 held-out test conflict 或 Accuracy 同方向、單調變化。 |
| Inuiguchi & Miyajima (2007), [Rough set based rule induction from two decision tables](https://doi.org/10.1016/j.ejor.2005.11.054) | 研究多 decision tables 的規則支持與 table 間衝突，指出 rule induction 定義/衝突層次會影響規則集合；支持分開觀察 local rule union 與 pooled table。 | 不證明本專案 local reduct UNION 等於 centralized，也不判定哪邊必勝。 |
| Sima & Dougherty (2008), [The peaking phenomenon in the presence of feature-selection](https://doi.org/10.1016/j.patrec.2008.04.010) | 固定樣本量下，分類器 error 可能先隨 feature 增加下降，再上升；方向依分類器與 feature-label distribution 而變。支持避免更多 features 永遠更好/更差的直覺。 | 研究的是分類 error 與 feature-selection，不是 LEM2 candidate-conflict rate。 |
| Woźniak, Sousa & Śnieżyński (2026), [Rule-based federated learning for healthcare](https://badap.agh.edu.pl/publikacja/168879) | 摘要報告其 federated LEM2 在特定五個醫療資料集、2–5 clients、2–7 bins、五次 random splits 設定下優於 centralized counterpart（p = .011）。這說明 Federated LEM2 在某些設計下勝出是可行結果。 | 資料、共同離散化與設計和本專案不同；不能替本專案做 code validation 或預測所有資料集方向。 |

## 5. 證據等級與後續 release/research gates

### 證據登錄

- Review/test 文件與分析 CSV 可在 [研究 branch](https://github.com/Jimmy0307/LEM2/tree/research/centralized-iid-feature-conflict-20261130/research_sprint_20261130) 取得。
- Sprint manifest 記錄：CONFLICT_DECOMPOSITION.csv SHA-256 870fa01e0fe114e3af0f1c668396212050987e40dc59c83cfe960dd8e9684238；FEATURE_SCALING_RESULTS_PER_SEED.csv SHA-256 28200801b2cb310af1b0ea94c2800c900544d8467fb6c8b8a16bc40abcf7ef23；FEATURE_BUDGET_PAIR_AUDIT.csv SHA-256 8d508c910098fb6dc7c043d197210653c4092a7388b64828552d61ff6d4dc3e5。
- 83-dataset replay 的 row-level Commit_SHA/feature/protocol identity 缺失；artifact generation/analysis commit 不能代替 model-run commit。Feature pilot 有 row-level aa8be93，但屬 default tie fix 前程式。
- Summary CSV 與分析圖由本頁的唯讀分析腳本從以上來源重建；腳本不 fit model、不建立新結果。

### 尚未完成

1. 以 deterministic default fix 後的同一 V3/Phase 3 contract 重現 Centralized/Fed IID 配對，記錄 split IDs/hash、client row allocation、model SHA、default class 和每個 test row 的 paired prediction；舊 checkpoint 保留，不覆寫。
2. 用預先固定 split 的 controlled arms 分開 local reduct、local induction、UNION/dedup 和 pooled induction；目前只確認這些機制改變，尚無各自因果 effect。
3. 擴大 feature ladder，加入 SOURCE、MI、RANDOM、NOISE ordering 與多 seed，並同時報 conflict/covered、coverage、NoRule、accuracy 及 denominator。
4. 完成教授要求的正式遠端 pilot 前置 gate：遠端同學 V2 freeze/原始 checkpoint、dc2a706 evidence、ARM64、large-scale calibration、V3 remote acceptance。這次文件補充沒有解除上述 blocker。

**適合目前口頭報告的結論：**「集中式和 Fed IID 的 induction 結構不同，Fed IID 的 local-rule UNION 可能提高 coverage，也可能提高跨規則 conflict。上週可用 replay 的平均數是 Fed IID 高 2.25 pp，但資料 lineage 不足以當正式因果結論。小型 feature pilot 顯示 conflict 隨 feature count 依資料集而變；低 overall conflict 必須和 coverage/NoRule 及 conditional conflict 一起看。文獻支持 rough-set partition、跨表規則衝突與 feature 數效應可能非單調的研究理由，並不替本專案結果背書。」
