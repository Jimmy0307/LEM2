# Phase 3 V3 — Final Implementation Summary（本機，2026-12-07）

## 狀態
- **本機開發與驗證已完成；V3 Release 尚未發布。**阻擋原因：遠端 `dc2a706`（acceptance record 與額外 launcher）尚未取回及整合（Q1）。
- 分支 `research/phase3-v3-optimized-20261207`（基底 `6ff5cfa0`），commit 只在本機，**未 push、未打 tag**。main、原始 tag、凍結模組與 `phase3/config.py` 都沒有改動，params SHA 實測為 `a55bfdfb…157c`。
- 沒有啟動 50 datasets pilot 或 42 seeds，沒有遠端開發，沒有操作遠端程序。

## 交付物
| 類別 | 檔案 |
|---|---|
| P2 精確演算法 | `phase3/fast/{reduct,greedy,induce,predict}.py`、`controls.py`（BudgetDisc 與快速路徑） |
| P1 可靠性 | `armstore.py`、`parity.py`、`resources.py`、`scheduler.py`、`runner.py` |
| 驗證工具 | `compare_v2_v3.py`、`checkpoint_audit.py`、`acceptance_v3.py`、`bench_v3.py` |
| 契約與部署 | `phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json`（DRAFT）、`docker/phase3/remote_run_v3.sh` |
| 測試 | `tests/test_phase3_v3_exact.py`（423）、`test_phase3_v3_scheduler.py`（21，其中 1 個是容器內的 OOM drill）、`test_phase3_v3_integration.py`（4）、`v3_fake_runner.py` |
| 文件 | 本目錄：AMENDMENT_A5、CONTRACT_V3、EXACT_REDUCT_CORRECTNESS、COMPUTATION_DAG、RESOURCE_SCHEDULER_SPEC、BACKEND_INTEGRATION_SPEC、CHECKPOINT_COMPATIBILITY_REPORT、ACCEPTANCE_REPORT、DEVELOPMENT_LOG、OPTIMIZATION_ABLATION.csv、SCALE_MICROBENCH.csv、SHA256SUMS.txt |

## 效能比較（本機實測；只適用於這些輸入）
**端到端（真實資料，單一程序）**
| 工作量 | V2 | V3 | 倍數 |
|---|---|---|---|
| iris+1480+ecoli，seeds 1–2，3 protocols，evidence all（18 tasks） | 7m50s | 1m07s | 7.0× |
| openml_40994，seed 1，60_20_20 | 10m27s | 18.9s | 33× |
| ablation 工作量（4 datasets、seed 1、60_20_20） | 769.3s（V2 code）／766.9s（V3 all-off） | 30.5s | 25.2× |

**Ablation（每次關閉一項；wall 相對 all-on；15 種設定全部逐欄相同）**
| 關閉項目 | wall 倍數 | 說明 |
|---|---|---|
| fast_reduct | 22.3× | 主要來源：壓縮表 + 增量 POS + core pruning |
| single_dedup | 1.24× | |
| rule_table_cache | 1.21× | 省下 70,040 次字串欄轉換 |
| disc_reuse | 1.15× | 約簡搜尋增加 39,000 個子集（F1 不能沿用 C1，因為輸入鍵改變） |
| f1_compatible_reduct | 1.11× | 34 次 F1 global reduct 都由 C1 沿用 |
| min caches | 1.12× | |
| b2_reuse | 1.06× | 908 次 B2 複製 |
| bitset_support | 1.03× | |
| core_pruning、slim_lem2、greedy_iter、lean_evidence | 0.93–1.00× | 在這些小資料上沒有可量測的效益（evidence=all 時 lean_evidence 不生效） |

峰值 RSS（整個程序）在所有設定都約 193–195 MB；這批小資料上沒有記憶體差異。

**Micro benchmark（合成資料，逐步規模，每次一個子程序，上限 180 秒）**
- 精確約簡在所有完成的案例都與凍結版一致，速度 3.8×–2,915×：
  - 不一致表 20k×12：57.7s → 0.031s；
  - 重複物件 20k×12：67.3s → 0.023s；
  - 無 core 20k×14（32 個等價約簡）：25.2s → 0.093s；
  - 最壞的中等大小 5k×14：8.7s → 0.011s。
- 100k×12 時凍結版超過 180 秒，V3 只要 0.12s（252 MB）。
- 高基數與空約簡等簡單案例只有約 4–5×。
- Greedy：200–2,000 屬性約 1×。迭代版的價值在於不會 RecursionError，而不是速度。

**注意**：review 階段的 16×、85×、97.7% 只是 prototype 的證據；本表數字也只適用於上述資料與規模，**不外推**到 covertype（581k×54）或 openml_42769（1M×28）。這些資料的資源需求要等 V3 遠端 acceptance 與 per-arm RSS 校正後才能估計。

## 剩餘風險
1. **dc2a706 未整合**：遠端 acceptance record 與 launcher 可能和 V3 的修改衝突；整合後需重跑 gate 1–14。
2. **Memory tier 是暫定值**：S/M/L/XL 的門檻與預留量還沒有用遠端實測校正。第一次遠端 V3 acceptance 應讀取 `resources.arm_peak_rss_mb` 來校正。
3. **ARM64（DGX Spark）未驗證**：只驗了 x86_64 容器。
4. **cgroup 版本**：OOM 偵測依賴 cgroup v2 的 `memory.events`（v1 有退路）；遠端 Docker 的 cgroup 版本要在遠端 OOM drill 中確認。
5. **大型資料的精確約簡**：MAX_EXACT_FEATURES = 16 不變。covertype（54 欄）與 openml_42769（28 欄）的 FULL budget 超過上限，屬於設計上限（SCIENTIFIC_CAP）；但它們 k ≤ 16 的 budget（F2…F16）在 58 萬到 100 萬列上的實際時間與記憶體，本機沒有量測（本機上限 100k 列的合成資料）。
6. **scheduler 本身**：pure Python 單程序。scheduler 若崩潰，可以靠 ledger 加 orphan 處理恢復，但 scheduler 被 OOM 殺掉時不會開啟 breaker，需要人工判斷。
7. **測試環境**：本機 venv 缺 sklearn（兩個無關測試失敗），容器內的結果見 ACCEPTANCE_REPORT gate 14。

## 下一步（需要人工或遠端）
1. 原遠端執行者依 Q3 停止並封存 V2 pilot，回報實際 checkpoint 數。
2. 取回 dc2a706、其 acceptance record 與額外 launcher，交給本機整合（diff，再重跑 gates）。
3. 遠端（DGX）依序執行：
   - `remote_run_v3.sh acceptance [V2_RUN]`；
   - `remote_run_v3.sh oom_drill`；
   - `remote_run_v3.sh audit_v2 <V2 pilot>`。
   以結果校正 tier 後重新凍結 contract V3，再由人工批准正式 pilot。
