# Memory Scaling Report（本機；工程測試，非正式研究結果）

資料：covertype（581,012×54）與 openml_42769／Higgs（1,000,000×28）。抽樣方式是以 `perm_seed=20261207` 產生一個排列，取前 n 列，再依原始順序排好，所以各個大小是巢狀的。full 樣本的 SHA 與 FETCH 驗證過的 prepared frame 完全相同（`evidence/BENCH_SAMPLE_MANIFEST.csv`）。
設定：seed 1、protocol 60_20_20、SOURCE ordering，budget F6／F12／F16，arms C0、C1、F1、F2、F3、C1G，evidence none。
資源限制：
- 每個單元一個子程序，單執行緒；
- 1k–100k：wall 上限 1,800 s、RSS 上限 3 GiB；full：wall 上限 1,800 s、RSS 上限 5.5 GiB；
- 每個 arm 的 timeout 600 s（凍結的本機值）；
- 主機 MemAvailable 低於 1.2 GiB 時停止。

本輪**沒有任何單元因記憶體被停止**（沒有 RSS cap、host guard 或 OOM）。所有 censor 都是 wall 上限造成的。完整數字見 `REAL_DATA_SCALING_BENCHMARK.csv`；`evidence/MEMORY_SCALING_TABLE.md` 是按單元排列的表。

## 1. 端到端 budget job 的程序峰值 RSS（MB）
| 資料 | rows | F6 V2／V3 | F12 V2／V3 | F16 V2／V3 |
|---|---|---|---|---|
| covertype | 1,000 | 170／171 | 172／173 | 174／174 |
| covertype | 10,000 | 201／200 | 212／214 | 217*／216 |
| covertype | 50,000 | 363／367 | 366／377 | —／400 |
| covertype | 100,000 | 521／447 | 521／486 | —／557 |
| covertype | 581,012（full） | 2,211／1,949 | 2,211*／1,982 | —／2,033* |
| Higgs | 1,000 | 168／168 | 173／174 | 174／175 |
| Higgs | 10,000 | 185／184 | 258／263 | 263*／293 |
| Higgs | 50,000 | 273／262 | 470*／492 | —／305* |
| Higgs | 100,000 | 373／362 | —／760 | —／— |
| Higgs | 1,000,000（full） | 2,134／1,958 | —／2,174* | —／— |

`*`＝在 wall 上限被 censor，數值是被停止時的峰值（下界）。`—`＝較小的大小已經 censor，依規則不再擴大。

## 2. 觀察
1. **記憶體不是本機的限制，時間才是。** 最大的程序峰值約 2.2 GB：V2 在 covertype full 上，V3 在 Higgs 1M 的 F12（被 censor）。這都遠低於 5.5 GiB 上限，也低於主機約 9.7 GB 的 RAM。
2. **記憶體主要隨列數成長，與 k 的關係較小。** 從 100k 到 full（5.8 倍或 10 倍列數），峰值大約變成 4–5 倍。在 full 規模，V3 每列約 3.4 KB（covertype）和 2.0 KB（Higgs），包含載入的資料、layout 與三個 split。
3. **V3 的記憶體不比 V2 多。** 50k 以下，兩者都完成的單元差距在 ±3% 以內（例如 covertype 50k F12：V3 377 vs V2 366 MB）。100k 以上 V3 低 3–14%（例如 covertype full F6：1,949 vs 2,211 MB；Higgs 1M F6：1,958 vs 2,134 MB）。V3 沒有用記憶體換取速度。
4. **單一 arm 的峰值**（V3 每個 arm 會重設 high-water mark）在 covertype full F12 約 1.6–1.9 GB；同一 job 中各 arm 互相差異不大。
5. **精確約簡 primitive 幾乎不吃記憶體。** V3 在 1M 列 F16 為 442 MB，在 581k F16 為 295 MB，與凍結版同規模的數字相近（凍結版在 1M F12 為 372 MB，被 censor）。壓縮表沒有額外的記憶體負擔。
6. **FETCH 和抽樣**的峰值分別為 3.0 GB 和 2.4 GB（同時載入兩個大資料）。這是單次的前置成本。

## 3. 對遠端 memory tier（暫定值）的含意
- 契約 V3 的 tier 是以 rows×(k+2) 分級，並設定 `row_floors: ≥300,000 列 → L（預留 8 GiB）`。本機實測 full 規模的單一程序峰值 ≤2.2 GB，所以 L 的預留約為實測的 3.6 倍，**偏保守，但不會發生 OOM**。
- 這只是 x86_64 本機在 evidence none 下的單一 seed／protocol 實測，**不能直接當作遠端的校正值**。遠端第一次 V3 acceptance 和 pilot 的 `resources.arm_peak_rss_mb` 才是正式的校正依據（契約 `tiers_status: PROVISIONAL` 不變）。

## 4. 時間的限制（與記憶體分開說明）
- V3 在 wall 上限（1,800 s／budget job）被 censor 的有：
  - covertype full F16；
  - Higgs 50k F16；
  - Higgs 1M F12。
- 原因不是約簡（在這些規模，core 等於全部特徵，只評估 1 個子集）。`evidence/LEM2_PROFILE_*.txt` 的 profile 顯示，時間幾乎都花在**凍結的 LEM2**（`roughset/core.py`：`complex_block`、`remove_redundant_complexes`、`choose_best_pair`）。
- 遠端每個 arm 的 timeout 是 3,600 s，job 也沒有 1,800 s 的上限。但 Higgs 的高 k、大列數 budget 仍**可能**有 arm 超過 3,600 s，而被記為 RESOURCE_BLOCKED。本機沒有測出這些情況的實際耗時，所以**不做外推**。
