# Correctness Test Report

## 執行結果

主要 sprint 命令：python -m pytest -q tests/test_tie_break_stability_sprint.py tests/test_research_sprint_correctness.py

相容性追加命令：python -m pytest -q tests/test_tie_break_stability_sprint.py tests/test_research_sprint_correctness.py tests/test_evaluation.py

結果：主要 sprint 命令 9 passed；追加命令 15 passed。另有 27 個 Pandas future warnings，皆來自既有 roughset/core.py 單欄 groupby(list(...))；本次沒有改該檔。測試在隔離分支執行，沒有寫入 frozen baseline 或既有 checkpoints。

| Test | 結果 | 驗證內容 |
|---|---|---|
| B01 Centralized vs Fed 1 client | PASS | 同 train rows 與順序、cuts、exact reduct、rule keys、六 policy predictions 一致。 |
| B02 IID → Recombine → Centralized | PASS | 三 client IDs 互斥且聯集完整；依 row ID 還原後同 centralized reduct/rule keys。 |
| B03 Discretization parity | PASS | 相同 training rows 的 Min/Max、等寬 cut points、轉換後 bins 相同。 |
| B04 Default tie | PASS after fix | row order、client order、client 內 row order 均不改新 default；未命中規則時 fallback prediction 也採該 default。Centralized 和 Fed IID 對 numeric labels 回傳相同原生型別。 |
| B05 Prediction parity | PASS | reference、vectorized、scalable predictors 逐筆比較六種 policy。 |
| B06 Client order | PASS | 三 client 六種排列；FIRST_MATCH 可隨 UNION 順序改變，其餘五 policy 不變。 |
| B07 Local vs Global POS | PASS | 固定相同單一條件 f；global POS object IDs 是 pooled local POS 聯集子集。測試列出 local-only positive、規則覆蓋、候選衝突與 NoRule。 |

## B04 歷史行為與修正界線

先建立 regression test，再執行測試時，兩項 tie-order 測試失敗：集中式 row 順序改變會把預設類從 beta 改為 alpha；federated client mapping 順序也會改變 default。修正 tie order 後，新增 numeric label type 測試也先失敗，因 federated aggregation 曾把標籤轉成字串。隔離分支新增 deterministic tie-break；對平手類別按穩定 type name 和 repr 排序，兩條路徑均保留原值型別。此修正不回寫既有結果，也不覆蓋舊 checkpoints。

## B07 合成資料的精確結果

固定 B={f}、共 10 個 train objects。兩個 local decision tables 都由 f 完全決定，pooled local POS = 10/10；global table 中 f=0 同時出現 A 與 C，只有 f=1 五筆屬於 global POS，因此 Global POS = 5/10。五個 global boundary objects 在 local table 中皆為 positive。對 probe {f=0, f=1, f=2}，local UNION coverage 66.67%、prediction conflict 33.33%、NoRule 33.33%；centralized coverage 33.33%、conflict 0%、NoRule 66.67%。這個例子固定條件屬性與離散化，證明 local coverage / conflict 可受 local positive regions 與 UNION 改變；它不是對真實資料集的估計。

## 限制

這是明確要求的低成本等價性/不變性測試，不是整個 repository 的完整測試套件。尚未重跑既有大型 real-data parity tests；不把 synthetic PASS 擴大解讀為 188-dataset 全量 validation。
