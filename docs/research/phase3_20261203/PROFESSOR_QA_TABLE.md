# 教授問題總表（QA）— 2026-12-04

本表彙整兩組問題：
- **Phase 3 研究問題 Q1–Q5**（12/03 指示）：目前答案、證據等級，以及遠端 pilot 要補上的部分；
- **12/02 教授會議確認清單 Q1–Q13**：目前狀態。

詳細內容在 `docs/research/phase3_20261203/` 以及交付資料夾 `phase3_20261203/TEACHER_QUESTIONS_FINAL_REPORT.md`。

**證據等級**
- **H** = 186 個資料集 × 42 seeds 的歷史 checkpoints（不重新訓練；V1 每個資料集最多 6 個 features）。
- **S** = 本機 smoke（5 個小資料集、1–2 seeds），只證明程式正確，**不能**當作估計。
- **R** = 遠端正式 pilot（DATASET50 × 10 seeds），**尚未執行**。

所有相關性都只是相關，不是因果。

---

## A. Phase 3 研究問題（Q1–Q5）

### 表 A1：問題、答案與證據

| # | 教授的問題 | 目前答案 | 證據 |
|---|---|---|---|
| Q1 | 為什麼 Centralized 可能優於 Fed IID？ | 186 個資料集中，Centralized 只在 44–49 個勝出（CI 顯著的有 21–30 個）。這些資料集的共同點：Centralized 原本的 coverage／accuracy 就不差，而 IID 的 UNION 規則帶來大量衝突（germangss 的 conflict 從 1.1% 升到 71.5%，monk2 從 21.8% 升到 72.2%），衝突列的判決又不如 Centralized 的 default class。可能的機制是「三個 client 的 local reduct 不同 → 規則互相矛盾 → local precision 為 1 的規則，放到 pooled data 上不再是 1」 | H（觀察）；機制目前只有 S 示範 |
| Q2 | 為什麼部分資料集反而是 IID 較好？ | IID 在約 2/3 的資料集勝出：80/20 下為 Centralized 46 勝、12 平、128 敗，平均 gap −2.18 pp（95% CI −2.82 至 −1.54）；三種 protocol 一致。主因是 coverage：IID 的 coverage 在 178/186 個資料集較高，Centralized 的 NoRule 列只能靠 default class。例：voting_records 的 coverage 從 69% 升到 99.9%，accuracy 從 69% 升到 95% | H |
| Q3 | Feature 數量是否影響 Conflict、Coverage 與 Accuracy？ | **歷史資料無法回答**，因為 V1 最多只用 6 個 features；原始 feature 數與 gap 的 ρ = +0.10，不顯著，也不代表真正的 feature 數效應。Smoke 的方向（n ≤ 5，不構成結論）：budget 增加時，IID 的 conflict 上升得比 Centralized 快（saheart：IID 從 1% 升到 54%，C 只有 3–8%） | 只有 S；**需要 R** |
| Q4 | Feature Relevance、Class Separability 與 Global/Local Reduct 能否解釋？ | **部分可以（相關）。** Acc gap 與 mean MI 的 ρ 為 −0.47、與 best MI 為 −0.42、與 separability U 為 −0.38、與 class count 為 −0.25、與 imbalance 為 +0.24。多變量模型（R² 0.29）中仍顯著的只有 relevance（−1.71 pp／rank-SD）與 imbalance（+1.05）。Conflict gap 與 singleton ratio 的 ρ = −0.82，與 pooled local POS 為 −0.69，與 global POS 為 −0.64 | H（相關）；受控對照需要 R |
| Q5 | Feature scaling 是否改變六種 conflict method 的選擇？ | **歷史資料無法回答。** 歷史上用 validation 選 policy 與固定 STV 的差異很小（80/20 下 gap 為 −2.07 vs −2.18）。Smoke 中 validation 選出的多半是 SIMPLE_VOTING；用 BA 選與用 accuracy 選，結果不同的比例是 6.4% | 只有 S；**需要 R** |

### 表 A2：遠端 pilot 會補上的檔案與對照

| # | 輸出檔 | 對照設計 |
|---|---|---|
| Q1 | `CONFLICT_ACCURACY_DECOMPOSITION.csv`、`RULE_QUALITY_DIAGNOSTICS.csv`、`REDUCT_ABLATION_RESULTS.csv` | 精確分解：gap = Single + Conflict + NoRule。C1 vs F1 vs F2 分離 local reduct 的影響；C0/F0 分離 reduct 本身的影響 |
| Q2 | `CONFLICT_ACCURACY_DECOMPOSITION.csv`、`RULE_QUALITY_DIAGNOSTICS.csv` | 精確分解（各 state 的比例與正確率）；candidate recall（overall / covered / conflict）。**逐列 transition 在正式結果中不提供**（見下方限制） |
| Q3 | `FEATURE_SCALING_RESULTS.csv`、`statistics/FEATURE_SCALING_DATASET_LEVEL.csv` | 固定資料列、split 與 client allocation，只改變 budget（F2–F16、FULL）。用 4 種 ordering 分開「feature 數量」與「feature 品質」：SOURCE、MI_TRAIN、RANDOM、NOISE |
| Q4 | `CLASS_SEPARABILITY_ANALYSIS.csv`（H）＋ R 的 ordering／reduct 對照 | MI_TRAIN vs RANDOM vs NOISE；global vs local precision |
| Q5 | `POLICY_SELECTION_COMPARISON.csv` | 在每個 budget × ordering × arm 下記錄選出的 policy；accuracy 為主、BA 為 sensitivity；另記 policy spread |

### 已知限制（Amendment A4，執行前已宣告）

為了避免約 0.7 TB 的磁碟需求，遠端 pilot／full **不存逐列資料**，只輸出每個模型的彙總結果。

**仍然完整的：**
- 所有彙總指標；
- **gap 精確分解**（Single / Conflict / NoRule 各貢獻多少 pp）：由每個模型額外輸出的分 state 計數算出，數學上和逐列算法完全相同；
- candidate recall；
- global vs local 規則 precision；
- F3/F4 exact parity。

**無法提供的：**
- **逐列配對 transition**，也就是同一列「Centralized 對、IID 錯」與「IID 對、Centralized 錯」各幾筆；
- 3×3 聯合 state 表。

原因是這兩項需要兩個模型在同一列上的預測配對，彙總計數無法還原。它們只存在於 acceptance 的 3 個小資料集和本機 smoke，不作為正式估計。Q1／Q2 的機制改以精確分解回答。

### 本輪 Phase 3 的待決事項

| 項目 | 狀態 |
|---|---|
| 遠端資源與執行 | 交接給遠端負責同學，見 `REMOTE_HANDOFF.md`。執行版本是 tag `phase3-remote-v2-20261204`，約需 100 GB 磁碟。42-seed 全量要等 pilot 審查後另外核准 |
| Validation 選擇指標 | 目前以 accuracy 為主（依 11/30 closure contract，仍是 PROVISIONAL）。BA 結果已一起計算，改用 BA 不需要重跑（即 12/02 的 Q5） |
| openml_1169、openml_42732 | 永久排除；要在遠端執行需要另立 contract |
| 鎮遠 Missing Data、DRSA Real-data Criteria、Federated DRSA Aggregation | **仍在等教授確認**，本輪沒有實作 |

---

## B. 12/02 教授會議確認清單（Q1–Q13）

影響欄位：**REPORT_ONLY** = 只改報表；**CODE** = 需要寫程式；**COMPUTE** = 需要新的運算，執行前另外授權。

| # | 類別 | 問題 | 目前狀態 | 影響 |
|---|---|---|---|---|
| Q1 | 方法定義 | 「純平均方法」與「FM 平均後的方法」各指什麼？（本專案的 FM 只指 FIRST_MATCH） | BLOCKED_DEFINITION，**等教授** | 能對應到現有策略：REPORT_ONLY；否則需要 CODE + COMPUTE |
| Q2 | 方法定義 | 「uni model」與「兩邊對稱（symmetric）」指的是什麼樣的切分或模型？ | 程式中沒有對應設定，**等教授** | CODE + COMPUTE |
| Q3 | 報表 | 「stv 不用列出來」的 stv 是指標準差，還是 STANDARD_VOTING？ | **等教授** | REPORT_ONLY |
| Q4 | 方法定義 | 「80% refit」：選出策略後，是否用 80%（train + val）重新訓練再測試？ | 兩種都有報告；Non-IID 下的增益不會轉移（−0.13～+0.36 pp），**等教授選定** | REPORT_ONLY |
| Q5 | 方法定義 | 正式的選擇 metric 是 accuracy 還是 BA？平手時依什麼順序？ | 報表主表用 accuracy + SV > GS > STV > FM > PS > PG；BA 已並列。Phase 3 也照這個做法，**等教授** | REPORT_ONLY |
| Q6 | 報表 | 「為什麼六個方法差不多（數量）」中的「數量」指哪個欄位？ | 所有候選欄位都已有數據，**等教授** | REPORT_ONLY |
| Q7 | 報表 | 「rapier」「prison」是否就是 RIPPER 與 PRISM？ | 暫時這樣對應，**等教授** | REPORT_ONLY |
| Q8 | 範圍 | 驗收是否一定要用 Weka JRip？ | 用 wittgenstein 做過參考比較（沒有拿來代替 JRip）；JRip 為 BLOCKED_ENVIRONMENT，**等教授** | 需要授權安裝 Java + Weka |
| Q9 | 方法定義 | DRSA：準則方向、類別順序、DOMLEM 變體、是否需要 VC-DRSA？ | 只有盤點，**等教授**（即本輪的「DRSA Real-data Criteria」） | CODE |
| Q10 | 方法定義 | 鎮遠的 missing data 方法（請提供論文、定義或程式） | BLOCKED_SOURCE_REQUIRED，**等教授** | CODE；全量執行需要 COMPUTE |
| Q11 | 範圍 | 是否授權 Feature Scaling / Ordering Phase 3？separability 是否改用偏誤校正的指標？ | **Phase 3 已於 12/03 啟動**：歷史稽核、程式與 smoke 都已完成，遠端 pilot 交接中。偏誤校正指標**仍待教授決定**；目前 H 用的是 plug-in U，有 singleton 偏誤 | COMPUTE（遠端） |
| Q12 | 範圍 | 研究分支公開授權 | **已解決**：12/02 推送 6 個分支；12/04 再推送 engine / GPU / Spark / Phase 3 四個分支 | — |
| Q13 | 範圍 | PRISM / RIPPER-style / DRSA 是否要在 186 個資料集上正式全量執行？ | 只有 pilot 或盤點，**等教授** | 大型 COMPUTE |

**目前仍完全卡在教授的項目：** Q1、Q2、Q3、Q4、Q5、Q6、Q7、Q8、Q9、Q10、Q13，以及 Q11 的偏誤校正指標。
其中 Q9 和 Q10 就是本輪提到的 DRSA Real-data Criteria 與鎮遠 Missing Data。Federated DRSA Aggregation 不在原本的 13 題內，另外列出，同樣等教授確認。
