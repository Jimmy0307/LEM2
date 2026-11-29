# Adding an algorithm backend

[繁體中文](algorithms.zh-TW.md) · [README](../README.md)

`federated_prism/algorithms/base.py` defines `AlgorithmBackend` and `RuleExport`.
`custom.py` is the working example. Each backend owns its local learning, prediction policy,
raw export and metadata; the experiment layer owns dataset/split/preprocessing orchestration.

The following is a **type-level interface**, not a fake implementation:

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

1. Add an adapter under `algorithms/`, leaving the algorithm's candidate selection, stopping,
   native order and prediction policy intact. Pin upstream URL, revision, file hashes, license
   and dependencies before adding third-party code. Preserve its license and notices.
2. `fit_local` receives only one client's already-transformed training rows and a shared
   preprocessing metadata mapping. Do not learn transformations from the test set.
3. `predict` declares its return contract and fallback policy. The custom implementation returns
   `(predictions, explicit_match_mask, first_rule_ids)`. A different native prediction policy
   needs an experiment strategy that respects it; do not implicitly route it through FIRST_MATCH.
4. `export_rules` returns `RuleExport(common_rules, native, metadata)`. Native export must preserve
   original rule order/IDs and every upstream field. Metadata should include backend/version,
   active parameters, rule semantics and preprocessing fingerprint. `common_rules=None` and
   `supports_common_rules=False` are valid for algorithms with incompatible semantics.
5. The current Union experiment accepts only lossless equality conjunctions with one THEN label
   and `support`. For that capability, native export is a list aligned with common rule order;
   each common rule supports `.conditions`, `.label`, `.support`, `.matches(X)`. There is no
   automatic conversion of intervals, approximations, priorities or multi-conclusion rules.
6. Register the adapter in `algorithms.make_backend`, extend config validation explicitly,
   document parameters and add a small config. New backends require compatibility checks before
   enabling this Union/FIRST_MATCH experiment. Implement another aggregation/inference strategy
   when necessary; the protocol alone does not promise arbitrary-backend orchestration.
7. Capture a baseline from the original backend before refactoring. Compare exact local/global
   content, order, raw metadata, all source clients/local IDs/support, per-row native predictions,
   IF conflict groups, prediction disagreement and coverage numerators/denominators. Include
   preprocessing state in keys; do not round values or merge rules with different boundaries.

Global Union IDs/order are assigned in client/local arrival order. Duplicates retain all source
records; global support is the first source's support, while each source keeps its own support.

The original adapter is now archived in `sources/original/project`. The GitHub slot remains
blocked until its pinned upstream runtime is available and parity is verified. Preserve its
native exports, single-class behavior and numeric-bin mapping when bridging the framework. No LEM2, Decision Tree
or DRSA implementation has been added.



2026-11-29: original adapter and GUI recovered in `sources/original`; upstream runtime still omitted. See [source recovery](source-recovery.md) / [來源整合](source-recovery.zh-TW.md). The framework GitHub slot remains disabled.
