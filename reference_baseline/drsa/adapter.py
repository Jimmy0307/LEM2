"""DRSA / DOMLEM reference adapter (Phase 1 CPU baseline, 2026-12-02).

The mathematics is delegated UNCHANGED to `domlem_paper_baseline.py` (verbatim copy of the researcher's
ORIGINAL_VERIFIED_DOMLEM_DRSA_BASELINE_20260820.py, Greco, Matarazzo, Slowinski & Stefanowski 2001; provenance in
PROVENANCE.json). This module only adds:
  * an explicit, validated problem definition (`DrsaSpec`): every criterion needs a declared gain/cost direction and
    the decision classes need a declared order. Nothing is inferred. Without a spec the adapter refuses
    (DEFINITION_REQUIRED) - it is never applied automatically to the 186-dataset registry;
  * canonical, JSON-stable export of approximations and certain rules;
  * the native DRSA prediction semantics: intersection of the unions suggested by matching at-least / at-most rules
    (interval prediction). No point-mapping policy is applied; EXACT / INTERVAL / CONFLICT / NO_RULE are reported.

Rule representation is DOMINANCE_RULES. These rules must NOT be fed to the equality-rule six-policy pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Mapping, Sequence, Tuple

import pandas as pd

from . import domlem_paper_baseline as paper

REPRESENTATION = "DOMINANCE_RULES"
SEMANTICS = "CERTAIN_AT_LEAST_AT_MOST_RULES_INTERVAL_PREDICTION"
LABEL = "DRSA / DOMLEM (paper-faithful set-based reference, Greco et al. 2001; certain rules only; no VC-DRSA)"
ENCODED = "__drsa_class_rank__"


class DefinitionRequired(ValueError):
    """Criteria directions or class order are missing/invalid; DRSA cannot be applied."""


@dataclass(frozen=True)
class DrsaSpec:
    criteria: Tuple[Tuple[str, str], ...]   # ((column, "gain"|"cost"), ...) in the declared order
    decision: str
    class_order: Tuple[str, ...]           # worst ... best
    source: str                            # who/what defined the semantics (paper table, researcher decision, ...)

    def validate(self, frame: pd.DataFrame) -> None:
        if not self.criteria:
            raise DefinitionRequired("no criteria declared")
        if not self.source:
            raise DefinitionRequired("the source of the criteria/class-order definition must be recorded")
        for col, direction in self.criteria:
            if direction not in ("gain", "cost"):
                raise DefinitionRequired(f"{col}: direction must be 'gain' or 'cost', got {direction!r}")
            if col not in frame.columns:
                raise DefinitionRequired(f"criterion {col} not in data")
            if not pd.api.types.is_numeric_dtype(frame[col]):
                raise DefinitionRequired(f"criterion {col} is not numeric; nominal attributes cannot carry dominance")
            if frame[col].isna().any():
                raise DefinitionRequired(f"criterion {col} has missing values (no DRSA missing-data method is defined)")
        if len(set(self.class_order)) != len(self.class_order) or len(self.class_order) < 2:
            raise DefinitionRequired("class_order must list at least two distinct classes")
        unknown = set(frame[self.decision].astype(str)) - set(self.class_order)
        if unknown:
            raise DefinitionRequired(f"decision values without a declared rank: {sorted(unknown)}")

    @property
    def names(self) -> List[str]:
        return [c for c, _ in self.criteria]

    @property
    def directions(self) -> Dict[str, str]:
        return dict(self.criteria)

    def rank(self, labels: pd.Series) -> pd.Series:
        r = {c: i + 1 for i, c in enumerate(self.class_order)}       # 1 = worst, as in the paper's Cl1 < Cl2 < ...
        return labels.astype(str).map(r).astype(int)


def encode(frame: pd.DataFrame, spec: DrsaSpec) -> pd.DataFrame:
    spec.validate(frame)
    out = frame[spec.names].astype(float).copy()
    out[ENCODED] = spec.rank(frame[spec.decision])
    return out


def approximations(frame: pd.DataFrame, spec: DrsaSpec) -> Dict[str, Dict[str, List]]:
    """All upward (t = 2..n) and downward (t = 1..n-1) unions with lower / upper / boundary (paper functions)."""
    df = encode(frame, spec)
    n = len(spec.class_order)
    out = {}
    for t in range(2, n + 1):
        u, lo, up, bd = paper.upward_approximations(df, spec.names, spec.directions, ENCODED, t)
        out[f"upward>={t}"] = {"union": sorted(u), "lower": sorted(lo), "upper": sorted(up), "boundary": sorted(bd)}
    for t in range(1, n):
        u, lo, up, bd = paper.downward_approximations(df, spec.names, spec.directions, ENCODED, t)
        out[f"downward<={t}"] = {"union": sorted(u), "lower": sorted(lo), "upper": sorted(up), "boundary": sorted(bd)}
    return out


def induce(frame: pd.DataFrame, spec: DrsaSpec) -> List[paper.Rule]:
    """Certain DOMLEM rules, paper order (upward strongest first, then downward strongest first)."""
    return paper.induce_certain_rules(encode(frame, spec), spec.names, spec.directions, ENCODED)


def canonical_rules(rules: Sequence[paper.Rule]) -> List[dict]:
    """Induction order is preserved (it is part of the reference output); conditions keep the found order."""
    return [{"sense": r.sense, "class_threshold": int(r.decision_threshold),
             "conditions": [[c.criterion, c.operator, float(c.threshold)] for c in r.conditions],
             "train_cover": sorted(r.cover)} for r in rules]


def _matches(frame: pd.DataFrame, rule: paper.Rule):
    hit = pd.Series(True, index=frame.index)
    for c in rule.conditions:
        hit &= frame[c.criterion] >= c.threshold if c.operator == ">=" else frame[c.criterion] <= c.threshold
    return hit


def predict_interval(frame: pd.DataFrame, rules: Sequence[paper.Rule], spec: DrsaSpec) -> pd.DataFrame:
    """Native DRSA classification: lower = max t over matching at-least rules (default 1), upper = min t over matching
    at-most rules (default n). EXACT if lower == upper, INTERVAL if lower < upper with >= 1 rule matched,
    NO_RULE if nothing matched, CONFLICT if lower > upper."""
    n = len(spec.class_order)
    X = frame[spec.names].astype(float)
    lower = pd.Series(1, index=frame.index)
    upper = pd.Series(n, index=frame.index)
    matched = pd.Series(False, index=frame.index)
    for r in rules:
        hit = _matches(X, r)
        matched |= hit
        if r.sense == "upward":
            lower = lower.where(~hit, lower.clip(lower=int(r.decision_threshold)))
        else:
            upper = upper.where(~hit, upper.clip(upper=int(r.decision_threshold)))
    status = pd.Series("INTERVAL", index=frame.index)
    status[lower == upper] = "EXACT"
    status[lower > upper] = "CONFLICT"
    status[~matched] = "NO_RULE"
    return pd.DataFrame({"lower": lower, "upper": upper, "status": status})


def interval_metrics(pred: pd.DataFrame, truth_rank: pd.Series) -> Dict[str, float]:
    n = len(pred)
    exact = pred.status == "EXACT"
    within = (pred.lower <= truth_rank) & (truth_rank <= pred.upper) & (pred.status != "CONFLICT")
    width = (pred.upper - pred.lower).where(pred.status.isin(["EXACT", "INTERVAL"]))
    return {"rows": n,
            "exact_rate_pct": 100.0 * exact.mean(),
            "exact_correct_pct_of_all": 100.0 * (exact & (pred.lower == truth_rank)).mean(),
            "interval_hit_rate_pct": 100.0 * within.mean(),
            "conflict_rate_pct": 100.0 * (pred.status == "CONFLICT").mean(),
            "no_rule_rate_pct": 100.0 * (pred.status == "NO_RULE").mean(),
            "mean_interval_width_classes": float(width.mean()) if width.notna().any() else float("nan"),
            "point_accuracy_policy": "NOT_APPLIED (no point mapping is part of the reference)"}


def greco_table_1_spec() -> Tuple[pd.DataFrame, DrsaSpec]:
    """Greco et al. (2001) Table 1: q1, q2, q3 gain criteria; Cl1 < Cl2 < Cl3 (paper definition)."""
    df = paper.paper_table_1()
    frame = df[["q1", "q2", "q3"]].copy()
    frame["decision"] = df["Class"].map({1: "Cl1", 2: "Cl2", 3: "Cl3"})
    spec = DrsaSpec((("q1", "gain"), ("q2", "gain"), ("q3", "gain")), "decision", ("Cl1", "Cl2", "Cl3"),
                    "Greco, Matarazzo, Slowinski & Stefanowski (2001), Table 1")
    return frame, spec


def dominance_inconsistent(frame: pd.DataFrame, spec: DrsaSpec) -> List:
    df = encode(frame, spec)
    return sorted(paper.dominance_violating_objects(df, spec.names, spec.directions, ENCODED))


def spec_to_json(spec: DrsaSpec) -> Mapping:
    return {"criteria": [list(c) for c in spec.criteria], "decision": spec.decision,
            "class_order": list(spec.class_order), "source": spec.source}
