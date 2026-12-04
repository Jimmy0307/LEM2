# Phase 3 遠端執行交接（Feature Scaling 與 Centralized vs Federated IID）

交接日期：2026-12-04（v2）。本文件給負責遠端執行的同學。教授問題與目前答案另見 `PROFESSOR_QA_TABLE.md`。

**一句話：** 在遠端主機上用 Docker 跑 DATASET50 的 10-seed pilot（50 datasets × 10 seeds × 3 protocols = 1,500 tasks，
約 21.5 萬個模型）。**只輸出彙總結果，不存逐列資料**，磁碟約需 100 GB。跑完後把彙總結果推到新的 `results/` 分支。
42-seed 全量（`full`）**要等 pilot 結果審查後另外核准**。

> ⚠️ **只能用 tag `phase3-remote-v2-20261204`。** 舊的 `phase3-remote-v1-20261203` 會存逐列資料（約 0.7 TB），
> 已經作廢，不要使用。

---

## 1. Git 版本（以 GitHub `Jimmy0307/LEM2` 為準）

| 用途 | 分支 / Tag | Commit | 說明 |
|---|---|---|---|
| **遠端執行版本** | tag `phase3-remote-v2-20261204` → 分支 `research/phase3-feature-iid-20261203` 的 tip | 以 `git rev-parse phase3-remote-v2-20261204^{commit}` 為準 | 程式最後修改的 commit 是 `6d46584d`（Amendment A4）；tip 只多了交接文件（只改 `docs/`） |
| Phase 3 程式歷史 | 同上 | `4e54f9c0` → `2336a814` → `1cf98d2e` → `6d46584d` | 載入器、controls、runner、Spark driver、acceptance、assemble、stats |
| 作廢版本 | tag `phase3-remote-v1-20261203` | `418e1f69` | 保留紀錄用，**不要跑** |
| Spark backend（base image 來源） | `research/spark-backend-20261202` | `eb3d35c4` | `docker/spark`、golden parity；Phase 3 分支建立在這個 commit 上 |
| GPU backend | `research/gpu-backend-20261202` | `98f41b09` | 本輪**不使用** GPU |
| CPU exact engine | `research/exact-engine-20261202` | `aae53a3f` | LEM2 / DRSA exact engine |
| CPU reference baseline | `research/multi-backend-baseline-20261202-public` | `f7b61a57` | 以上分支全部是它的線性後代 |

**確認版本：**

```bash
git clone https://github.com/Jimmy0307/LEM2.git && cd LEM2
git fetch origin --tags
git checkout phase3-remote-v2-20261204          # detached HEAD 也可以；remote_run.sh 只要求工作樹乾淨
git log --oneline -3                            # 應看到交接文件 commit、6d46584d、1cf98d2e
git diff --stat 6d46584d HEAD                   # 只能出現 docs/ 底下的檔案
```

`remote_run.sh` 會自動把 `git rev-parse HEAD` 寫進每個 stage，也會寫進 `ACCEPTANCE_RECORD.json` 的 `commit` 欄位。
**pilot 必須和 acceptance 在同一個 commit 上執行**，否則 driver 會拒絕（`formal compute refused`）。

## 2. 凍結的執行規格（不可修改；任何一個值不同就要停下來回報）

| 項目 | 值 |
|---|---|
| Prereg 版本 | `phase3-feature-iid-v2-20261204`（`docs/research/phase3_20261203/FEATURE_SCALING_PREREGISTRATION.md`，§10 有 A1–A4 修訂） |
| `params_sha256` | `a55bfdfb58914525ddaa530af28f16009111c4ade69e82df8b02b711d363157c`（`python -c "from phase3.config import params_sha256; print(params_sha256())"`） |
| Remote contract | `phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json`，version `phase3-remote-v2-20261204`，sha256 `5ca532fd6cb577f383c58c591889faf1df6ed6a981f9fff1df30049b880058be` |
| 逐列資料政策 | acceptance = `all`（只有 3 個小資料集）；pilot = `none`；full = `none`。contract 和凍結值不一致時，driver 會拒絕執行 |
| DATASET50 | `docs/research/phase3_20261203/DATASET50_MANIFEST.csv`，sha256 `e22c2dfb0569a927c6c323bd857bbf2e9abd203be59e823d0113b3cdee137dbf`（已含 R8 替換：horse_colic_lesion_type → zoo） |
| Acceptance 資料集 | `phase3/remote/ACCEPTANCE_MANIFEST.csv`（ecoli、iris、openml_1480，都包含在 DATASET50 內），sha256 `b2059df11c3a01db115ddd6833fc48c69a7ad688c7c94dc3d62e888909b45d4f` |
| 歷史對照 | `phase3/data/HISTORICAL_REFERENCE_PILOT.csv.gz`，sha256 `c1abb906d46b8acaac50e651f5f8ad116b3af9d52857b5d6dc494b661c9a31c5` |
| 資料來源凍結 | `phase3/data/FROZEN_SOURCES_186.json`，sha256 `93830d1c27debc728cc1c59c7cf43e93150526c94fff6578ca81c419c9f11bc2` |
| Image | base `lem2-spark:4.0.5-20261202`（`docker/spark/Dockerfile` + `requirements-spark.lock`）→ `lem2-phase3:v1-20261203`（`docker/phase3/Dockerfile` + `requirements-phase3.lock`）。image 只包含套件，程式由 repo 以唯讀方式掛載，所以 A4 不需要新的 image |
| 版本 | Python 3.12.3、OpenJDK 17（只在 image 內）、pyspark 4.0.5、numpy 2.3.5、pandas 2.2.3、scipy 1.18.1、pyarrow 26.0.1、ucimlrepo 0.0.7；全部是 hash-locked |
| Spark | `local[16]`，inter-model 平行（一個 Spark task = 一個 dataset × seed × protocol）；**禁止**合併不同 partition 學出的規則 |
| 資源上限 | container 16 CPUs / 64g；arm timeout 3600 s；task timeout 48 h；exact reduct 最多 16 個屬性；失敗 task 超過 5% 就停止 |

## 3. 這次會跑什麼

- **Task：** 一個 task = 一個資料集 × 一個 seed × 一個 protocol（80/20、60/20/20、64/16/20），共 1,500 個。
- **每個 task 內部：** 4 種 feature 排序 × 適用的 feature budget（F2、F4、F6、F8、F12、F16、FULL）× arms。
  - 排序：SOURCE、MI_TRAIN、RANDOM、NOISE。
  - Arms：SOURCE / MI_TRAIN 跑 9 種（C0、C1、F0、F1、F2、F3、F4、C1G、F2G）；RANDOM / NOISE 跑 4 種（C1、F2、C1G、F2G）。
- **每個資料集每個 task 跑 52–182 個模型，pilot 合計約 214,500 個。**
- **預期的 RESOURCE_BLOCKED：** 26 個資料集的 feature 超過 16 個，它們在 FULL 下的 exact arms 會標成 `RESOURCE_BLOCKED`，
  預期約 10,920 個。這是設計內的結果，不能用 greedy 或抽樣補跑。
- **每個模型輸出一組彙總指標：** 6 種 policy × 2 種 variant，在 validation 與 test 上的 accuracy、BA、macro-F1、coverage、
  conflict、NoRule 和規則數；另外有 SINGLE / CONFLICT / NO_RULE 三種列各自的筆數與答對數，以及規則清單。

## 4. 本次的已知限制（Amendment A4，執行前已宣告）

為了避免約 0.7 TB 的磁碟需求，pilot 與 full **不存逐列資料**。各項結果的狀態如下：

| 項目 | 狀態 |
|---|---|
| Accuracy、BA、coverage、conflict、規則數等所有彙總指標 | ✅ 完整 |
| **Gap 精確分解**（Single / Conflict / NoRule 各貢獻多少 pp）、各 state 的比例與正確率 | ✅ 完整：由彙總計數算出，數學上和逐列算法相同 |
| Candidate recall（overall / covered / conflict） | ✅ 完整 |
| Global vs Local 規則 precision | ✅ 完整（來自規則清單） |
| F3 / F4 == C1 exact parity | ✅ 照常：每個模型都在記憶體中逐列比對，只是不寫到磁碟 |
| **逐列配對 transition**（同一列「Centralized 對、IID 錯」與「IID 對、Centralized 錯」各幾筆） | ❌ **無法提供** |
| 3×3 聯合 state 表（Centralized 的 state × IID 的 state） | ❌ **無法提供** |

transition 與聯合表需要把兩個模型在**同一列**上的預測配對，彙總計數無法還原這個配對。正式結果中的
`PAIRED_PREDICTION_TRANSITIONS.csv` 會寫成 `NOT_AVAILABLE`，這是預期內的結果，不是錯誤。

acceptance 階段仍會在 3 個小資料集上保留逐列資料，並檢查「彙總算出的分解 = 逐列算出的分解」（步驟 D）。不一致時，
正式執行會被拒絕。

## 5. 遠端主機需求

- Linux + Docker（可以 `docker build` 和 `docker run --network none`），不需要在主機上安裝 Java 或 Python 套件。
- **至少 16 CPUs、64 GiB RAM。**
- **磁碟約 100 GB 可用空間就足夠：**
  - checkpoints（彙總結果與規則表）約 10–30 GB；
  - 資料快取約數 GB，跑完並確認結果後可以刪除；
  - 回傳 GitHub 的結果只有幾十 MB。
- 只有 `build`（拉 base image 與 pip 套件）和 `fetch`（下載 PMLB / OpenML / UCI）需要網路。其他 stage 一律 `--network none`。
- **主機規格比 16 CPU / 64 GiB 小時：** `P3_CPUS` / `P3_MEMORY` 只控制 container，Spark 的 `local[16]` 寫在 contract 裡。
  - 做法：在新分支修改 contract 的 `spark.master` 與 `limits`。目前是 16 個平行 task 共用 64 GiB，平均約 4 GiB／task，
    N 個 task 就照這個比例配置。
  - 修改後要 commit，並**從 acceptance 重跑**（contract SHA 會變），而且要在回報中寫明。
  - **不要**只降低 `P3_CPUS`，卻讓 Spark 照樣開 16 個 task。

## 6. 執行步驟

輸出目錄必須在 repo 外面，例如 `/data/lem2_phase3_out`。每一步都會寫 log 到 `$OUT/logs/`。

```bash
OUT=/data/lem2_phase3_out
docker/phase3/remote_run.sh build      $OUT   # 建 lem2-spark 與 lem2-phase3 image，寫出 IMAGE_ID.txt
docker/phase3/remote_run.sh fetch      $OUT   # 唯一連網的 stage：下載 50 個資料集，驗證 raw SHA、fixed cohort、F6
docker/phase3/remote_run.sh acceptance $OUT   # 測試 + Spark golden parity + Phase 3 invariance/resume/parity/歷史對照/分解檢查
docker/phase3/remote_run.sh pilot      $OUT   # 1,500 tasks；driver 會先驗證 ACCEPTANCE_RECORD
docker/phase3/remote_run.sh assemble   $OUT pilot
docker/phase3/remote_run.sh package    $OUT pilot
```

**每一步之後要檢查的項目：**

| Stage | 通過條件 | 不通過時 |
|---|---|---|
| build | `IMAGE_ID.txt` 存在；`pip check` 沒有錯誤 | 回報錯誤，不要改 lock 檔 |
| fetch | `FEATURE_BUDGET_REGISTRY.csv` 有 50 列；看 `load_status` 與 `f6_status` 欄 | `SOURCE_MISMATCH`（raw SHA 和凍結值不同）：**停下來回報**。只有 Jimmy 可以依 R8 從 reserve 清單替換，**絕對不能**看結果換資料集。`COHORT_DIFFERENCE` 是預期內的標記，不是錯誤 |
| acceptance | `$OUT/acceptance/ACCEPTANCE_RECORD.json` 的 `status` 是 `ACCEPTANCE_PASS`，`params_sha256` 和第 2 節一致，`commit` 等於 HEAD；`steps` 中 `D_aggregate_vs_row_decomposition_mismatch` = 0 | 回報 `steps` 內容與 log，**不得**進行 pilot |
| pilot | log 最後是 `{"submitted": 1500, "complete": …}`；exit 0；`$OUT/pilot` 底下**沒有** `.parquet` 檔 | exit 3 代表失敗超過 5%，停下來回報（見第 7 節）。`PARITY_STOP` 代表某個 dataset line 被停止，會列在 `$OUT/pilot/STOP/`，**不要重跑、不要刪掉** |
| assemble | `results_pilot/` 有 9 個 CSV（FEATURE_SCALING_RESULTS、REDUCT_ABLATION_RESULTS、PAIRED_PREDICTION_TRANSITIONS、CONFLICT_ACCURACY_DECOMPOSITION、RULE_QUALITY_DIAGNOSTICS、POLICY_SELECTION_COMPARISON、EXACT_PARITY_RESULTS、HISTORICAL_PARITY、STOPPED_DATASETS），`statistics/` 有 2 個。`HISTORICAL_PARITY.csv` 應全部是 `EXACT_MATCH`；`PAIRED_PREDICTION_TRANSITIONS.csv` 是 `NOT_AVAILABLE`（正常） | 回報 |
| package | `results_pilot/SHA256SUMS` 存在，`sha256sum -c` 通過 | 回報 |

中斷之後直接用相同指令重跑同一個 stage 即可（checkpoint resume）。runner 會拒絕參數不同的 checkpoint；
如果看到 `resume refused`，代表 commit 或參數被改過，**要停下來，不要刪 checkpoint 硬跑**。

## 7. 執行風險與回報點

- **大型資料集的執行時間從來沒有量測過。** 這些資料集有：
  - openml_42769（100 萬列）、covertype（58 萬列）；
  - openml_4134（1,776 個 features）、openml_40978（1,558）、openml_1468（856）。
  C0/F0/greedy 在 FULL 會用上全部 features。
- 單一 task 超過 48 小時就記為失敗。全部失敗超過 5%（約 75 個 tasks）時，pilot 會依規則整批停止（exit 3）。
- **請在 pilot 開始後約 6 小時回報一次：**
  - 已完成的 task 數；
  - 每個資料集的平均耗時（`$OUT/pilot/task_logs/`）；
  - 記憶體峰值；
  - 目前的磁碟用量。
- 如果真的觸發 5% 停止，**照設計停下來回報**，不要自行調整門檻、跳過資料集或改參數。

## 8. 禁止事項

- **不跑 `full`（42 seeds）**，要等 pilot 結果審查並取得明確核准。程式本身不會擋，這一點靠人工把關。
- **不加入** `openml_1169`、`openml_42732`。它們永久排除，要跑需要另立 contract。
- 不修改 `phase3/config.py`、DATASET50、prereg、contract（第 5 節的規格調整除外，且要回報），也不修改任何凍結的 V1 程式。
- 不推送到 `main`，不 force push，不改寫歷史。
- 不把 checkpoints 或資料快取推上 GitHub，只提交它們的 SHA-256。
- Smoke 與 rehearsal 的數字不是正式結果，不要拿來和 pilot 混在一起。

## 9. 結果回傳

1. 在 GitHub 開新分支 `results/phase3-pilot-<YYYYMMDD>`，從本 tag 分出去，只新增 `results/phase3_pilot/`：
   - `results_pilot/` 全部內容（彙總 CSV、`statistics/`、`STOPPED_DATASETS.csv`、`SHA256SUMS`、`IMAGE_ID.txt`、`FEATURE_BUDGET_REGISTRY.csv`、`evidence_pilot.tar.gz.sha256`）；
   - `$OUT/acceptance/ACCEPTANCE_RECORD.json`；
   - `$OUT/logs/` 底下的 log（如果太大，只放每個檔案的最後 200 行）；
   - 一份 `RUN_NOTES.md`：主機規格（CPU、RAM、OS、Docker 版本）、各 stage 的開始與結束時間、磁碟峰值、有沒有修改 contract、所有異常。
2. `evidence_pilot.tar.gz` 是 checkpoints 的打包（不含逐列資料），保存在遠端或歸檔儲存，並回報位置。
   確認 GitHub 上的結果可以重現之後，可以和資料快取一起刪除。
3. 推送後回報分支名稱與 commit SHA。**不要**開 PR 到 main。

## 10. 已在本機驗證過的部分（給你參考）

- **v2 單元測試：** 38 個全部通過，其中包含「彙總分解 = 逐列分解」的測試。
- **本機 pilot 模式試跑**（ecoli，不存逐列資料）：
  - 0 個 parquet；
  - 2 個 tasks 共 3.9 MB；
  - 分解全部由彙總計數算出；
  - 歷史對照 4/4，F3/F4 parity 32/32。
- **Smoke（v1，5 個小資料集）：** 和歷史 V1 結果 48/48 完全相同；F3/F4 exact parity 396/396 通過。
- **容器 dress rehearsal：** 在 `6d46584d` 上，用 `local[2]` 跑 acceptance 資料集，結果是 **`ACCEPTANCE_PASS`**。
  - partition 與順序不變性一致，中斷後續跑的結果也一致（3364 個檔案 0 差異）；
  - F3/F4 parity 沒有任何失敗，歷史對照 36/36；
  - **步驟 D 檢查 14,256 列分解，彙總結果和逐列結果 0 差異。**
- **尚未在遠端驗證：** 16 核心的實際吞吐量、大型資料集的時間與記憶體峰值、全部 50 個資料集的下載。
  單一小型資料集的 task 在本機約 25 秒，但大型資料集的時間無法外推。
