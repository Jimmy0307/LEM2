"""Classification and explicit-rule coverage on the shared held-out test set."""
import numpy as np
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix

def evaluate(X, truth, rules, predictions, labels):
    truth = np.asarray(truth, dtype=object)
    hits = [rule.matches(X) for rule in rules]
    covered = np.logical_or.reduce(hits) if hits else np.zeros(len(X), bool)
    target = []
    label_hits = []
    for label in labels:
        relevant = [h for h, r in zip(hits, rules) if r.label == label]
        matching = np.logical_or.reduce(relevant) if relevant else np.zeros(len(X), bool)
        label_hits.append(matching)
        mask = truth == label
        numerator, denominator = int((mask & matching).sum()), int(mask.sum())
        target.append({"target_class": label, "target_test_rows": denominator,
                       "target_test_covered_rows": numerator,
                       "target_test_coverage": numerator / denominator if denominator else None})
    disagree = np.sum(label_hits, axis=0) > 1 if label_hits else np.zeros(len(X), bool)
    n = len(truth)
    return {"accuracy": float(accuracy_score(truth, predictions)),
            "balanced_accuracy": float(balanced_accuracy_score(truth, predictions)),
            "labels": list(labels), "confusion_matrix": confusion_matrix(truth, predictions, labels=labels).tolist(),
            "overall_test_rows": n, "overall_test_covered_rows": int(covered.sum()),
            "overall_test_coverage": float(covered.mean()),
            "prediction_disagreement_rows": int(disagree.sum()),
            "prediction_disagreement_test_denominator": n,
            "prediction_disagreement_ratio": float(disagree.mean()),
            "evaluation_scope": "shared held-out test"}, target
