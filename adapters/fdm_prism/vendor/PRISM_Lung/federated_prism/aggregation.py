"""Stable rule union with exact typed IF identity and complete source records."""
from collections import defaultdict
from dataclasses import asdict
from .io import encode

def antecedent(rule, preprocessing_fingerprint):
    return preprocessing_fingerprint, tuple(sorted(
        (str(attribute), "==", type(value).__name__, encode(value))
        for attribute, value in rule.conditions))

def aggregate(exports, preprocessing_fingerprint):
    rules, records, seen = [], [], {}
    for cid, export in enumerate(exports):
        if export.common_rules is None:
            raise ValueError("Union requires lossless common equality-conjunction rules")
        if export.metadata["preprocessing"]["fingerprint"] != preprocessing_fingerprint:
            raise ValueError("Cannot union rules across different preprocessing versions")
        for lid, rule in enumerate(export.common_rules):
            key = (antecedent(rule, preprocessing_fingerprint), type(rule.label).__name__, encode(rule.label))
            source = {"client_id": cid, "local_rule_id": lid, "support": rule.support,
                      "native_rule": export.native[lid]}
            if key in seen:
                records[seen[key]]["sources"].append(source)
            else:
                rid = len(rules)
                seen[key] = rid
                rules.append(rule)
                records.append({"rule_id": rid, "order": rid, **asdict(rule),
                                "preprocessing_fingerprint": preprocessing_fingerprint,
                                "sources": [source]})
    return rules, records

def conflict_metrics(rules, records, preprocessing_fingerprint):
    groups = defaultdict(list)
    for rid, rule in enumerate(rules):
        groups[antecedent(rule, preprocessing_fingerprint)].append(rid)
    shared, conflicts, evidence = 0, 0, []
    for ids in groups.values():
        shared += len({s["client_id"] for i in ids for s in records[i]["sources"]}) > 1
        if len({rules[i].label for i in ids}) > 1:
            conflicts += 1
            evidence.append({"global_rule_ids": ids})
    return {"full_IF_groups": len(groups), "shared_IF_groups": int(shared),
            "conflict_groups": conflicts,
            "conflict_ratio": conflicts / len(groups) if groups else None,
            "shared_IF_conflict_ratio": conflicts / shared if shared else None}, evidence
