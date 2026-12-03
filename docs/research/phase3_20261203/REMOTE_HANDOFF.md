# Phase 3 遠端執行交接（Feature Scaling 與 Centralized vs Federated IID）

交接日期：2026-12-04。本文件給負責遠端執行的同學。教授問題與目前答案另見 `PROFESSOR_QA_TABLE.md`。

**一句話：** 在遠端主機上用 Docker 跑 DATASET50 的 10-seed pilot（50 datasets × 10 seeds × 3 protocols = 1500 tasks）。
跑完後把彙總結果推到一個新的 `results/` 分支。42-seed 全量（`full`）**要等 pilot 結果審查後另外核准**，不能直接接著跑。

---

## 1. Git 版本（以 GitHub `Jimmy0307/LEM2` 為準）

| 用途 | 分支 / Tag | Commit | 說明 |
|---|---|---|---|
| **遠端執行版本** | tag `phase3-remote-v1-20261203` → 分支 `research/phase3-feature-iid-20261203` 的 tip | 以 `git rev-parse phase3-remote-v1-20261203^{commit}` 為準 | 程式最後修改的 commit 是 `1cf98d2e`；tip 只多了交接文件（只改 `docs/`） |
| Phase 3 程式 | 同上 | `4e54f9c0` → `2336a814` → `1cf98d2e` | 載入器、controls、runner、Spark driver、acceptance、assemble、stats |
| Spark backend（base image 來源） | `research/spark-backend-20261202` | `eb3d35c4` | `docker/spark`、golden parity；Phase 3 分支建立在這個 commit 上 |
| GPU backend | `research/gpu-backend-20261202` | `98f41b09` | 本輪**不使用** GPU（沒有可測得的效益） |
| CPU exact engine | `research/exact-engine-20261202` | `aae53a3f` | LEM2 / DRSA exact engine |
| CPU reference baseline | `research/multi-backend-baseline-20261202-public` | `f7b61a57` | 以上分支全部是它的線性後代 |

**確認版本：**

```bash
git clone https://github.com/Jimmy0307/LEM2.git && cd LEM2
git fetch origin --tags
git checkout phase3-remote-v1-20261203          # detached HEAD 也可以；remote_run.sh 只要求工作樹乾淨
git log --oneline -4                            # 應看到交接文件 commit、1cf98d2e、2336a814、4e54f9c0
git diff --stat 1cf98d2e HEAD                   # 只能出現 docs/ 底下的檔案
```

`remote_run.sh` 會自動把 `git rev-parse HEAD` 寫進每個 stage，也會寫進 `ACCEPTANCE_RECORD.json` 的 `commit` 欄位。
**pilot 必須和 acceptance 在同一個 commit 上執行**，否則 driver 會拒絕（`formal compute refused`）。

## 2. 凍結的執行規格（不可修改；任何一個值不同就要停下來回報）

| 項目 | 值 |
|---|---|
| Prereg 版本 | `phase3-feature-iid-v1-20261203`（`docs/research/phase3_20261203/FEATURE_SCALING_PREREGISTRATION.md`，§10 有 A1–A3 修訂） |
| `params_sha256` | `4b0449ebf6e9bbf3a2f77a744c7e770607598fcfcecba0dcc87967538a2c0eaa`（`python -c "from phase3.config import params_sha256; print(params_sha256())"`） |
| Remote contract | `phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json`，version `phase3-remote-v1-20261203`，sha256 `7782e4ce3601f3c9164189b2745080be3d028e9b4c1a952bcbfae96e7486325a` |
| DATASET50 | `docs/research/phase3_20261203/DATASET50_MANIFEST.csv`，sha256 `e22c2dfb0569a927c6c323bd857bbf2e9abd203be59e823d0113b3cdee137dbf`（已含 R8 替換：horse_colic_lesion_type → zoo） |
| Acceptance 資料集 | `phase3/remote/ACCEPTANCE_MANIFEST.csv`（ecoli、iris、openml_1480），sha256 `b2059df11c3a01db115ddd6833fc48c69a7ad688c7c94dc3d62e888909b45d4f` |
| 歷史對照 | `phase3/data/HISTORICAL_REFERENCE_PILOT.csv.gz`，sha256 `c1abb906d46b8acaac50e651f5f8ad116b3af9d52857b5d6dc494b661c9a31c5` |
| 資料來源凍結 | `phase3/data/FROZEN_SOURCES_186.json`，sha256 `93830d1c27debc728cc1c59c7cf43e93150526c94fff6578ca81c419c9f11bc2` |
| Image | base `lem2-spark:4.0.5-20261202`（`docker/spark/Dockerfile` + `requirements-spark.lock`）→ `lem2-phase3:v1-20261203`（`docker/phase3/Dockerfile` sha256 `604688d7…c73c9b`，`requirements-phase3.lock` sha256 `8e234828…4f1adbc0e`） |
| 版本 | Python 3.12.3、OpenJDK 17（只在 image 內）、pyspark 4.0.5、numpy 2.3.5、pandas 2.2.3、scipy 1.18.1、pyarrow 26.0.1、ucimlrepo 0.0.7；全部是 hash-locked |
| Spark | `local[16]`，inter-model 平行（一個 Spark task = 一個 dataset × seed × protocol）；**禁止**合併不同 partition 學出的規則 |
| 資源上限 | container 16 CPUs / 64g；arm timeout 3600 s；task timeout 48 h；exact reduct 最多 16 個屬性；失敗 task 超過 5% 就停止 |

本機 dress rehearsal 的 image ID 是 `sha256:aeac8c4310cf161d4578906b7ea2234234f5855a30c0ccf05d3bfa9659635657`，只供參考。
遠端重建時 ID 可能不同，因為 base layer 不同；以 `IMAGE_ID.txt` 記錄即可，版本一致是由 lock 檔保證的。

## 3. 遠端主機需求

- Linux + Docker（可以 `docker build` 和 `docker run --network none`），不需要在主機上安裝 Java 或 Python 套件。
- **至少 16 CPUs、64 GiB RAM**，`/out` 至少保留 50 GiB 磁碟（含 evidence parquet）。
- 只有 `build`（拉 base image 與 pip 套件）和 `fetch`（下載 PMLB / OpenML / UCI）需要網路。其他 stage 一律 `--network none`。
- **主機規格比 16 CPU / 64 GiB 小時：** `P3_CPUS` / `P3_MEMORY` 只控制 container，而 Spark 的 `local[16]` 寫在 contract 裡。
  做法是在一個新分支修改 contract 的 `spark.master` 與 `limits`（目前 16 個平行 task 共用 64 GiB，平均約 4 GiB／task；
  N 個 task 就照這個比例配置），commit 後
  **從 acceptance 重跑**（contract SHA 會變）。這個修改要在回報中寫明。**不要**只降低 `P3_CPUS`，卻讓 Spark
  照樣開 16 個 task。

## 4. 執行步驟

輸出目錄必須在 repo 外面，例如 `/data/lem2_phase3_out`。每一步都會寫 log 到 `$OUT/logs/`。

```bash
OUT=/data/lem2_phase3_out
docker/phase3/remote_run.sh build      $OUT   # 建 lem2-spark 與 lem2-phase3 image，寫出 IMAGE_ID.txt
docker/phase3/remote_run.sh fetch      $OUT   # 唯一連網的 stage：下載 50 + 3 個資料集，驗證 raw SHA、fixed cohort、F6
docker/phase3/remote_run.sh acceptance $OUT   # 測試 + Spark golden parity + Phase 3 invariance/resume/parity/歷史對照
docker/phase3/remote_run.sh pilot      $OUT   # 1500 tasks；driver 會先驗證 ACCEPTANCE_RECORD
docker/phase3/remote_run.sh assemble   $OUT pilot
docker/phase3/remote_run.sh package    $OUT pilot
```

**每一步之後要檢查的項目：**

| Stage | 通過條件 | 不通過時 |
|---|---|---|
| build | `IMAGE_ID.txt` 存在；`pip check` 沒有錯誤 | 回報錯誤，不要改 lock 檔 |
| fetch | `FEATURE_BUDGET_REGISTRY.csv` 有 50 列（3 個 acceptance 資料集 ecoli / iris / openml_1480 都包含在 DATASET50 內）；看 `load_status` 與 `f6_status` 欄 | `SOURCE_MISMATCH`（raw SHA 和凍結值不同）：**停下來回報**。只有 Jimmy 可以依 R8 從 reserve 清單替換，**絕對不能**看結果換資料集。`COHORT_DIFFERENCE` 是預期內的標記，不是錯誤 |
| acceptance | `$OUT/acceptance/ACCEPTANCE_RECORD.json` 的 `status` 是 `ACCEPTANCE_PASS`，`params_sha256` 和第 2 節一致，`commit` 等於 HEAD | 回報 `steps` 內容與 log，**不得**進行 pilot |
| pilot | log 最後是 `{"submitted": 1500, "complete": …}`；exit 0 | exit 3 代表失敗超過 5%，停下來回報。`PARITY_STOP` 代表某個 dataset line 被停止，會列在 `$OUT/pilot/STOP/`，**不要重跑、不要刪掉** |
| assemble | `results_pilot/` 有 9 個 CSV（FEATURE_SCALING_RESULTS、REDUCT_ABLATION_RESULTS、PAIRED_PREDICTION_TRANSITIONS、CONFLICT_ACCURACY_DECOMPOSITION、RULE_QUALITY_DIAGNOSTICS、POLICY_SELECTION_COMPARISON、EXACT_PARITY_RESULTS、HISTORICAL_PARITY、STOPPED_DATASETS），`statistics/` 有 2 個；`HISTORICAL_PARITY.csv` 應全部是 `EXACT_MATCH` | 回報 |
| package | `results_pilot/SHA256SUMS` 存在，`sha256sum -c` 通過 | 回報 |

中斷之後直接用相同指令重跑同一個 stage 即可（checkpoint resume）。runner 會拒絕參數不同的 checkpoint；
如果看到 `resume refused`，代表 commit 或參數被改過，**要停下來，不要刪 checkpoint 硬跑**。

`RESOURCE_BLOCKED` 是預期內的結果（features 超過 16 個時 exact reduct 會被擋），會記錄下來，**不能**改成 greedy 或抽樣再補跑。

## 5. 禁止事項

- **不跑 `full`（42 seeds）**，要等 pilot 結果審查並取得明確核准。程式本身不會擋，這一點靠人工把關。
- **不加入** `openml_1169`、`openml_42732`。它們永久排除，要跑需要另立 contract。
- 不修改 `phase3/config.py`、DATASET50、prereg、contract（第 3 節的規格調整除外，且要回報），也不修改任何凍結的 V1 程式。
- 不推送到 `main`，不 force push，不改寫歷史。
- 不把逐列 evidence（`evidence_pilot.tar.gz`、checkpoints、parquet）推上 GitHub，因為裡面有資料標籤。只提交它的 SHA-256。
- Smoke 與 rehearsal 的數字不是正式結果，不要拿來和 pilot 混在一起。

## 6. 結果回傳

1. 在 GitHub 開新分支 `results/phase3-pilot-<YYYYMMDD>`，從本 tag 分出去，只新增 `results/phase3_pilot/`：
   - `results_pilot/` 全部內容（彙總 CSV、`statistics/`、`STOPPED_DATASETS.csv`、`SHA256SUMS`、`IMAGE_ID.txt`、`FEATURE_BUDGET_REGISTRY.csv`、`evidence_pilot.tar.gz.sha256`）；
   - `$OUT/acceptance/ACCEPTANCE_RECORD.json`；
   - `$OUT/logs/` 底下的 log（如果太大，只放每個檔案的最後 200 行）；
   - 一份 `RUN_NOTES.md`：主機規格（CPU、RAM、OS、Docker 版本）、各 stage 的開始與結束時間、有沒有修改 contract、所有異常。
2. `evidence_pilot.tar.gz` 放在遠端或歸檔儲存，**不要**上傳 GitHub，並回報它的存放位置。
3. 推送後回報分支名稱與 commit SHA。**不要**開 PR 到 main。

## 7. 已在本機驗證過的部分（給你參考）

- **Smoke（5 個小資料集）：** 和歷史 V1 結果 48/48 完全相同；F3/F4 exact parity 396/396 通過。
- **容器 dress rehearsal：** 在 `1cf98d2e` 上，用 `local[2]` 跑 acceptance 資料集，結果是 `ACCEPTANCE_PASS`。
  不同 partition 與順序的結果一致，中斷後續跑的結果也一致（3364 個檔案 0 差異），歷史對照 36/36。
- **單元測試：** 36 個全部通過。在容器內只有 10 個會執行，另外 25 個 skip 是正常的，因為它們需要本機的歷史 checkpoints。
- **尚未在遠端驗證：** 16 核心的實際吞吐量、DATASET50 中大型資料集的記憶體峰值、全部 50 個資料集的下載。
  單一小型資料集的 task 在本機約 25 秒，但大型資料集的時間無法外推。
