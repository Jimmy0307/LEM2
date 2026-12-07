# Final HEAD Acceptance（本機，2026-12-07）

基準 commit：`d3d772dbe1d7bc4038a1ca3d5d1e32568c20ad7a`（分支 `research/phase3-v3-optimized-20261207`）。
全部 gate 都在乾淨的 detached worktree `/home/user/lem2_v3_acc` 上執行（`git status --porcelain` 為 0 行）。V2 對照 tree 為 `6ff5cfa0`，同樣是乾淨的。
本輪沒有修改任何科學定義，也沒有新增功能。V2、V3 的所有比對 run 都是本輪重新產生，沒有沿用舊結果。

## 1. 身分與完整性
| 項目 | 結果 |
|---|---|
| 凍結目錄 `roughset/ fedrs/ harness/ phase3/config.py` | `git diff 6ff5cfa0 HEAD`：**0 行** |
| params SHA | `a55bfdfb58914525ddaa530af28f16009111c4ade69e82df8b02b711d363157c`（不變） |
| scientific params SHA | `205b8f94f5c14eddd72deb01f51e93210ce5cf4cb676bf7d7f85b7762dd70ef8` |
| resource limits SHA ／ local guards SHA | `72409453…1a93` ／ `68770466…4681` |
| execution version | `phase3-v3-exec-20261207` |
| Contract V3 | SHA `ba00798e26efa89b63f3907399faee157ea8a0b3e603e24f37ddbe69568d48d2`，status `DRAFT_LOCAL_V3_NOT_RELEASED`，contract 內記錄的 params / scientific SHA 與程式碼相同 |
| `docs/research/phase3_v3/SHA256SUMS.txt` | `sha256sum -c`：22/22 OK |
| main | 本機只有 `origin/main` 追蹤 ref（`31b078bb`，沒有本機 main 分支）；V3 commit 只存在於 V3 分支（`6ff5cfa0..d3d772db` 共 4 個），沒有任何 tag 包含它們。**main 未修改，未 push，未打 tag** |

## 2. x86_64 image 以 HEAD 重新 build
- build context：`git archive d3d772db docker/spark docker/phase3`（不使用工作目錄）。context 內各檔的 SHA 記錄在 `evidence/build_context_sha256.txt`。
- 兩層 image 都以 `--no-cache` 重新 build，並加上 label `lem2.commit=d3d772db…`：
  - base：`lem2-spark:4.0.5-v3-d3d772db`，`sha256:54ed30a3…`；
  - phase3：**`lem2-phase3:v3-d3d772db`**，`sha256:f22b365cf60aaaeb7850464a9961d40e373766c822dfb953f2528bb895176c92`，amd64/linux。
- image 內版本：Python 3.12.3、numpy 2.3.5、pandas 2.2.3、scipy 1.18.1、pyarrow 26.0.1、pyspark 4.0.5。
- 新 image 與舊 image `lem2-phase3:v1-20261203` 的 `pip freeze` **完全相同**。V3 沒有新增依賴，lock 檔也沒有變更。

## 3. 14 個 gate（全部在 d3d772db 上重跑）
| # | Gate | 本輪證據 | 結果 |
|---|---|---|---|
| 1 | 數學定義與既有單元測試 | `PYTHONPATH=src pytest tests/`。V3：**844 passed、2 failed、16 skipped**（398 s）。V2：398 passed、2 failed、15 skipped。失敗的是同兩個 sklearn 測試，處理方式見 §4 | **PASS**（無回歸） |
| 2 | Exact reduct oracle | 包含在 gate 1 的套件中（`test_phase3_v3_exact.py` 423 項全部通過） | **PASS** |
| 3 | V2/V3 逐欄比對 | 本輪重跑的 V2 與 V3。small（iris+1480+ecoli、seeds 1–2、3 protocols、evidence all）：504 checkpoints、1,716 arms、54,388 fields，差異 **0**。40994：28 checkpoints、168 OK arms，另有 14 個兩邊都被 block 的 arm，4,956 fields，差異 **0**。evidence none：252 checkpoints、858 arms、25,764 fields，差異 **0**。三組的 success set 都沒有變化 | **PASS** |
| 4 | F3/F4 獨立 parity | acceptance P：264 列，失敗 0。acceptance I：獨立性違規 0 | **PASS** |
| 5 | Historical 36/36 | acceptance H：36 列，不符 0 | **PASS** |
| 6 | Step D 零差異 | acceptance D：14,256 列，不符 0 | **PASS** |
| 7 | 執行順序不變性 | acceptance A vs B：差異 0 | **PASS** |
| 8 | Arm checkpoint resume | acceptance A vs C：差異 0 | **PASS** |
| 9 | SIGKILL 恢復 | acceptance K：第一次 exit 4（breaker），resume 後 exit 0。被殺 arm 的 attempts：failure_class 為 `[KILLED_UNATTRIBUTED, null]`，outcome 為 `[INTERRUPTED, OK]`；被殺之前已完成的 arm 未重算；A vs K 差異 0 | **PASS** |
| 10 | OOM circuit breaker | gate 1 套件中的 scheduler fault-injection 測試全部通過。真實 kernel OOM：`remote_run_v3.sh oom_drill`（新 image、1 GB 容器）1 passed | **PASS** |
| 11 | Greedy 高維 | 包含在 gate 1（900／1,200／2,000 屬性的測試） | **PASS** |
| 12 | Cache 一致性（ablation） | 15 種設定 `not_identical_or_failed: []`，每種設定 468 個 arm | **PASS** |
| 13 | Checkpoint 相容性稽核 | 對本輪 V2 run：504/504 `COMPATIBLE_V2`；抽樣 16 個以 V3 重算，1,718 fields 差異 0；resume 預設拒絕（`v2_files_untouched`）；`--accept-v2-checkpoints` 只補算缺少的 budget，240 fields 差異 0 | **PASS（本機）** |
| 14 | 容器 acceptance | `LEM2_PHASE3_IMAGE_TAG=lem2-phase3:v3-d3d772db remote_run_v3.sh acceptance`（8 CPU、8g、`--network none`、repo 唯讀掛載）：pytest **457 passed、28 skipped、0 failed**；`acceptance_v3` **ACCEPTANCE_PASS**，紀錄中 `commit=d3d772db…`、`image=lem2-phase3:v3-d3d772db`、contract／params／scientific SHA 都與 §1 相同；步驟 A–V 與本機逐項相同 | **PASS（x86_64）** |

本機 acceptance（`LEM2_COMMIT=d3d772db…`）同樣是 ACCEPTANCE_PASS。兩份紀錄見 `evidence/LOCAL_ACCEPTANCE_RECORD_d3d772db.json` 與 `evidence/CONTAINER_ACCEPTANCE_RECORD_d3d772db.json`。

**容器 acceptance 與 commit 的對應**：
- launcher 會拒絕不乾淨的 tree；
- `COMMIT` 取自 `git rev-parse HEAD`，以 `LEM2_COMMIT` 傳進容器，並寫入 record；
- image tag 與 label 都帶這個 commit；
- worktree 是 detached 在 d3d772db 上的乾淨 checkout。

## 4. sklearn 造成的 2 個既有測試失敗
- 失敗的測試：`tests/test_layer2_controlled.py::test_ripper_prototype_never_injects_default`、`::test_ripper_single_class_default_separate`。
- 原因：`src/federated_decision_making/layer2_ripper.py:9` 在 module 層級 `from sklearn.model_selection import train_test_split`。根目錄的 `requirements*.txt` 和 `pyproject.toml` 都沒有宣告 scikit-learn；只有 `adapters/fdm_prism` 宣告 `scikit-learn==1.5.2`。測試只對 `fdm_prism` 做 `importorskip`，沒有對 sklearn 做。
- 驗證：
  - 用隔離 overlay `pip install --target …/sklearn_overlay scikit-learn==1.5.2 joblib==1.4.2 threadpoolctl==3.5.0` 安裝 repo 自己宣告的版本，**不修改 venv**；
  - 加上 overlay 後，V3 與 V2 的 `test_layer2_controlled.py` 都是 **20 passed、10 skipped、0 failed**。
- 結論：這是根目錄測試環境少了一個依賴宣告，與 Phase 3 無關（layer2 RIPPER 模組最後一次修改是 `aa8be93e`，比 Phase 3 早）。V2、V3 的情況完全相同。依「本輪不新增功能」的要求，**不修改測試或依賴檔**，只在此記錄。之後若要修正，有兩種做法（待人工決定）：在 `requirements-dev.txt` 加上 `scikit-learn==1.5.2`，或在這兩個測試加上 `pytest.importorskip("sklearn")`。
- 容器內：image 不含 sklearn，但容器 acceptance 只跑 Phase 3 的測試檔，所以不受影響。

## 5. 時間（本輪，與其他 gate 同時執行，所以比單獨執行時慢）
| 工作量 | V2 | V3 |
|---|---|---|
| small，evidence all（18 tasks） | 9m14s | 1m25s |
| openml_40994，seed 1 | 11m49s | 22.5s |
| ablation 工作量 | 796.6 s（V2 code）／782.9 s（V3 all-off） | 35.3 s（all-on） |

## 6. 仍待完成（不在本機範圍）
- 遠端 `dc2a706` 尚未取回、整合；整合後必須重跑 gate 1–14。
- **ARM64（DGX Spark）acceptance 與 OOM drill 待完成**：只驗了 x86_64。
- 遠端 V2 pilot 的封存與 `audit_v2` 待原執行者完成（Q3）。
