"""Ordered first-match prediction with a training-majority default."""
import numpy as np
#依序判斷 test
def predict(X, rules, majority_class):

    predictions = np.full(len(X), majority_class, dtype=object)
    matched = np.zeros(len(X), dtype=bool)
    rule_ids = np.full(len(X), -1, dtype=int)
    for i, rule in enumerate(rules):
        hits = ~matched & rule.matches(X)
        predictions[hits], matched[hits], rule_ids[hits] = rule.label, True, i
    return predictions, matched, rule_ids
