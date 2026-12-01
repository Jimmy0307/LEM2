"""Common experiment harness contracts (2026-11-30). Frozen fedrs/roughset modules are used, never modified.

Design rules
- Algorithms may keep their own rule representation and prediction semantics; the harness unifies inputs,
  data indexing, evaluation output and provenance, not the mathematics.
- Only adapters whose representation is EQUALITY_RULES can use the shared UNION + six-policy pipeline.
  Other representations (e.g. DRSA dominance rules) must provide their own matcher; the pipeline refuses them.
- Protocol names are explicit: "80_20", "64_16_20", "60_20_20". Results of one protocol are never relabelled.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Protocol, Sequence, Tuple

import pandas as pd

PROTOCOLS = ("80_20", "64_16_20", "60_20_20")
PROTOCOL_LABELS = {"80_20": "80/20 (80% train / 20% test)",
                   "64_16_20": "80(64/16)/20 (64% train / 16% validation / 20% test)",
                   "60_20_20": "80(60/20)/20 (60% train / 20% validation / 20% test)"}
SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")
REPRESENTATIONS = ("EQUALITY_RULES", "ORDERED_DECISION_LIST", "DOMINANCE_RULES")


@dataclass(frozen=True)
class DatasetHandle:
    dataset_id: str
    frame: pd.DataFrame
    features: Tuple[str, ...]
    target: str
    dynamic_types: bool
    continuous: Tuple[str, ...]
    categorical: Tuple[str, ...]
    missing_treatments: Mapping[str, str]
    prepared_sha256: str


@dataclass(frozen=True)
class SplitResult:
    protocol: str
    train: pd.DataFrame
    val: pd.DataFrame          # empty for 80_20
    test: pd.DataFrame
    row_order: str             # documented convention that affects client assignment


@dataclass
class LocalRules:
    """One client's induced model. `rules` uses the adapter's own representation."""
    client: str
    rules: Tuple[Any, ...]
    native: Dict[str, Any] = field(default_factory=dict)


class AlgorithmAdapter(Protocol):
    name: str
    representation: str          # one of REPRESENTATIONS
    semantics: str               # e.g. UNORDERED_RULE_SET, ORDERED_LIST_WITH_DEFAULT
    canonical: bool              # True only if the implementation is the standard algorithm
    label: str                   # how results must be named in reports

    def induce(self, clients: Mapping[str, pd.DataFrame], cond_cols: Sequence[str], target: str,
               seed: int) -> Dict[str, LocalRules]:
        ...


class MissingDataStrategy(Protocol):
    name: str
    stage: str                   # SOURCE_PREPARATION / PRE_INDUCTION / INDUCTION / MATCHING / PREDICTION

    def check(self, data: DatasetHandle) -> None:
        ...
