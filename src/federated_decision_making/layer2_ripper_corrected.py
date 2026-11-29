"""Versioned RIPPER-style controlled learner for equality-discretized tables.

Not a byte-equivalent JRip implementation. Explicit enumerative MDL replaces
the student's log(error+1) surrogate; singleton-safe local grow/prune,
residual ordered covering and two replacement/revision passes are deliberate
method changes. Defaults never enter the shared rule union.
"""
from __future__ import annotations
import math
import numpy as np

VERSION = "RIPPER_CONTROLLED_V2_ENUMERATIVE_MDL"


def local_split(labels, rng):
    """Disjoint exhaustive split; every observed class retains a grow row.

    Singletons remain in grow; classes with >=2 rows reserve about 1/3 for
    pruning. If no prune rows exist, pruning is explicitly unavailable.
    This is a local method policy, never a client reallocation.
    """
    labels = np.asarray(labels)
    grow, prune = [], []
    for label in sorted(set(labels.tolist())):
        ids = rng.permutation(np.flatnonzero(labels == label))
        n = len(ids)
        k = min(n-1, max(1, int(round(n/3)))) if n >= 2 else 0
        prune.extend(ids[:k].tolist())
        grow.extend(ids[k:].tolist())
    return np.asarray(sorted(grow), dtype=int), np.asarray(sorted(prune), dtype=int)


def _integer_bits(n):
    if n < 0:
        raise ValueError("negative integer code")
    return 2 * int(n+1).bit_length()-1


def _choose_bits(n, k):
    if not 0 <= k <= n:
        raise ValueError("invalid subset count")
    if k == 0 or k == n:
        return 0.0
    return max(0.0, (math.lgamma(n+1)-math.lgamma(k+1)-math.lgamma(n-k+1))/math.log(2))


def data_dl(covered, uncovered, fp, fn):
    """Encode error counts and positions within covered/uncovered groups.

    Group sizes are known from the rule antecedents and input table.
    Count code is fixed width; position code is enumerative ideal bits.
    This is a documented MDL variant, not Weka RuleStats.dataDL.
    """
    if not 0 <= fp <= covered or not 0 <= fn <= uncovered:
        raise ValueError("invalid classification counts")
    return (int(covered).bit_length() + int(uncovered).bit_length()
            + _choose_bits(covered, fp) + _choose_bits(uncovered, fn))


def theory_dl(rules, total_conditions):
    return _integer_bits(len(rules)) + sum(
        _integer_bits(len(terms)) + _choose_bits(total_conditions, len(terms))
        for terms in rules)


def fit_corrected(frame, attrs, target, seed, optimizations=2):
    frame = frame.reset_index(drop=True)
    attrs = list(attrs)
    if not len(frame) or frame[[*attrs,target]].isna().any().any():
        raise ValueError("nonempty complete local decision table required")
    if len(set(attrs)) != len(attrs) or target in attrs:
        raise ValueError("invalid attributes")
    labels = frame[target].astype(str).to_numpy()
    counts = frame[target].astype(str).value_counts().to_dict()
    order = sorted(counts, key=lambda c:(counts[c],c))
    default = order[-1]
    meta = {"implementation":VERSION,"native_default":default,"class_order":order,
            "class_counts":{str(k):int(v) for k,v in counts.items()},
            "classes":[],"split_events":[],"growth_events":[],"deletion_events":[],"optimizations":optimizations}
    if len(order)==1 or not attrs:
        meta["status"] = "SINGLE_CLASS_DEFAULT_ONLY" if len(order)==1 else "EMPTY_FEATURE_SET_DEFAULT_ONLY"
        meta["native_training_accuracy"] = float(np.mean(labels==default))
        return [],meta
    rng = np.random.default_rng(seed)
    candidates = [(a,str(v)) for a in attrs for v in sorted(frame[a].astype(str).unique())]
    masks = {(a,v):frame[a].astype(str).to_numpy()==v for a,v in candidates}
    N = len(frame)
    def match(terms):
        hit=np.ones(N,dtype=bool)
        for term in terms:
            hit &= masks[term]
        return hit
    def union(rules):
        hit=np.zeros(N,dtype=bool)
        for terms in rules:
            hit |= match(terms)
        return hit
    def split(active, stage):
        ids=np.flatnonzero(active)
        g,p=local_split(labels[ids],rng)
        grow=np.zeros(N,dtype=bool); grow[ids[g]]=True
        prune=np.zeros(N,dtype=bool); prune[ids[p]]=True
        assert not (grow&prune).any() and np.array_equal(grow|prune,active)
        meta["split_events"].append({"stage":stage,"active_rows":int(active.sum()),
            "grow_rows":int(grow.sum()),"prune_rows":int(prune.sum()),
            "singleton_classes":sorted(c for c in set(labels[active]) if int((active&(labels==c)).sum())==1),
            "pruning_available":bool(prune.any())})
        return grow,prune
    def grow_rule(active, pos, initial=()):
        terms=list(initial); hit=active&match(terms); used={a for a,_ in terms}
        while True:
            p0=int((hit&pos).sum()); n0=int((hit&~pos).sum())
            if not p0 or not n0: break
            best=None; best_gain=0.
            for term in candidates:
                if term[0] in used: continue
                h=hit&masks[term]; p=int((h&pos).sum()); n=int((h&~pos).sum())
                if not p: continue
                gain=p*(math.log2(p/(p+n))-math.log2(p0/(p0+n0)))
                if gain>best_gain+1e-12:
                    best,best_gain=term,gain
            if best is None: break
            terms.append(best); used.add(best[0]); hit &= masks[best]
        return tuple(terms)
    def prune_rule(terms, prune, pos):
        # A default/empty antecedent is not a learned explicit rule in this lane.
        if not terms or not prune.any(): return terms
        best=None; best_score=-math.inf
        for k in range(1,len(terms)+1):
            hit=prune&match(terms[:k]); p=int((hit&pos).sum()); n=int((hit&~pos).sum())
            if not p+n: continue
            score=(p+1)/(p+n+2)
            if score>best_score+1e-12:
                best,best_score=terms[:k],score
        return terms if best is None else best
    def length(rules, active, pos):
        hit=active&union(rules); miss=active&~hit
        return theory_dl(rules,len(candidates))+data_dl(int(hit.sum()),int(miss.sum()),
            int((hit&~pos).sum()),int((miss&pos).sum()))
    def acceptable(terms, active, pos):
        if not terms: return False
        h=active&match(terms); p=int((h&pos).sum()); n=int((h&~pos).sum())
        return p>0 and p>n
    def extend(rules, active, pos, stage):
        remaining=active&~union(rules)
        best_dl=length(rules,active,pos)
        while (remaining&pos).any():
            g,p=split(remaining,stage)
            grown=grow_rule(g,pos)
            terms=prune_rule(grown,p,pos)
            h=remaining&match(terms)
            event={"stage":stage,"remaining_positive":int((remaining&pos).sum()),
                   "remaining_negative":int((remaining&~pos).sum()),
                   "grown_terms":len(grown),"pruned_terms":len(terms),
                   "matched_positive":int((h&pos).sum()),"matched_negative":int((h&~pos).sum())}
            if not acceptable(terms,remaining,pos):
                event["reason"]="NO_GROWN_CONDITIONS" if not terms else "ERROR_GE_HALF_OR_NO_POSITIVE"
                meta["growth_events"].append(event)
                break
            trial=rules+[terms]; dl=length(trial,active,pos)
            event.update(candidate_dl=dl,best_dl=best_dl)
            if dl>best_dl+64:
                event["reason"]="DL_SURPLUS"
                meta["growth_events"].append(event)
                break
            event["reason"]="ACCEPTED"
            meta["growth_events"].append(event)
            best_dl=min(best_dl,dl)
            rules=trial
            new_remaining=remaining&~match(terms)
            assert int(new_remaining.sum())<int(remaining.sum())
            remaining=new_remaining
        return rules
    def reduce_dl(rules, active, pos):
        # Remove redundant rules or rules whose deletion improves the total DL.
        for i in range(len(rules)-1,-1,-1):
            without=rules[:i]+rules[i+1:]
            before,after=length(rules,active,pos),length(without,active,pos)
            if after<=before+1e-10:
                meta["deletion_events"].append({"terms":len(rules[i]),"before_dl":before,"after_dl":after,
                    "class":str(labels[np.flatnonzero(pos)[0]])})
                rules=without
        return rules
    remaining=np.ones(N,dtype=bool); all_rules=[]
    for cls in order[:-1]:
        pos=labels==cls
        active=remaining.copy()
        if not (active&pos).any(): continue
        rules=extend([],active,pos,cls+":build")
        initial=len(rules); initial_dl=length(rules,active,pos)
        for iteration in range(optimizations):
            for i in range(len(rules)):
                # Evaluate variants on data reaching this position, not full data.
                residual=active&~union(rules[:i])
                if not residual.any(): continue
                g,p=split(residual,cls+":opt"+str(iteration))
                original=rules[i]
                replacement=prune_rule(grow_rule(g,pos),p,pos)
                revision=prune_rule(grow_rule(g,pos,original),p,pos)
                options=[original]+[r for r in (replacement,revision) if acceptable(r,residual,pos)]
                rules[i]=min(options,key=lambda r:length(rules[:i]+[r]+rules[i+1:],active,pos))
            rules=extend(rules,active,pos,cls+":residual")
            rules=reduce_dl(rules,active,pos)
        rules=reduce_dl(rules,active,pos)
        # Ordered decisions: every covered row, including FP, leaves residual.
        hit=active&union(rules)
        meta["classes"].append({"class":cls,"active_rows":int(active.sum()),
            "initial_rules":initial,"final_rules":len(rules),"initial_dl":initial_dl,
            "final_dl":length(rules,active,pos),"covered_rows":int(hit.sum()),
            "covered_positive":int((hit&pos).sum()),"covered_negative":int((hit&~pos).sum()),
            "remaining_rows":int((active&~hit).sum())})
        all_rules.extend((terms,cls) for terms in rules)
        remaining &= ~hit
    prediction=np.full(N,default,dtype=object)
    undecided=np.ones(N,dtype=bool)
    for terms,cls in all_rules:
        hit=undecided&match(terms); prediction[hit]=cls; undecided &= ~hit
    meta["native_training_accuracy"]=float(np.mean(prediction==labels))
    meta["native_default_rows"]=int(undecided.sum())
    meta["status"]="EXPLICIT_RULES" if all_rules else "MDL_DEFAULT_ONLY"
    return all_rules,meta
