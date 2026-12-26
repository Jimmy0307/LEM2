# 01 研究設計

**狀態**：本文件在 42-seed 正式執行**之前** commit；執行後如有修改，只列在第 9 節。
**分支**：`research/closure-norule-partition-20261223`，起點 `15b4adfd`（`research/v5-exact-reduct-engine-20261215`）。

## 1. 程式基準怎麼選

| 事實 | 證據 |
|---|---|
| LEM2 數學核心在盤點的 13 個分支完全相同 | `roughset/core.py` 的 Git blob 都是 `d5281444` |
| 聯邦合併與分割程式也相同 | `roughset/federated.py` 都是 `c8e455a5` |
| 評估程式有兩個版本，只差平手時的 default class | `evaluation.py`：`e50499d6`（多數分支）與 `05e72721`（centralized-iid、controlled-mechanisms） |
| v5 分支包含 full-factorial、redesign、phase3、phase3-v3.1 與其 hotfix | `git merge-base --is-ancestor` |

選 v5 分支當起點，是因為它包含上述歷史與測試，不是因為它最新。v5 自己新增的 reduct 引擎仍標為實驗性，本研究**不使用**。

本研究實際使用的既有程式：`roughset/core.py`（canonical LEM2）、`roughset/federated.py`（stratified、Dirichlet）、`roughset/preprocessing.py`、`roughset/reduct.py`、`v4/lem2_bitset.py`、`fedrs/predict.py`、`phase3/fast/predict.py`。

## 2. 研究問題與變數

| RQ | 自變數 | 主要應變數 |
|---|---|---|
| RQ1 分割方法 | 6 種 Client 分割 | NoRule、Conflict、Effective Decision Coverage |
| RQ2 NoRule 成因 | 逐列反事實；特徵數、bins、reduct、訓練量 | 各原因占比 |
| RQ3 規則策略 | 8 個策略臂 | 答對率（NoRule 算錯）、Conflict、規則數 |
| RQ4 協作增益 | Centralized、Local-only、Federated | 同上 |
| RQ5 穩定性 | 42 seeds、14 個資料集、Client 異質性 | 方向一致性、區間 |

**固定的條件**：3 個 Client；全部特徵；連續特徵 3 等寬 bins，邊界只取自訓練列；外層 80/20 隨機切分，同一 seed 的所有方法共用同一份測試集；canonical LEM2；主要預測政策 `STANDARD_VOTING`（權重 = 全部 Client 上的 rule support）。

**NoRule 一律算錯**（指導教授 12/21 的要求）。舊制「猜 default class」的分數另外列出。

## 3. 資料

14 個公開 UCI 資料集：nursery、car、tictactoe、balance、krkp、mushroom、voting、cmc、german、heart、wdbc、glass、yeast、vehicle。另有 2 個帶受試者編號的資料集，只用於 E5：parkinsons（32 人、195 列）與 diabetes130（從至少就診 2 次的病人中固定抽 1,000 人、2,761 列）。

選擇理由：涵蓋「全類別型且無矛盾」到「連續且類別重疊」的範圍，並包含教授指定的 nursery。這是**立意抽樣**，不是所有資料集的隨機樣本。原始檔不進 Git；`SOURCES.json` 記錄網址與 SHA-256。

## 4. 分割情境

| 代號 | 做法 | 角色 |
|---|---|---|
| E1 `RANDOM_PERM` | 隨機排列後切 3 份，無放回 | 基準（教授建議） |
| E2 `STRATIFIED` | 歷史研究稱為「IID」的方法：各類別內洗牌後輪流分配，無放回 | 對照 |
| E3 `DIRICHLET_0.5`、`DIRICHLET_0.1` | Label-skew Non-IID，無放回 | 對照 |
| E4 `UNEQUAL` | 隨機排列後切 60/30/10 | 對照 |
| E5 `GROUP` | 整位受試者分給同一個 Client | 另一組資料集 |
| E6 | 只在各 Client **內部**做 bootstrap，看規則是否重現 | 規則穩定性 |
| 負對照 `OVERLAP_BOOT` | 各 Client 從合併訓練集**有放回**抽 n/3 列 | 模擬教授擔心的情況；不是合法的聯邦資料 |

外層先切 80/20 再分 Client，與教授「先切三份再各自 80/20」在 E1 下的抽樣分布相同（只差整除）。為了讓各分割方法共用測試集，本研究採前者；教授版流程另外用回歸測試逐一核對。

## 5. NoRule 歸因

對每一筆 NoRule 測試列依序判定，取第一個成立者為互斥原因，所有旗標都保留：

1. `SCHEMA_MISMATCH`：訓練與測試的欄位編碼不一致。
2. `AGGREGATION_LOSS`：有 Local rule 命中，合併後卻不命中。
3. `PRUNING_LOSS`：LEM2 刪除冗餘 complex 之前有規則命中。
4. `SELECTION_LOSS`：某個 Client 的資料足以支持一條命中此列的確定規則，但 LEM2 的 local covering 沒有產生它。
5. `CERTAINTY_LIMIT`：任何 Client 都不存在能命中此列的確定規則。

第 4、5 項的區分是**精確**的：命中 \(x\) 且由訓練列 \(u\) 支持的確定規則存在，當且僅當「\(x\) 與 \(u\) 相同的全部屬性」所成的條件本身就是確定規則。因此只需檢查所有一致樣式（agreement pattern），不必枚舉規則；測試以暴力枚舉核對。

兩個可證明的性質，程式以斷言檢查：
- **T1** UNION 的命中集合等於各 Client 命中集合的聯集，所以合併本身不可能造成 NoRule。
- **T2** 合併資料上的確定規則，在持有其支持列的 Client 上仍是確定規則。所以切割資料不會減少「可能的」確定規則覆蓋。前提是每一列都有 Client 持有。

「原因」指的是在此判定順序與反事實下的歸因。要主張介入效果，另看第 6 節與消融實驗。

## 6. 策略臂

| 臂 | 規則 | 性質 |
|---|---|---|
| A | canonical LEM2 + UNION | 基準 |
| B1 | 不刪冗餘 complex | 放寬 |
| B2 | Relaxed LEM2：complex 純度達 τ 即停止，τ ∈ {0.9, 0.8, 0.7, 0.6} | **新變體**；τ = 1 時逐條等於 canonical |
| C1 | k-cover：從 Client 內 10 次 bootstrap 規則池補規則，使每筆訓練列盡量被 k 條規則覆蓋，k ∈ {2, 3} | 覆蓋導向 |
| C2 | LERS partial matching：只在沒有完整命中時啟用，門檻 θ ∈ {0.5, 0.01} | 既有方法（Grzymala-Busse） |
| D | 刪除全域 confidence < c 的規則，c ∈ {0.5, 0.7, 0.9} | 衝突導向 |
| E1 | 上述組合共 96 種，取驗證答對率最高者 | 多目標 |
| E2 | 驗證答對率距最高者 1 pp 內，取 Conflict 最低者 | 多目標 |

既有基準**沒有**任何 support、confidence、長度或規則數門檻，所以「放寬門檻」只能放寬冗餘刪除（B1）與確定性要求（B2）。

**設定選擇**：每個 Client 把自己的訓練列再切 80/20，只用這 20% 選設定，再以全部訓練列重建規則，測試集只評分一次。所有 96 種設定的測試結果會存檔供 Pareto 圖使用，僅供描述，不用於選擇。

## 7. 假說與判準（執行前寫定）

統計單位是**資料集**（n = 14）：先在資料集內平均 42 seeds，再做配對 Wilcoxon、Holm 校正、資料集 bootstrap 95% CI。同一資料集的不同 seeds 共用資料，不是獨立樣本；單一資料集的區間使用 Nadeau–Bengio 校正。

| 編號 | 假說 | 支持的判準 |
|---|---|---|
| H1a | E1 與 E2 的 NoRule 等效 | 平均差的 90% CI 落在 ±2 pp 內 |
| H1b | E1 與 `OVERLAP_BOOT` 的 NoRule 等效 | 同上 |
| H1c | Label-skew（α = 0.1）改變 NoRule 與 Conflict | Holm p < 0.05 |
| H2 | E1 的 NoRule 以 `CERTAINTY_LIMIT` 為主，`AGGREGATION_LOSS` 為 0 | 占全部 NoRule 列過半，且各資料集分別列出 |
| H3 | 策略臂提高答對率且不提高 Conflict | 答對率差 > 0 且 Holm p < 0.05；Conflict 差的 95% CI 上界 ≤ 2 pp |
| H4a | Federated 的答對率高於 Local-only 平均 | Holm p < 0.05 |
| H4b | Federated 的 NoRule 低於 Centralized，但 Conflict 較高 | 兩者 Holm p < 0.05 |

不符合判準就寫「不支持」。H1a、H1b 若 CI 超出邊界，寫「無法宣稱等效」，不寫成「有差異」。

## 8. 執行前已知的資訊（揭露）

- 12/21 的 nursery 42-seed 結果已知（NoRule 0.35%、Conflict 18.98%）。
- Pilot 使用 seeds 1001–1003 與相同的 14 個資料集，用於除錯與估時。假說 H1–H4 在看過 pilot 之後才寫定，因此本研究是「同資料集、不同切分」的確認，**不是**在全新資料上的獨立驗證。
- 特徵數、bins、reduct、訓練量的消融沒有事前假說，屬探索性。

## 9. 執行後修訂

| 時間 | 修訂 | 理由 | 影響 |
|---|---|---|---|
| 2026-12-23，第一次執行約 100/1260 cells 時 | T2 斷言只在「每一列都有 Client 持有」時檢查 | yeast seed 2 觸發斷言。逐列檢查：5 種合法分割 0 違反；只有 `OVERLAP_BOOT` 有 3 列，而且這 3 列的支持列都沒有被任何 Client 抽中 | 不改任何計分、假說或判準。中止第一次執行並**從頭重跑**，兩次的 checkpoint 不混用；中止前沒有看過任何正式 seeds 的結果 |
| 2026-12-23，正式執行中 | 主機記憶體不足，第一段（14 workers）在 200 cells 時被系統停止；其餘 1,060 cells 以 7 workers 從 checkpoint 接續 | 主機資源 | 同一份程式碼（code hash 相同），每個 cell 都是決定性的；審查者重跑 2 個 cell 得到相同結果 |
| 看過結果之後 | 新增事後分析 T30（逐一剔除資料集）、T31（成因占比的敏感度）、T32（錯誤來源）；T17 增列「NoRule 改猜多數類別」的分數 | 合計占比受單一資料集影響；需要「只是少拒答」的對照 | 屬事後分析，不改變第 7 節的判定 |
| 獨立程式碼審查之後 | 新增 T33、T34：把 partial matching 內部的類別分歧計入 Conflict，並加上「A + 多數類別」對照 | 審查指出 C2 的「Conflict 不變」是定義造成的 | H3 的原判定照列，另列事後判定；結論以事後判定為準 |
| 獨立程式碼審查之後 | 揭露：`UNEQUAL` 與 `RANDOM_PERM` 使用同一個排列；各 Client 內的 bootstrap 使用同一個 seed；T24 的 Shapley 平均必然等於總值的 1/3 | 審查發現 | 前兩項使比較相關但不造成偏差，未重跑；T24 只解讀 leave-one-out |
