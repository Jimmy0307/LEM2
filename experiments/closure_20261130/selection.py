"""Validation policy-selection contract (2026-11-30 closure; analysis layer only).

Never overwrites historical selection results. Input is the six policies' VALIDATION scores of one model;
test scores are never an input. Three tie-break orders already exist in the codebase; all are kept and
named, none is declared final (professor decision pending).

  metric          : "accuracy_pct" (primary candidate) or "balanced_accuracy_pct" (sensitivity)
  tie definition  : policy p is co-best iff  max_score - score_p <= tie_tolerance
  tie_tolerance   : 1e-9 (scores are 100*k/n; distinct counts differ by >= 100/n, so this is exact equality)
  tie-break order : first co-best policy in the configured order
  outputs         : selected policy, co-best set, unique winner?, all six tied?
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import pandas as pd

POLICIES = ("FIRST_MATCH", "SIMPLE_VOTING", "STANDARD_VOTING", "GLOBAL_STRENGTH",
            "POPULATION_STANDARD", "POPULATION_GLOBAL")
# Existing orders, copied verbatim from the code that uses them (asserted in tests where importable).
TIE_ORDERS = {
    # fedrs/experiment.py:25 POLICY_ORDER, used by tools/report_data.py and the G4 VALIDATION_BEST
    "PROJECT_POLICY_ORDER": ("SIMPLE_VOTING", "GLOBAL_STRENGTH", "STANDARD_VOTING", "FIRST_MATCH",
                             "POPULATION_STANDARD", "POPULATION_GLOBAL"),
    # research/validation-first-20261123 experiments/validation_first_20261123/protocol.py POLICY_TIE_ORDER
    "VALIDATION_FIRST_STV_FIRST": ("STANDARD_VOTING", "SIMPLE_VOTING", "GLOBAL_STRENGTH",
                                   "POPULATION_STANDARD", "POPULATION_GLOBAL", "FIRST_MATCH"),
    # fedrs/predict.py POLICIES declaration order (no code selects with it; included as a neutral reference)
    "PREDICT_DECLARATION_ORDER": POLICIES,
}
METRICS = ("accuracy_pct", "balanced_accuracy_pct")
STATUS = "PROVISIONAL: metric and tie-break order await professor confirmation"


@dataclass(frozen=True)
class SelectionContract:
    metric: str = "accuracy_pct"
    tie_order: str = "PROJECT_POLICY_ORDER"
    tie_tolerance: float = 1e-9

    def __post_init__(self):
        if self.metric not in METRICS:
            raise ValueError(f"metric must be one of {METRICS}")
        if self.tie_order not in TIE_ORDERS:
            raise ValueError(f"tie_order must be one of {tuple(TIE_ORDERS)}")
        if not (0 <= self.tie_tolerance < 1e-3):
            raise ValueError("tie_tolerance must be small and non-negative")

    @property
    def order(self) -> Sequence[str]:
        return TIE_ORDERS[self.tie_order]


@dataclass(frozen=True)
class SelectionResult:
    selected: str
    co_best: tuple
    best_score: float

    @property
    def unique_winner(self) -> bool:
        return len(self.co_best) == 1

    @property
    def all_six_tied(self) -> bool:
        return len(self.co_best) == len(POLICIES)


def select(validation_scores: Mapping[str, float], contract: SelectionContract) -> SelectionResult:
    """Select one policy from validation scores only."""
    if set(validation_scores) != set(POLICIES):
        raise ValueError("validation scores for exactly the six policies are required")
    vals = {p: float(v) for p, v in validation_scores.items()}
    if any(v != v for v in vals.values()):
        raise ValueError("NaN validation score")
    best = max(vals.values())
    co = tuple(p for p in contract.order if best - vals[p] <= contract.tie_tolerance)
    return SelectionResult(selected=co[0], co_best=co, best_score=best)


def select_frame(val: pd.DataFrame, contract: SelectionContract, keys: Sequence[str]) -> pd.DataFrame:
    """Vectorised select() over validation rows (one row per model x policy). Test rows must not be passed."""
    if "split" in val and set(val["split"].unique()) - {"val"}:
        raise ValueError("select_frame accepts validation rows only")
    keys = list(keys)
    wide = val.pivot_table(index=keys, columns="selection_policy", values=contract.metric, aggfunc="first")
    missing = set(POLICIES) - set(wide.columns)
    if missing or wide[list(POLICIES)].isna().any().any():
        raise ValueError(f"incomplete validation scores (missing {sorted(missing)})")
    wide = wide[list(contract.order)]
    best = wide.max(axis=1)
    cob = wide.ge(best.to_numpy()[:, None] - contract.tie_tolerance)
    out = pd.DataFrame(index=wide.index)
    out["selected"] = cob.idxmax(axis=1)                   # first True in tie order
    out["co_best"] = cob.apply(lambda r: "|".join(p for p in contract.order if r[p]), axis=1)
    out["n_co_best"] = cob.sum(axis=1).astype(int)
    out["best_val_score"] = best
    out["metric"] = contract.metric
    out["tie_order"] = contract.tie_order
    return out.reset_index()
