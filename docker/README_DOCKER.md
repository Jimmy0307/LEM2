# LEM2 Docker 重現套件

用一個容器重現 LEM2 聯邦 Rough Set 實驗。映像檔會從 GitHub 取出**固定版本**的程式，並鎖定 Python 3.12.3、numpy 2.3.5、pandas 2.2.3 等套件版本。

**原始資料不包含在映像檔中**：OpenML、PMLB、UCI 的資料在執行時下載，所以第一次跑需要網路。

## 1. 建置
```bash
git clone --branch research/lem2-docker-20261128 https://github.com/Jimmy0307/LEM2.git
cd LEM2
docker build -t lem2:20261128 -f docker/Dockerfile docker/
# 要鎖定到特定 commit：加上 --build-arg LEM2_EXPECT=<commit sha>
```
建置過程會從 GitHub 稀疏下載程式碼與兩份資料來源清單，不需要整個 300 MB 的 repo。

## 2. 先驗證環境
```bash
docker run --rm lem2:20261128 version      # 程式 commit 與套件版本
docker run --rm lem2:20261128 selftest     # 離線測試（約 1 分鐘）
docker run --rm -v "$PWD/lem2-work:/work" lem2:20261128 smoke
```
`smoke` 會用 `UCI20:iris` seed 1 跑兩種實驗，再和映像裡附的已發布結果逐值比對，最後應顯示 `SMOKE PASS`。

## 3. 執行
所有輸出都寫到容器內的 `/work`，請掛載一個主機資料夾（例如 `-v "$PWD/lem2-work:/work"`）。在 Linux 主機上建議加 `--user "$(id -u):$(id -g)"`，避免輸出檔案的權限問題。

```bash
# 單一資料集
docker run --rm -v "$PWD/lem2-work:/work" lem2:20261128 run expanded UCI20:iris 1,2,3
docker run --rm -v "$PWD/lem2-work:/work" lem2:20261128 run protocol EXT7:nursery 1

# 全部資料（有記憶體保護的平行排程）
docker run --rm -v "$PWD/lem2-work:/work" lem2:20261128 run-all expanded --max-jobs 8 --mem-budget-gb 12
docker run --rm -v "$PWD/lem2-work:/work" lem2:20261128 run-all protocol --datasets UCI20:iris,EXT7:nursery

# 進度與比對
docker run --rm -v "$PWD/lem2-work:/work" lem2:20261128 audit expanded
docker run --rm -v "$PWD/lem2-work:/work" -v "$PWD/published:/ref" lem2:20261128 verify /work/expanded /ref
```
- 資料集名稱用 `lem2 list` 查（共 188 份）。
- 已完成的模型會存成檢查點；中斷後重跑同一個指令會自動接續，不會重算。

## 4. 兩個實驗
| 名稱 | 內容 | 已發布結果 |
|---|---|---|
| `expanded` | 188 份資料 × 42 Seeds × 4 情境（集中式、Fed IID、α=0.5、α=0.1）× 6 策略 × 2 規則版本 | 分支 `research/expanded-42seeds-20261120` 的 `docs/research/expanded_188_42seeds/checkpoints/` |
| `protocol` | 同樣的組合，在同一個外層 20% 測試集上比較「80/20」與「80(64/16)/20」 | 執行中（2026-11-28 起） |

預設每個模型上限 2,700 秒，與已發布主實驗的合約相同。若要放寬時限，可傳入第 4 個參數 `TIMEOUT_S`，或在 `run-all` 加 `--timeout`；放寬後結果屬於另一份合約，要和主實驗分開陳述。

## 5. 資源需求與已知限制
- 每個模型只用 1 個 CPU 核心；平行度由 `--max-jobs` 決定。
- 記憶體大致是 **109 MB + 2 bytes × 規則數 × 訓練列數**。180 份資料每個模型都在 1.1 GB 以下。
- `openml_1169`、`openml_42732` 每個模型需要數十 GB 以上的記憶體和超過 30 小時，在一般機器上跑不完，見 `docs/research/expanded_188_42seeds/status_20261128/`。
- **記憶體保護的限制**：排程器讀的是 `/proc/meminfo`。在 Docker 裡它看到的是主機的記憶體，而不是 `--memory` 給容器的上限。如果用 `--memory` 限制容器，請把 `--mem-budget-gb` 和 `--max-jobs` 設得比容器上限小。
- 第一次跑會下載資料；下載失敗時會留下 `SOURCE_FAILURE.json`，重跑即可再試。

## 6. 與已發布結果的關係
- 映像中的預測程式包含「位元集合聯集」加速（`fedrs/predict.py`）。它的分數和預測與原始實作**完全相同**：
  - 隨機比對與真實資料逐值比對都已驗證；
  - `smoke` 也會再驗證一次。
- 執行合約（`RUN_MANIFEST.json`）裡的 `git_revision` 是這個映像的程式 commit，不會和已發布主實驗的 `56e293c` 相同；所以要比對的是**結果**，不是合約。

## 7. 不建置、直接載入映像檔（離線發佈）
已建好的映像檔（約 256 MB，gzip 壓縮）可以直接拷給別人：
```bash
docker load -i lem2_20261128_image.tar.gz        # 載入後名稱為 lem2:20261128
sha256sum lem2_20261128_image.tar.gz             # 應為 1edb7544baaa33a2beaf1865c0b88eab0568557586d74d9ab0883612277add0c
```
映像 ID：`sha256:92b4a5e15f91fab325e0b69c5ed78e5ba75977cdbf22063c6ccda974f92ac1f3`，程式 commit：`5a752eb`。

## 8. 驗收紀錄（2026-11-28，WSL2 Ubuntu + Docker 29.1.3）
| 檢查 | 結果 |
|---|---|
| `lem2 version` | commit 5a752eb；Python 3.12.3、numpy 2.3.5、pandas 2.2.3、scipy 1.18.1、pyarrow 26.0.1 |
| `lem2 selftest`（`--network none` 斷網） | 40 passed |
| `lem2 smoke` | expanded 4/4、protocol 4/4 與已發布結果逐值相同，SMOKE PASS |
| `lem2 run-all expanded --datasets UCI20:iris` | 42 Seeds × 4 情境共 168 個模型，與已發布結果 168/168 逐值相同 |


## v2（2026-12-02）：三種切分、永久排除、cgroup 記憶體、本機建置

**範圍**：註冊 188 份、可執行 186 份、永久排除 2 份（`OML51:openml_1169`、`OML51:openml_42732`，EXCLUDED_RESOURCE_LIMIT，
`docker/DATASET_EXCLUSION_REGISTRY.json`）。排除資料集不會被 `lem2 run`、`lem2 run-all`（`--datasets` 會被拒絕，
exit code 3）或 `docker/orchestrate.py` 排程，也不會被重試。

| 實驗 | 指令 | 切分 |
|---|---|---|
| expanded | `lem2 run expanded <DATASET> <SEEDS>` | 80(64/16)/20 模型，六策略（主實驗） |
| protocol | `lem2 run protocol <DATASET> <SEEDS>` | 80/20 與 80(64/16)/20 |
| p602020 | `lem2 run p602020 <DATASET> <SEEDS>` | 80(60/20)/20 |

- **V1 frozen**：程式為 `research/protocol-602020-20261130`（21ce17d5，內含 d24d1cc 與 accel 805ade0）加上本 docker/ 目錄。
  Python 依賴與主實驗環境相同（`requirements-docker.txt`，17 個 `==` 版本）。
- **記憶體**：`lem2 run-all` 會讀取容器的 cgroup 上限（v2 `memory.max`／v1 `memory.limit_in_bytes`），
  把 `--mem-budget-gb` 限制在「上限 − 1 GB」。請用 `docker run --memory=8g ...` 設定上限。
- **Resume**：重跑同一個 `/work/<experiment>` 會跳過已驗證完成的模型。
- **本機建置（不需 push）**：`bash docker/build_local.sh [TAG]` 以 `git archive` 打包目前 commit（工作目錄必須乾淨），
  使用 `docker/Dockerfile.local` 建置；映像檔內 `/opt/LEM2_COMMIT` 記錄來源 commit（`lem2 version` 會顯示）。
- **從 GitHub 建置 v2**（不需本機原始碼）：`docker build -t lem2:v2 --build-arg LEM2_REF=research/lem2-docker-v2-20261202
  --build-arg LEM2_EXPECT=<commit> -f docker/Dockerfile docker/`。本分支 `docker/Dockerfile` 的預設 `LEM2_REF` 已指向 v2；
  `LEM2_EXPECT` 會斷言 clone 到的 commit。
- **驗收**：`lem2 selftest`（離線，含排除與 CLI 測試）、`lem2 smoke`（UCI20:iris seed 1 三種實驗，與內附參考結果逐位比對，需網路下載 iris）。

### 正式執行規則與已知繞過風險（必讀）
- **正式執行一律透過受控 Runner**：`lem2 run`、`lem2 run-all` 或 `docker/orchestrate.py`。這些路徑會讀取
  `DATASET_EXCLUSION_REGISTRY.json`，拒絕永久排除的資料集（exit code 3），不會重試，也不會重新排程。
- **已知繞過風險（保留，不修改凍結程式）**：凍結的實驗模組本身**沒有**檢查排除 registry。若繞過 `lem2`，
  手動執行 `python -m <實驗模組> --dataset OML51:openml_1169 ...`，仍會啟動運算。這種執行不屬於正式執行，
  結果不得併入正式結果。
- 凍結模組的 `--audit`（`lem2 audit`）仍以註冊的 188 份為分母；可執行 186 份的完成度以 `lem2 list` 與 orchestrator 為準。
- 解除排除需要研究者明確授權，並在 registry 中更新證據；不得以加大資源或切換協定的方式自行重試。
