"""Balanced accuracy is mean recall over true test classes."""
import numpy as np
from sklearn.metrics import balanced_accuracy_score, confusion_matrix

def evaluate(y_true, y_pred, matched, labels):
    """Report test metrics; confusion rows are true, columns are predicted."""
    if len(y_true) == 0 or not (len(y_true) == len(y_pred) == len(matched)):
        raise ValueError("Metrics require nonempty aligned arrays")
    return {"balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
            "accuracy": float(np.mean(np.asarray(y_true) == np.asarray(y_pred))),
            "coverage": float(np.mean(matched)), "labels": list(labels),
            "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist()}
