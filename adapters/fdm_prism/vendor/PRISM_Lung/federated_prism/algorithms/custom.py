"""Thin adapter around the byte-preserved workstation custom core."""
from dataclasses import asdict
from .base import RuleExport
from .custom_core import PRISM
from ..inference import predict

class CustomPRISM:
    name = "custom"
    supports_common_rules = True

    def __init__(self, min_coverage=1):
        self.model = PRISM(min_coverage=min_coverage)

    def fit_local(self, X, y, *, preprocessing):
        self.model.fit(X, y)
        self.preprocessing = dict(preprocessing)
        return self

    def predict(self, X, *, fallback):
        return predict(X, self.model.rules, fallback)

    def export_rules(self):
        return RuleExport(tuple(self.model.rules), [asdict(r) for r in self.model.rules], {
            "backend": self.name, "min_coverage": self.model.min_coverage,
            "preprocessing": self.preprocessing,
            "unresolved": self.model.unresolved, "stop_reasons": self.model.stop_reasons,
            "candidate_statistics": self.model.candidate_statistics,
            "support_scope": "target positives in remaining conjunction"})
