"""Backend contract; exporting common rules is an explicit capability."""
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

@dataclass(frozen=True)
class RuleExport:
    # A backend that cannot preserve its semantics in equality conjunctions
    # returns common_rules=None and retains its own native export.
    common_rules: tuple | None
    native: Any
    metadata: Mapping[str, Any]

class AlgorithmBackend(Protocol):
    name: str
    supports_common_rules: bool

    def fit_local(self, X, y, *, preprocessing: Mapping[str, Any]) -> "AlgorithmBackend": ...
    def predict(self, X, *, fallback: str) -> Any: ...
    def export_rules(self) -> RuleExport: ...
