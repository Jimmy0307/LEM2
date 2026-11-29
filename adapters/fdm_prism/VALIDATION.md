# Validation evidence / 驗證紀錄

Validated locally on 2026-11-29, Python 3.12.3, aarch64, one CPU core per test process, single-thread BLAS/OpenMP. The approved numerical environment is NumPy 1.26.4, pandas 2.2.3, scikit-learn 1.5.2 and SciPy 1.17.1.
本機於 2026-11-29 驗證；測試各使用一個核心與單執行緒，未啟動大型 Benchmark。

| Check / 項目 | Observed result / 實測結果 |
| --- | --- |
| Original FDM API suite before installing PRISM / 安裝前 Core 測試 | 13 passed |
| Adapter tests / Adapter 測試 | 26 passed |
| Combined suite with installed adapter / 安裝後合併測試 | **39 passed in 1.76s** |
| Native parity / 原 PRISM 對照 | 4 modes × 2 transforms; ordered rules, support/provenance, preprocessing, per-row labels, coverage/candidates and metrics agree |
| Installed entry point / 套件註冊 | `prism` AVAILABLE |
| Source checkout with legacy path / 含 legacy 路徑 | Both `lem2` and `prism` AVAILABLE |
| CLI batch / CLI 批次 | 8/8 SUCCESS (4 scenarios × PRISM/majority) |
| Resume / 再次續跑 | 8/8 SKIPPED_VERIFIED; test verifies receipt mtimes unchanged |
| Named baseline / 明訂 baseline | 4 matched comparisons against majority |
| Wheel-only clean environment, cwd outside repo / 乾淨 Wheel 環境 | Core, PRISM and adapter loaded from site-packages; 8/8 batch SUCCESS |
| Dependency resolution / 套件相依性 | pip check passed in development and wheel-only environments |

The two original Core tests that exercise *missing* reserved plugins now simulate empty optional entry-point discovery. This keeps their missing-plugin/Spark failure assertions valid even when an optional PRISM adapter is installed. Other Core assertions are unchanged; no production Core code is modified.
兩個原本假設 PRISM 未安裝的測試，改為明確模擬沒有外部插件的環境；保留其失敗契約，避免合法安裝 PRISM 後誤報。其餘 Core 斷言與正式 Core 程式不變。

The adapter is based on PRISM_Lung commit `1bc47e0f0849afba1217cac49b87f73b9d3fa887`, with recursive package source SHA-256 `c216a17cf21926b73771fb205ed1d217cf9c0790295f01097caf0de1466d1d73`. Source modification without updating the validated adapter fails before checkpoint reuse. PRISM learning/preprocessing/inference sources are now included byte-for-byte in `vendor/PRISM_Lung` and installed as the `federated-prism` distribution. Their content is unchanged from the recorded origin.
來源固定如上；完整追蹤快照已內附於 `vendor/PRISM_Lung`，演算法本體與原版本逐位元一致；內容漂移會拒絕沿用舊 Checkpoint。

## Reproduce / 重現

From the FDM repository root after installing the pinned PRISM dependency and adapter:
安裝固定版 PRISM 與 Adapter 後，在 FDM 根目錄執行：

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q \
  tests/test_federated_decision_making_package.py adapters/fdm_prism/tests
PYTHONPATH="$PWD" .venv/bin/fdm algorithms
.venv/bin/fdm batch --manifest adapters/fdm_prism/examples/jobs.json --output outputs/prism_acceptance
.venv/bin/fdm batch --manifest adapters/fdm_prism/examples/jobs.json --output outputs/prism_acceptance
.venv/bin/fdm compare --results outputs/prism_acceptance --baseline majority --csv outputs/prism_acceptance/paired.csv
```

Wheel builds: `python -m pip wheel --no-deps . ./adapters/fdm_prism ./adapters/fdm_prism/vendor/PRISM_Lung -w /tmp/prism-wheels`, then install the three wheels in a clean environment. All first-party source is in this branch; separate PRISM repository access is no longer required. No token or repository credential is included here. CI execution and collaborator approval have not been claimed.
三個 Wheel 都可由此分支建置後安裝到乾淨環境，不再需要另一個 PRISM repository 的存取權。本次沒有宣稱 CI 已執行或合作者已核准。

## Limits / 限制

These are deterministic synthetic acceptance tests. They do not validate a historical PRISM grid, real-data performance, all numerical corner cases, a privacy protocol, Spark deployment, Docker or the unavailable third-party GitHub PRISM backend. FDM partitioning is explicitly different from the historical PRISM splitter; same-row parity is the scope. No Test-based parameter selection, silent imputation, LEM2 reduct or LEM2 policy is introduced. The adapter pins one dependency revision/runtime rather than silently accepting future versions.
僅驗證小型合成資料與相同列分配的對照；未驗證歷史 grid、真實資料效能、所有數值角落案例、隱私協定、Spark、Docker 或停用的第三方 backend。不以 test 選參數，不隱性補值，不加入 LEM2 約簡或投票法。

## Self-contained handoff / 單一 Repo 交接

Adapter 0.1.1 includes all 124 tracked files from the pinned PRISM_Lung origin, approximately 650 KB. The recursive executable-package hash is unchanged. After switching installation to the vendored source: 39 combined tests passed in 2.51s; the upstream unittest suite passed 7 tests; all 52 preserved source hashes passed. The complete snapshot retains its original NOTICE and excludes the third-party runtime that upstream intentionally omitted. Environments, real data and historical large results are not included.

Adapter 0.1.1 內附原始固定版本的全部 124 個追蹤檔案，約 650 KB；演算法 package hash 不變。改由內附來源安裝後，39 項合併測試、7 項原 PRISM 測試、52 個原始碼 hash 都通過。來源 NOTICE 保留，原本就缺席的第三方 runtime 仍未加入；未包含環境、真實資料與歷史大型結果。
