"""Standard class-by-class separate-and-conquer PRISM with strict purity."""
from dataclasses import dataclass
from fractions import Fraction
from numbers import Integral
import numpy as np

@dataclass(frozen=True)
class Rule:
    """An immutable conjunction and its predicted class."""
    conditions: tuple
    label: str
    support: int = 0

    def key(self):
        """Canonical identity ignores condition order and support."""
        return tuple(sorted(self.conditions)), self.label

    def matches(self, X):
        """Return a boolean mask for the complete conjunction."""
        mask = np.ones(len(X), dtype=bool)
        for feature, value in self.conditions:
            mask &= X[feature].to_numpy() == value
        return mask

    def text(self, numeric_features=()):
        """Format IF attribute_bin=value AND ... THEN class."""
        terms = [f"{f}{'_bin' if f in numeric_features else ''}={v}" for f, v in self.conditions]
        return f"IF {' AND '.join(terms) or 'TRUE'} THEN {self.label}"

class PRISM:
    """Maximize class probability, then positive support; deterministic ties."""
    def __init__(self, min_coverage=1):
        """Initialize learned rules and contradictory-example diagnostics."""
        if isinstance(min_coverage, bool) or not isinstance(min_coverage, Integral) or min_coverage < 1:
            raise ValueError("MIN_COVERAGE must be a positive integer")
        self.min_coverage = int(min_coverage)
        self.rules = []
        self.unresolved = {}
        self.stop_reasons = {}
        self.candidate_statistics = {}

    def fit(self, X, y):
        """Learn pure rules independently per class.

        Each class resets the working data. Only positives covered by a pure
        rule are removed; negatives remain. Features occur at most once per
        conjunction. If no pure rule is possible, discard the candidate and
        stop that class (never emit an impure rule or loop forever).
        A candidate must cover min_coverage target positives in the current
        remaining conjunction. This is not a post-training rule filter. Existing
        single-class TRUE rules evaluate no candidates and remain unchanged.
        """
        if len(X) == 0 or len(X) != len(y) or X.isna().any().any() or y.isna().any():
            raise ValueError("PRISM requires aligned, nonempty, complete data")
        labels = y.astype(str).to_numpy()
        self.rules, self.unresolved = [], {}
        self.stop_reasons, self.candidate_statistics = {}, {}
        for target in sorted(set(labels)):
            stats = self.candidate_statistics[target] = {
                "evaluated": 0, "zero_positive": 0,
                "rejected_below_min_coverage": 0, "eligible": 0}
            remaining = np.ones(len(X), dtype=bool)
            while np.any(remaining & (labels == target)):
                covered = remaining.copy()
                conditions = []
                unused = list(X.columns)
                stop_reason = None
                max_positive_support = None
                while np.any(covered & (labels != target)) and unused:
                    best = None
                    best_score = None
                    max_positive_support = 0
                    for feature in unused:
                        for value in sorted(set(X.loc[covered, feature]), key=lambda v: str(v)):
                            candidate = covered & (X[feature].to_numpy() == value)
                            total = int(candidate.sum())
                            positives = int((candidate & (labels == target)).sum())
                            stats["evaluated"] += 1
                            max_positive_support = max(max_positive_support, positives)
                            if positives == 0:
                                stats["zero_positive"] += 1
                                continue
                            if positives < self.min_coverage:
                                stats["rejected_below_min_coverage"] += 1
                                continue
                            stats["eligible"] += 1
                            score = (Fraction(positives, total), positives)
                            if best_score is None or score > best_score:
                                best_score = score
                                best = feature, value, candidate
                    if best is None:
                        stop_reason = ("insufficient_positive_support" if max_positive_support > 0
                                       else "cannot_form_pure_rule")
                        break
                    feature, value, covered = best
                    if isinstance(value, np.generic):
                        value = value.item()
                    conditions.append((feature, value))
                    unused.remove(feature)
                if covered.any() and np.all(labels[covered] == target):
                    self.rules.append(Rule(tuple(conditions), target, int(covered.sum())))
                    remaining[covered] = False
                else:
                    self.unresolved[target] = int((remaining & (labels == target)).sum())
                    self.stop_reasons[target] = {
                        "reason": stop_reason or "cannot_form_pure_rule",
                        "min_coverage": self.min_coverage,
                        "remaining_positive_count": self.unresolved[target],
                        "partial_conditions": list(conditions),
                        "covered_rows": int(covered.sum()),
                        "covered_positives": int((covered & (labels == target)).sum()),
                        "max_candidate_positive_support": max_positive_support,
                        "unused_features": list(unused)}
                    break
        return self
