"""Compute test-set rule coverage from IF matches; no training or prediction changes.

if_matches[i,j] is True exactly when test row i satisfies every IF term of rule j.
rule_classes[j] is the THEN class. y_true contains actual test labels.
Only use explicit learned rules: do not include an unconditional default fallback.
"""
from __future__ import annotations
import numpy as np

def compute_test_coverage(if_matches,rule_classes,y_true,classes=None):
    matches=np.asarray(if_matches)
    labels=np.asarray(y_true)
    conclusions=np.asarray(rule_classes)
    if labels.ndim!=1 or conclusions.ndim!=1:
        raise ValueError('y_true 與 rule_classes 必須是一維陣列。')
    if matches.ndim!=2 or matches.shape!=(len(labels),len(conclusions)):
        raise ValueError('if_matches 必須是 測試筆數 × 規則數 的二維矩陣。')
    if matches.dtype!=bool:raise ValueError('if_matches 必須是布林矩陣，不能填預測類別或分數。')
    # Compare serialized labels consistently, matching CSV class identifiers.
    labels=labels.astype(str);conclusions=conclusions.astype(str)
    choices=sorted(set(labels)|set(conclusions)) if classes is None else [str(x) for x in classes]
    if len(set(choices))!=len(choices) or not set(labels).issubset(choices):
        raise ValueError('classes 必須無重複且包含所有真實測試類別。')
    total=len(labels);covered=int(matches.any(axis=1).sum())
    overall={'overall_test_covered_rows':covered,
             'overall_test_coverage':covered/total if total else None}
    per_class=[]
    for label in choices:
        target=labels==label
        hits=matches[:,conclusions==label].any(axis=1)
        denominator=int(target.sum());numerator=int((target & hits).sum())
        per_class.append({'target_class':label,'target_test_rows':denominator,
                          'target_test_covered_rows':numerator,
                          'target_test_coverage':numerator/denominator if denominator else None})
    return overall,per_class
