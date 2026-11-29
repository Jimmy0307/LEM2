"""Explicitly noncanonical RIPPER prototype, adapted from the supplied student script.

Preserves equality antecedents, FOIL heuristic, prefix pruning, positive-only
covering, simplified log-error DL, one optimization pass, rare-first order.
This is NOT Cohen RIPPER/JRip. No default class is exported as a voting rule.
"""
import math
import numpy as np
from sklearn.model_selection import train_test_split


def fit_prototype(frame, attrs, target, seed):
    frame = frame.reset_index(drop=True)
    attrs = list(attrs)
    labels = frame[target].astype(str).to_numpy()
    counts = frame[target].astype(str).value_counts()
    order = counts.sort_values(kind="stable").index.tolist()
    if len(order) < 2:
        return [], {"native_default": order[0], "status": "SINGLE_CLASS_DEFAULT_ONLY"}
    if not attrs:
        return [], {"native_default": order[-1], "status": "EMPTY_FEATURE_SET_DEFAULT_ONLY"}
    # As supplied: 1/3 of local training for pruning. Seed is now external.
    # Tiny stratified clients fail explicitly, never quietly change sampling.
    grow_ids, prune_ids = train_test_split(np.arange(len(frame)), test_size=1/3,
                                           random_state=seed, stratify=labels)
    grow = np.zeros(len(frame), dtype=bool); grow[grow_ids] = True
    prune = np.zeros(len(frame), dtype=bool); prune[prune_ids] = True
    candidates = [(a, v) for a in attrs for v in frame[a].dropna().unique()]
    masks = {(a, v): frame[a].to_numpy() == v for a, v in candidates}
    universe = np.ones(len(frame), dtype=bool)
    def match(conditions):
        out = universe.copy()
        for c in conditions:
            out &= masks[c]
        return out
    def grow_rule(pos, neg, initial=()):
        terms = list(initial)
        covered = match(terms)
        while True:
            p0, n0 = int((covered & pos).sum()), int((covered & neg).sum())
            if not n0 or not p0:
                break
            best, best_gain = None, 0.0
            for c in candidates:
                if c in terms:
                    continue
                m = covered & masks[c]
                p1, n1 = int((m & pos).sum()), int((m & neg).sum())
                if not p1:
                    continue
                gain = p1 * (math.log2(p1/(p1+n1))-math.log2(p0/(p0+n0)))
                if gain > best_gain:
                    best, best_gain = c, gain
            if best is None:
                break
            terms.append(best)
            covered &= masks[best]
        return tuple(terms)
    def prune_rule(terms, pos, neg):
        best, best_score = terms, -math.inf
        for i in range(1, len(terms)+1):
            prefix = terms[:i]; m = match(prefix)
            p, n = int((m & pos).sum()), int((m & neg).sum())
            score = (p-n)/(p+n) if p+n else -math.inf
            if score > best_score:
                best, best_score = prefix, score
        return best
    def dl(rules, pos):
        theory, hit = 0.0, np.zeros(len(frame), dtype=bool)
        for terms in rules:
            k, total = len(terms), len(candidates)
            if k:
                q = k/total
                theory += .5*(-k*math.log2(q) - ((total-k)*math.log2(1-q) if q<1 else 0))
            hit |= match(terms)
        errors = int((hit & ~pos).sum() + (~hit & pos).sum())
        return theory + math.log2(errors+1)
    all_rules, diagnostics = [], []
    for target_class in order[:-1]:
        pos = labels == target_class
        gp, gn, pp, pn = grow & pos, grow & ~pos, prune & pos, prune & ~pos
        remaining, rules, min_dl = gp.copy(), [], math.inf
        while remaining.any():
            terms = prune_rule(grow_rule(remaining, gn), pp, pn)
            if not terms:
                break
            m = match(terms)
            covered = int(m.sum())
            error = int((m & ~pos).sum())/covered if covered else 1.0
            candidate_dl = dl(rules+[terms], pos)
            if error >= .5 or candidate_dl > min_dl+64:
                break
            rules.append(terms)
            min_dl = min(min_dl, candidate_dl)
            if not (remaining & m).any():
                break
            remaining &= ~m
        initial = list(rules)
        for i in range(len(rules)):
            original = rules[i]
            replacement = prune_rule(grow_rule(gp, gn), pp, pn) or original
            revision = prune_rule(grow_rule(gp, gn, original), pp, pn) or original
            choices = [original, replacement, revision]
            rules[i] = min(choices, key=lambda r: dl(rules[:i]+[r]+rules[i+1:], pos))
        diagnostics.append({"class": target_class, "initial_rule_count": len(initial),
                            "optimized_rule_count": len(rules)})
        all_rules.extend((terms, target_class) for terms in rules)
    return all_rules, {"native_default": order[-1], "class_order": order, "classes": diagnostics,
                       "grow_rows": len(grow_ids), "prune_rows": len(prune_ids),
                       "implementation": "STUDENT_RIPPER_PROTOTYPE_NONCANONICAL_MDL"}
