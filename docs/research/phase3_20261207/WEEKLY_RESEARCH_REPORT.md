# LEM2 Phase 3 研究週報：V2 code review → V3 驗收

**期間：** 2026-11-30–2026-12-07（台北時間）
**整理日期：** 2026-12-07
**文件分支：** `research/diagram-redesign-20261207`，由既有 dashboard 設計分支延伸
**研究倉庫：** [Jimmy0307/LEM2](https://github.com/Jimmy0307/LEM2)

## 一句話狀態

V3 的本機程式與 x86_64 container acceptance 已完成 14 gates；V2 與 V3 的小型／中型可比對輸出逐欄一致，但大型 benchmark、ARM64 acceptance、遠端 V2 封存與 `dc2a706` 原始證據仍未完成，因此目前是 **V3 engineering acceptance PASS、formal remote pilot/release BLOCKED**。

本週沒有啟動新的 50-dataset pilot 或 42-seed run，也沒有停止遠端程序；V2 結果不能和 V3 混合統計。

## 視覺總覽

![LEM2 Phase 3 key data charts：Accuracy、Parity mismatch、Release readiness](../teacher_dashboard/figures/phase3_key_charts.svg)

先看數據圖：[開啟 key data charts HTML/SVG](../teacher_dashboard/figures/phase3_key_charts.html)。

![LEM2 Phase 3 visual atlas：研究主線、V2→V3 工程差異、驗收與 release gates](../teacher_dashboard/figures/phase3_visual_atlas.svg)

圖版：[開啟 self-contained HTML/SVG visual atlas](../teacher_dashboard/figures/phase3_visual_atlas.html)。四個 panel 分別對應研究主線、V2→V3 architecture delta、V3 acceptance scorecard，以及 evidence level → release gate；圖中的 scope 與阻塞邊界與本報告正文相同。

## 證據等級

| 等級 | 定義 | 本週用途 |
|---|---|---|
| A | 本機可重現的程式、測試、JSON/CSV、commit tree | V3 gate、V2/V3 parity、checkpoint audit、微型 benchmark |
| B | GitHub 上可讀的 branch、commit、教授 QA 與 handoff | 版本來源、研究問題與原始限制 |
| C | 遠端同學／SSH 快照的轉述，尚未取得 raw receipt、checkpoint、log | V2 OOM、ARM64、遠端執行進度；只能標為 self-reported / unverified |
| D | 尚未執行或必要原始證據未回收 | 大型 benchmark、ARM64 acceptance、`dc2a706` 整合與正式 release |

## 教授原始問題 → 目前回答 → 證據邊界

教授原始 QA 以 [PROFESSOR_QA_TABLE.md](https://github.com/Jimmy0307/LEM2/blob/research/phase3-feature-iid-20261203/docs/research/phase3_20261203/PROFESSOR_QA_TABLE.md) 為來源；本週把問題分成研究結論與工程可執行性，不把 smoke 或 acceptance 當成 full-scale scientific estimate。

| 問題 | 目前回答 | 證據等級／限制 |
|---|---|---|
| Q1：為什麼 Centralized 可能優於 Fed IID？ | Reviewed code path 中 local reduct/rule UNION 可改變候選衝突；但本報告 feature-conflict table 選用 ALL_FEATURES，83×3 replay 的 reduct mode 未記錄，不能把這些歷史差異歸因於 reduct。Wine F6 seed 38 pilot 的 Centralized 83.33%、Fed IID 75.00% 也是 ALL_FEATURES、tie-fix 前的小 split。 | code review 是機制線索；歷史 replay mode / lineage 不完整，不是 reduct 的因果證據。 |
| Q2：為什麼部分資料集 IID 反而較好？ | 83-dataset × 3-seed 的舊 replay 重分析中，Fed IID 平均 +2.25 pp；249 個 dataset-seed 配對 Fed 高 127、Central 高 66、平手 56。Fed IID coverage +24.85 pp、NoRule −24.85 pp，同時 conditional conflict +25.09 pp、rule-covered accuracy −5.17 pp；coverage/fallback 可能抵銷更多 conflict，但無 row-level prediction，不能精確分解貢獻。 | B：reused replay；Protocol、model SHA、split hash 缺失。不能取代 186×42 的正式歷史估計。 |
| Q3：feature 數是否影響 Conflict、Coverage、Accuracy？ | 新核對的同 split seed-38 pilot 有相反方向：Wine Fed IID F6→F13 conflict 47.22%→22.22%；Breast Cancer F6→F12→F30 為 4.42%→17.70%→18.58%。Breast Cancer F6 的 4.42% 同時伴隨 coverage 75.22%，conditional conflict 5.88%。 | 兩資料集、prefix ordering、較大 feature arm 僅 seed 38；conflict/coverage 可查，Accuracy 可能受 tie fix 影響。不是 feature-count 一般效應。 |
| Q4：Feature relevance、class separability、global/local reduct 能否解釋？ | 程式確認 pooled induction 與 per-client reduct/rules + UNION 是不同路徑；rough-set attribute partitions、跨 decision-table rule conflicts 及有限樣本 feature peaking 提供可檢驗理由。POS、coverage、conflict 與 Accuracy 仍須分開測量。 | 文獻是理論/研究設計依據；本週結果仍是關聯描述，不能升格為因果結論。 |
| Q5：feature scaling 是否改變六種 conflict method 的選擇？ | 需要固定 split、client allocation、ordering 與 validation selection 的正式對照。V3 acceptance 的 ordering invariance 是工程 gate，不是 policy-selection scientific result。 | B；正式 remote pilot 尚未完成 |
| Q6：Reduct 有沒有實際用到？能否降低電腦消耗？ | Strict pipeline 預設使用；seed-38 CSV 同時有 EXACT_REDUCT 與 ALL_FEATURES arms，但本報告的 Conflict table 選用 ALL_FEATURES。83×3 replay 的 mode 未記錄，舊 186×42/full-scale 也沒有完整 per-run reduct。V3 fast-search 消融為 30.54s vs 681.95s，peak RSS 193.51 vs 194.67 MB。 | A：code path、arm-level pilot 與 V3 ablation；報告中的 feature-conflict 數字未用 reduct，歷史 aggregate mode 不明。消融只證明搜尋加速，不是 reduct on/off 成本比較；不證明 RAM 下降。 |
| 12/02 Q1–Q13 | 方法定義、JRip/Weka、DRSA criteria、missing-data source 等仍有待教授決定的項目，不能因 V3 完成而視為解決。 | B；保留原 QA 的 blocked decisions |

## Centralized vs Fed IID：補上上週 code review 與文獻依據

![Centralized vs Fed IID 配對差異、coverage/conflict 分母與 feature-count pilot](../teacher_dashboard/figures/centralized_fed_iid_review.png)

[獨立審查報告（含程式路徑、完整指標、feature pilot、限制與文獻）](CENTRALIZED_FED_IID_REVIEW.md) · [圖表 SVG](../teacher_dashboard/figures/centralized_fed_iid_review.svg) · [圖表說明頁](../teacher_dashboard/figures/centralized_fed_iid_review.html)

![Centralized 與 Fed IID 流程圖：共用 split/Train-only cuts，分別做 pooled global induction 與 client-local induction/UNION，再對同一 held-out Test 評估](../teacher_dashboard/figures/centralized_fed_iid_flowchart.png)

[流程圖 HTML](../teacher_dashboard/figures/centralized_fed_iid_flowchart.html) · [流程圖 SVG](../teacher_dashboard/figures/centralized_fed_iid_flowchart.svg)

![Centralized 與 Fed IID 資料流圖：train/test row IDs、兩條 rule-table 路徑、逐列 candidate state 與 Accuracy、coverage、NoRule、overall/conditional conflict 的分母](../teacher_dashboard/figures/centralized_fed_iid_dataflow.png)

[資料流圖 HTML](../teacher_dashboard/figures/centralized_fed_iid_dataflow.html) · [資料流圖 SVG](../teacher_dashboard/figures/centralized_fed_iid_dataflow.svg)

程式 review 顯示 Centralized 在 pooled training table 上誘導一次；Fed IID 先對每個 client 各自計算 reduct/rules，再 UNION。這能讓 Fed 增加 test coverage，也會讓不同 client 的規則在同一列產生互相矛盾的候選 decision。現有 83×3 replay 中 Fed IID 平均 Accuracy 較高，但 covered-row accuracy 較低且 conditional conflict 較高；NoRule 減少是可能的抵銷來源，尚無逐列證據可算各機制的因果貢獻。

**回答「低 conflict 是不是 feature 少」：**有可能，但 overall conflict 用全體 test rows 當分母。Breast Cancer F6 Fed IID 的 overall conflict 4.42%、coverage 75.22%、conditional conflict 5.88%；到 F12 coverage 為 100%、conflict 為 17.70%。另一個 Wine pilot 則由 F6 到 F13 conflict 下降。因此數據支持 feature budget 和 coverage/conflict 結構有關，並不支持 conflict 隨 feature 數普遍單調增加。

**文獻支持範圍：** Pawlak 的 rough-set framework 說明條件屬性會改變 indiscernibility classes/positive region；Inuiguchi 與 Miyajima 研究多 decision tables 的 rule support/conflict；Sima 與 Dougherty 說明固定樣本下分類 error 可能隨 feature 數非單調；2026 rule-based federated healthcare study 報告其特定設計的 federated LEM2 優於 centralized（p=.011）。這些文獻提供研究理由，不代表本專案的結果或程式正確性已由論文驗證。來源與直接 DOI/出版者連結見獨立審查報告。

**關鍵限制：**83×3 replay 缺 Protocol/model Commit_SHA/split hash，因此無法確認是否已包含 tie/default 修正；seed-38 feature pilot 的 Accuracy 確認來自修正前的 <code>aa8be93</code>，在 <code>272c94a</code> 後沒有重算。conflict/coverage 不受該 tie fix 改變，但 Accuracy 勝負仍需修正後重現。完整審查、source hashes 與下一步 gates 請見連結報告。

### 教授追問：Reduct 的實際用途與資源效果

Phase 3 strict pipeline 預設開啟 reduct。Centralized 以 pooled Train 選一個 global reduct；Fed IID 以每個 client 的 Train 分別選 local reduct。兩者都將選出的 attribute list 傳入 LEM2 induction，因此在這條 code path 中 reduct 確實控制模型後續可用的條件欄位。seed-38 feature-scaling per-run CSV 同時記錄 `EXACT_REDUCT`、`ALL_FEATURES`、`GREEDY_POS` arms；例如 Breast Cancer F12 / Fed IID 的 exact arm 明記 `EXACT_REDUCT` / `EXACT_CACHE`。訓練以外的 Test rows 不參與這一步。

歷史輸出要另作判斷：83×3 replay 的 `Reduct_Mode` 明確標為 `NOT_RECORDED_IN_REPLAY_EXPORT`；舊 186×42/full-scale checkpoints 沒有保存完整 per-run reduct。因此不能把這兩份歷史 Accuracy/Conflict 結果直接說成「reduct 已確認啟用」或據此估 reduct effect。

少量欄位可縮小後段規則生成與匹配的工作量；但 exact reduct 搜尋要在候選子集上比較 positive region，搜尋本身可能很重，Fed IID 還會重複執行多個 local searches。本報告的 F6/F12/F30 conflict table 明確選用 `ALL_FEATURES`，因此那些數字沒有經過 reduct。對照檔雖含 exact-reduct arms（例如 Breast Cancer F12 / Fed IID：92.04% Accuracy、16.81% overall conflict；all-features arm：92.92%、17.70%），這只是單一 seed 的品質比較，並未記錄 runtime/RSS。故應分別回答「程式／特定 arms 有用 reduct」與「歷史結果或總資源必定因 reduct 改善」；後者尚無成本證據。

V3 本機的同 workload ablation 中，快速 exact reduct 全開為 30.54 秒；其餘設定相同、只關閉 `fast_reduct` 時為 681.95 秒（wall time 約 22.3 倍，CPU time 24.82 vs 678.41 秒）。峰值 RSS 約 193.51 vs 194.67 MB，沒有顯示 RAM 下降。兩組 454 個成功 arms 的 14,116 個比較欄位一致。這是快速搜尋實作相對凍結搜尋路徑的效能證據，**不是使用 reduct 相對於不使用 reduct 的效益，也不是大型資料保證**。V3 source/evidence branch 現在可讀，但 remote V2 freeze、ARM64 acceptance 與大型 benchmark calibration 仍未完成。

文獻方面，Bao et al. 說明 all-reduct 計算具有組合 NP-hard 性質，支持 exact search 可能昂貴的理由；Qian et al. 的 positive-approximation 加速對象是 heuristic reduction，不能替代 V3 exact implementation 的本機 benchmark。最終要回答「Reduct 本身省多少總資源」，仍須在同一資料、split、seed、client allocation 與預測策略下比較 reduct on/off，記錄總 CPU time、wall time、peak RSS、每 client 的 reduct size、規則數及預測品質；大型 arms 尚未通過這項 gate。

## V2 scalability / code review：問題是什麼

V2 的原始交接與限制見 [REMOTE_HANDOFF.md](https://github.com/Jimmy0307/LEM2/blob/research/phase3-feature-iid-20261203/docs/research/phase3_20261203/REMOTE_HANDOFF.md)。本機 12/07 review package 另保存於 `D:\Desk\LEM2_expanded_resume\phase3_review_20261207\`；其中的遠端數字沒有 raw artifact，因此只作 C-level evidence。

### 1. Exact reduct：數學正確，但高維成本沒有被解決

- V2 使用 `combinations` 逐候選搜尋，並對候選反覆做 pandas groupby；本機小資料 profile 將主要時間歸因於 exact reduct 搜尋（約 97.7% 的該次 profile），不是正式 full-scale throughput estimate。
- 既有 CPU Exact Engine 雖存在於 repository history，但 V2 Phase 3 call path 沒有直接 import；而且只換 POS kernel 不會消除 subset enumeration、dense support 或 frozen LEM2 的主要成本。
- 高維成本不能用一個 6-feature checkpoint 外推。`covertype`／`openml_42769` 的大型時間與記憶體尚未以 V3 遠端 calibration 量測。

### 2. OOM 與 scheduler

- V2 每個 task 的 `ulimit -v` 為 16 GiB，但最多 16 個 task 同時進入 64 GiB container；即使每個 task 沒有達到自己的虛擬位址上限，總 reservation 仍可能超賣。
- `cost_desc` 會把大型資料集集中放入 worker；排程沒有 V3 的 memory-aware admission。遠端轉述曾回報 OOM events／kills，但原始 cgroup log 尚未回收，故不能當成已驗證的模型級統計。
- V2 的 5% stop rule 在 task collect 後才檢查；這會延後停止，也讓正在執行的重型 task 繼續消耗資源。

### 3. Checkpoint 粒度

- V2 checkpoint 主要在 budget／task 層；同一 budget 已完成的 arms 在程序被殺後可能無法被獨立保留，重跑時難以知道是哪一個 arm 造成失敗。
- 這使 OOM 變成 crash loop 風險，也讓 `peak_rss` 與結果責任歸屬不清楚。V2 pilot 的 checkpoint 數、task logs、每-arm RSS 與遠端 acceptance record 必須由原執行者封存後才能做完整 audit。

### 4. Greedy 與 dense matrices

- 舊 `greedy_pos` 的 partition recursion 在約 1,000 個 attributes 後會遇到 `RecursionError`；這是穩健性問題，不是把 greedy 說成 exact reduct 的理由。
- 預設 cache 上限 4,096 個 partition 可能在大列數下產生多 GB 的記憶體壓力；目前只有結構推估與小型等價驗證，沒有大型實測。
- frozen prediction path 仍會建立 dense support／match matrices；即使部分 backend 用 bitset 计算，若再轉回 dense context，峰值記憶體不會自動消失。

**Code review 結論：** V2 的數學路徑沒有被指出一個已證實的結果錯誤；但 exact search、dense intermediate、greedy cache、過度平行與過粗 checkpoint 足以使正式高維 run 不可完成或不可歸因。這是 scalability／observability failure，不是把 V2 結果直接判成錯誤。

## V3 改法的依據：文獻原則 × 程式問題 × 驗收

![V3 改法依據追溯圖：從文獻或本機 code review，連到 V2 風險、V3 控制、本機驗收與尚未完成的範圍](../teacher_dashboard/figures/phase3_design_rationale.svg)

[單獨開啟依據圖與來源摘要](../teacher_dashboard/figures/phase3_design_rationale.html)。圖中把學術來源、本機 code review 和本機 V3 驗收分開：文獻提供問題背景或可參考原則，不代替我們的實作驗收。

| V2 問題／教授可能追問 | 文獻或程式依據 | V3 改法與本機驗收 | 這項依據不能證明什麼 |
|---|---|---|---|
| Exact reduct 為何要改搜尋路徑？ | Bao 等人指出 rough-set 所有 reduct 的計算具組合 NP-hard 性質；Qian 等人的 positive approximation 加速的是其論文中的 heuristic reduction 算法。[1](https://doi.org/10.1527/tjsai.19.166) [2](https://doi.org/10.1016/j.artint.2010.04.018) | V3 使用 core pruning、壓縮決策表、增量 POS／bitset；423 exact-oracle tests 通過，V2/V3 有 54,388 欄位 0 差異。 | Qian 的 heuristic 結果不是我們 exact minimum-cardinality implementation 的正確性證明；目前也沒有大型資料的時間／峰值記憶體 benchmark。 |
| Scheduler 與 OOM 為何需要 memory-aware control？ | Pufferfish 展示在它自己的 cluster setup 中，把 container memory management 與 scheduler 結合能處理 memory pressure；Linux cgroup v2 文件定義 `memory.events` / `oom_kill` 計數。[3](https://doi.org/10.1145/3357223.3362730) [5](https://docs.kernel.org/admin-guide/cgroup-v2.html#memory-interface-files) | V3 加入 memory-tier admission、guard、OOM/SIGKILL breaker；本機 1 GB kernel OOM drill 完成 breaker → ack → retry。 | Pufferfish 的系統與實驗不是 LEM2 V3 的效能證據；遠端 V2 cgroup logs 尚未回收，本機 drill 也不代表遠端 OOM 已解決。 |
| Checkpoint 為何細到 arm？ | Kavitha 與 Anita 的 MapReduce task failure resilience 方法允許從中斷位置續做；這是 fault-recovery 原則，不是 LEM2 方法論研究。[4](https://doi.org/10.4218/etrij.2018-0265) | V3 保存 arm checkpoint、attempt history 與 digest；本機 resume／SIGKILL 測試顯示 A vs K identical，且已完成 arm 不重算。 | 論文不能驗證 V3 的 ArmStore；遠端 V2 freeze、checkpoint 封存和遠端 V3 recovery acceptance 仍待原執行者提供。 |
| Greedy recursion、cache 與 dense matrices 為何改？ | 這幾項來自本機 V2 code review：1,200／2,000 attributes 的遞迴錯誤、cache 上限與 dense intermediate 的記憶體風險；本週沒有找到可直接證明這個實作選擇的單篇外部論文。 | V3 改 iterative greedy、byte/entry-bounded cache 和 bitset-oriented support path；900／1,200／2,000 的 selected/POS 相同；15 cache 設定、454 arms、14,116 fields 0 差異。 | 這些是正確性／穩健性驗收，不是速度或省記憶體的證明；大型 peak-RSS 與 benchmark 尚未量測。 |

**可回答教授的簡短說法：**「我們依 rough-set reduct 的組合成本研究，選擇用 core pruning 與壓縮表示減少重複工作；依 fault-tolerant computing 的經驗，把排程、OOM 診斷和 checkpoint 做細；greedy 與 dense-memory 部分則直接依本機 code review 的 traceback 和資料結構風險處理。論文是改法的理由，oracle、逐欄 parity、resume 和 OOM drill 才是 V3 自己的驗收。大型 benchmark、ARM64 和遠端驗收尚未完成。」

### 來源摘要

1. Bao, Y., Du, X., Deng, M., & Ishii, N. (2004). “An Efficient Method for Computing All Reducts.” *Journal of the Japanese Society for Artificial Intelligence*, 19(3), 166–173. [J-STAGE / DOI 10.1527/tjsai.19.166](https://doi.org/10.1527/tjsai.19.166)。該文指出計算所有 reduct 為組合 NP-hard；我們用它支持複雜度風險背景，不外推成特定資料集運行時間。
2. Qian, Y., Liang, J., Pedrycz, W., & Dang, C. (2010). “Positive approximation: An accelerator for attribute reduction in rough set theory.” *Artificial Intelligence*, 174(9–10), 597–618. [ScienceDirect / DOI 10.1016/j.artint.2010.04.018](https://doi.org/10.1016/j.artint.2010.04.018)。作者提出加速 heuristic attribute reduction 的框架，並在論文所測試的改良算法中保持各自原有 reduct 與分類準確率；不代表 V3 exact-minimum 程式已被該文驗證。
3. Chen, W., Pi, A., Wang, S., & Zhou, X. (2019). “Pufferfish: Container-driven Elastic Memory Management for Data-intensive Applications.” *SoCC ’19*, 259–271. [ACM / DOI 10.1145/3357223.3362730](https://doi.org/10.1145/3357223.3362730)。支持容器記憶體彈性與 scheduler-aware allocation 的系統設計方向；論文結果不等於本機 LEM2 的 benchmark。
4. Kavitha, C., & Anita, X. (2020). “Task failure resilience technique for improving the performance of MapReduce in Hadoop.” *ETRI Journal*, 42(5), 748–760. [Wiley / DOI 10.4218/etrij.2018-0265](https://doi.org/10.4218/etrij.2018-0265)。該 MapReduce 方案支援失敗後從中斷狀態恢復；V3 arm-level checkpoint 的粒度是本專案工程選擇，仍須由 V3 自己的 kill/resume gate 驗收。
5. Linux Kernel Documentation. [Control Group v2 — Memory Interface Files](https://docs.kernel.org/admin-guide/cgroup-v2.html#memory-interface-files)。官方文件定義 cgroup `memory.events`、`oom`、`oom_kill` 計數；這是平台規格文件，不是學術論文。

## V3 程式改動

V3 分支與原始 evidence 可由 [V3 branch](https://github.com/Jimmy0307/LEM2/tree/research/phase3-v3-optimized-20261207/docs/research/phase3_v3) 及 [d3d772db](https://github.com/Jimmy0307/LEM2/commit/d3d772dbe1d7bc4038a1ca3d5d1e32568c20ad7a) 追溯。

1. **Exact reduct fast path**：以 compressed decision table、core pruning、增量 POS／bitset primitives 降低重複掃描；保留 minimum-cardinality 與 deterministic tie-break contract。
2. **Greedy robustness**：改成 iterative path，加入可控 cache byte／entry budget；高維測試的目的為避免 recursion failure，不宣稱 greedy 等於 exact 或一定更快。
3. **Induction / prediction hot path**：加入 Phase-3-side fast induce/predict、rule-table reuse、distinct-pattern 與 bitset-oriented support path；所有變更都需由 parity／field comparison gate 約束。
4. **Arm-level checkpoint**：`ArmStore` 保存 arm checkpoint、attempt history、digest 與 killed／blocked 狀態，讓已完成 arm 不因同 budget 的另一 arm 被殺而遺失。
5. **Resource-aware scheduler**：加入 memory tier、admission、memory guard、OOM／SIGKILL breaker、timeout、orphan handling、operator stop、task/arm failure accounting 與可恢復 ledger。
6. **Audit / deployment tooling**：`compare_v2_v3`、`checkpoint_audit`、`acceptance_v3`、V3 contract 與 `remote_run_v3.sh`；V2 contract、frozen `roughset/`、`fedrs/` 與 `phase3/config.py` 不作科學參數修改。

## V3 驗收數據

以下數字來自 V3 commit 的 `ACCEPTANCE_REPORT.md`、`LOCAL_ACCEPTANCE_RECORD.json`、`CONTAINER_ACCEPTANCE_RECORD.json` 與 V2/V3 evidence files；範圍是本機與本機 container，並非遠端正式 pilot。

| Gate／對照 | 結果 | 解讀 |
|---|---:|---|
| Exact oracle tests | 423 passed | random／boundary／tie／core／greedy-cap／large-feature properties；不代表大型資料 benchmark |
| V2/V3 small evidence=all | 504 checkpoints、1,716 arms、54,388 fields，0 differences | 可比欄位與 success set 一致 |
| V2/V3 `openml_40994` | 28 checkpoints、168 arms、4,956 fields，0 differences | 中型本機案例；不外推到百萬列 |
| V2/V3 evidence=none | 252 checkpoints、858 arms、25,764 fields，0 differences | pilot-style output schema comparison |
| F3/F4 parity | 264/264 pass | independent parity check；不是完整遠端執行 |
| Historical parity | 36/36 exact match | V2 historical assemble 對照 |
| Aggregate vs row decomposition | 0/14,256 mismatch | acceptance step D |
| Local V2 checkpoint audit | 504/504 `COMPATIBLE_V2` | sampled 16 checkpoints、1,718 fields、0 differences；default resume refused without mutation，explicit accept 補算 240 fields 且 0 differences |
| Cache ablation | 15 settings；454 OK arms、14,116 fields、0 differences | exactness under bounded cache settings |
| Greedy high-dimensional | 900／1,200／2,000 features selected/POS equal on tested cases | frozen recursive path at 1,200／2,000 hits recursion limit；iterative path completes；這不是 speed claim |
| Container gate 14 | pytest 457 passed、28 skipped、0 failed | x86_64、8 CPU、8g、network none；skip 原因仍應在 remote acceptance 報告中逐項保留 |
| Kernel OOM drill | 1 passed | 1 GB container 的 OOM → breaker → ack → retry OK；不是正式資料集結果 |

整體判定：**V3 local/container engineering acceptance PASS**。它證明的是實作契約、恢復、parity 與 resource failure handling；不證明大型 dataset 的完成率、正式 research effect、ARM64 compatibility 或遠端 pilot 已通過。

## 版本與遠端狀態 audit

這一節特別處理「V3 只在本機」與目前可查 GitHub 狀態之間的差異，避免把過時文件文字當成現況。

- 本機可讀到 `research/phase3-v3-optimized-20261207`，包含 `d3d772db` 及後續 acceptance 文件。
- 本次 GitHub read-only 查核也查到同名 branch 與 `d3d772db` commit；因此不能再把「V3 branch／commit 尚未 push」寫成目前事實。
- 目前**沒有** verified release tag、遠端同學的 V3 pilot receipt、ARM64 acceptance、或已部署的 V3 experiment service。GitHub branch visibility 不等於遠端運算完成或 Pages deployment。
- `dc2a706` 在本機 object lookup 與 GitHub commit lookup 都未取得；遠端 ARM64 patch、acceptance record、cgroup logs、134 個 budget checkpoints、task logs 與 per-arm RSS 仍是 release blocker。
- V2 `6ff5cfa0`／tag `phase3-remote-v2-20261204` 應先由遠端執行者 freeze／archive，再以 V3 contract 做唯讀 audit；V2 與 V3 不能合併成一個結果批次。

## GitHub Pages 狀態

Pages workflow 是 [teacher-dashboard-pages.yml](https://github.com/Jimmy0307/LEM2/blob/research/report-ready-dashboard-20261109/.github/workflows/teacher-dashboard-pages.yml)，目前 `workflow_dispatch` 手動觸發，不是每次 push 自動部署。發布前 gate 會確認 `baseline_8820.json` 的 8,820 rows／42 seeds、19-column full-scale CSV 的 21,990 rows，以及 dashboard results page 存在；成功後把整個 `docs/` 上傳到 Pages。

本週 dashboard 更新是 additive：新增本週報告入口、V2/V3 evidence status、教授問題與 release blockers；沒有改寫既有 8,820-row baseline。當前公開入口仍是：

- [GitHub Pages root](https://jimmy0307.github.io/LEM2/)
- [Teacher dashboard](https://jimmy0307.github.io/LEM2/research/teacher_dashboard/)
- [本週 Phase 3 週報（GitHub）](https://github.com/Jimmy0307/LEM2/blob/research/diagram-redesign-20261207/docs/research/phase3_20261207/WEEKLY_RESEARCH_REPORT.md)

本週第一次從 `research/weekly-report-20261207` 觸發的 run `47766568630` 被 GitHub Pages environment protection 拒絕；同一個已驗證 commit `dec33998` fast-forward 到允許發布的 `research/report-ready-dashboard-20261109` 後，run `47766711438` 成功完成所有 release gates 與 deploy step。其後 visual atlas 更新 commit `fe958e27` 以 run `47794227768` 成功發布，key data charts 更新 commit `1304c733` 再以 run `47797066413` 成功發布；公開 URL smoke check：root、teacher dashboard 與 key charts SVG/HTML 均 `200`。本次依據圖 commit [`b1a0c6c8`](https://github.com/Jimmy0307/LEM2/commit/b1a0c6c822a1d953dcff40697540ab61427699cc) fast-forward 到 dashboard branch 後，由 [Pages run `47808933281`](https://github.com/Jimmy0307/LEM2/actions/runs/47808933281) 通過 release gates 與 deploy；新依據圖 SVG/HTML、root 和 teacher dashboard 公開 URL 均 HTTP 200，dashboard／圖檔內容標記核對通過。這些 deployment 結果不代表 V3 remote pilot、ARM64 或 research release 已完成。

## Release gates／阻塞與下一步

| Gate | 目前狀態 | 完成條件 |
|---|---|---|
| G1：V2 remote freeze | 待遠端同學確認並封存 | 回傳實際 checkpoint／task manifest、最後狀態與停止原因；V2 保留為獨立批次 |
| G2：`dc2a706` recovery | BLOCKED | 取得 branch／patch、acceptance record、contract／params SHA；再做 diff，不可只相信文字摘要 |
| G3：V3 remote acceptance | NOT RUN／未核對 | 在遠端同一 V3 commit／contract 完成 acceptance、OOM drill、V2 audit |
| G4：ARM64／DGX Spark | UNVERIFIED | image、Python wheels、Java path、cgroup、acceptance gates 全部通過 |
| G5：大型 calibration | NOT RUN | 至少以預先核准的大型 benchmark 設計量測 per-arm runtime、RSS、scheduler admission 與 completion；不把推估當結果 |
| G6：formal pilot | BLOCKED | G1–G5 通過、contract/hash freeze、教授或研究負責人明確核准後才開始 |
| G7：release/tag | BLOCKED | V3 remote evidence、ARM64、large benchmark、V2 audit 與 Pages/文件核對全部通過；才可建立 tag／正式 release |

## 可直接對教授說的重點

1. V2 的核心問題不是已證實的數學錯誤，而是高維 exact search、dense intermediate、greedy recursion/cache、過度平行與過粗 checkpoint 造成 scalability 和可歸因性不足。
2. V3 已把這些問題轉成可測試的 engineering gates；本機 14 gates、V2/V3 parity、checkpoint audit、SIGKILL/OOM recovery 都通過。
3. 這些結果只證明本機／container engineering acceptance；大型資料、ARM64、遠端同學的 V2 freeze 與 V3 pilot 仍未完成，不能把 V3 寫成正式研究結果或已部署服務。
4. V3 會從頭建立獨立結果批次，不和 V2 pilot 直接合併；原始 V2、歷史資料、dashboard baseline 與未完成 evidence 都保留。
