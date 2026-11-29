# 新增演算法 backend

[English](algorithms.md) · [README](../README.zh-TW.md)

`federated_prism/algorithms/base.py` 定義 `AlgorithmBackend` 與 `RuleExport`，
`custom.py` 是可執行的範例。各 backend 負責本地訓練、預測策略、原始匯出及 metadata；
共用實驗層負責資料、切分與前處理調度。

以下只有**型別介面**，不是假演算法實作：

```python
from typing import Protocol, Mapping, Any
from federated_prism.algorithms.base import RuleExport

class BackendInterface(Protocol):
    name: str
    supports_common_rules: bool

    def fit_local(self, X, y, *, preprocessing: Mapping[str, Any]) -> "BackendInterface": ...
    def predict(self, X, *, fallback: str) -> Any: ...
    def export_rules(self) -> RuleExport: ...
```

1. 在 `algorithms/` 加入 adapter，維持演算法條件選擇、停止條件、原始規則順序及預測策略。
   第三方來源須先固定 URL、revision、檔案指紋、授權與依賴，保留原授權及聲明。
2. `fit_local` 只接收單一 client 已轉換的訓練資料及 shared preprocessing metadata，
   不可用測試集學習轉換。
3. `predict` 須說明回傳值與備援策略。custom 回傳 `(predictions, explicit_match_mask, first_rule_ids)`。
   不同 native 預測方式應搭配尊重其語意的實驗策略，不可自動套成 FIRST_MATCH。
4. `export_rules` 回傳 `RuleExport(common_rules, native, metadata)`；native 必須保留原始順序／ID
   及所有來源欄位。metadata 應含 backend／版本、有效參數、規則語意及前處理指紋。
   不相容者可以 `common_rules=None`、`supports_common_rules=False` 明確拒絕共用格式。
5. 目前 Union 僅接受可無損表達的 equality conjunction、單一 THEN 與 `support`。
   宣告此能力時，native 為與共用規則順序一致的 list，每個共用規則需有 `.conditions`、`.label`、
   `.support`、`.matches(X)`。不自動轉換 interval、近似、優先序或多結論規則。
6. 在 `algorithms.make_backend` 註冊，明確擴充設定驗證、記錄參數並提供小型設定。
   啟用既有 Union／FIRST_MATCH 前先檢查相容性；必要時實作不同聚合／推論策略。
   protocol 不代表目前 runner 已能調度任意演算法。
7. 重構前先以原 backend 產生 baseline，比較精確本地／global 規則、順序、原始 metadata、
   所有來源 client／local ID／support、逐筆 native 預測、IF 衝突、預測歧異及 coverage 分子分母。
   規則 key 必須含前處理狀態，不可近似數值或合併不同分箱邊界。

global Union ID／順序依 client／local 到達順序指定；重複規則保留所有來源。global support 取首個
來源，個別來源各自保留原 support。

原 adapter 已保存在 `sources/original/project`。GitHub 保留位置仍等待固定版本的第三方本體
與等價驗證；接上框架時須保留 native export、單類別行為及 numeric-bin 映射。
本次未實作 LEM2、Decision Tree 或 DRSA。



2026-11-29: original adapter and GUI recovered in `sources/original`; upstream runtime still omitted. See [source recovery](source-recovery.md) / [來源整合](source-recovery.zh-TW.md). The framework GitHub slot remains disabled.
