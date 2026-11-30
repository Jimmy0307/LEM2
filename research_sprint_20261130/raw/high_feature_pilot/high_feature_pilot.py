"""Fixed feature ladder + train-only RIPPER failure trace, not a full benchmark."""
from __future__ import annotations
import argparse, json
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.datasets import load_wine, load_breast_cancer, load_iris
from federated_decision_making.layer2 import (ALGORITHMS, SCENARIOS, run_batch, prepare,
    _settings, induce_local, FULL19, engine_identity)
from federated_decision_making.runner import Case
from roughset.reduct import _positive_region_size, select_minimum_reduct
from roughset.reduct_fast import exact_cached
from fedrs.predict import POLICIES
from federated_decision_making.evaluation import scores

SEED=38
PLANS=(
    ("wine13",load_wine,13,("ALL_FEATURES","REDUCT")),
    ("cancer12",load_breast_cancer,12,("ALL_FEATURES","REDUCT")),
    ("cancer30",load_breast_cancer,30,("ALL_FEATURES","GREEDY_POS")),
)

def write_data(out,name,loader,n):
    bunch=loader()
    fields=["f"+str(i+1) for i in range(n)]
    frame=pd.DataFrame(bunch.data[:,:n],columns=fields)
    frame["target"]=[str(bunch.target_names[i]) for i in bunch.target]
    path=out/(name+".csv"); frame.to_csv(path,index=False)
    return path,fields,list(bunch.feature_names[:n])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=True)
    source=out/"datasets";source.mkdir(exist_ok=True)
    jobs=[]; schemas={}
    for name,loader,n,modes in PLANS:
        path,fields,original=write_data(source,name,loader,n)
        schemas[name]={"features":n,"original_columns":original,"modes":modes}
        for algo in ALGORITHMS:
            for mode in modes:
                for scenario in SCENARIOS:
                    opts={"feature_mode":mode,"bins":3,"continuous":fields}
                    if mode=="REDUCT": opts.update(reduct_engine="EXACT_CACHE",max_reduct_features=13)
                    jobs.append(dict(dataset_id=name,csv=str(path),target="target",features=fields,
                        algorithm=algo,scenario=scenario,seed=SEED,split="64_16_20",options=opts))
    manifest=out/"manifest.json";manifest.write_text(json.dumps({"api_version":"1.0","jobs":jobs},indent=2))
    batch=run_batch(manifest,out/"results",timeout=90)
    exp=Path(batch["exports"])
    index=json.loads((exp/"RUN_INDEX.json").read_text())
    records=[json.loads((out/"results"/(r["run_id"]+".json")).read_text()) for r in index]
    counts=Counter((r["case"]["dataset_id"],r["algorithm"]) for r in records)
    summary=[]; trace=[]; parity=0; pos_checks=0; pair={}
    for rec in records:
        c=Case.from_dict(rec["case"]);d=rec["model_diagnostics"]
        pair.setdefault((c.dataset_id,c.scenario),set()).add(rec["pair_sha256"])
        raw=pd.read_csv(c.csv)
        tables,clients,attrs,prep,*_=prepare(c,raw,_settings(c))
        for client,local in d["local"].items():
            f=clients[client]; red=local["reduct"]
            if red is not None:
                full=_positive_region_size(f,attrs,c.target)
                actual=_positive_region_size(f,local["features"],c.target)
                assert full==actual==red["full_positive_region"]==red["positive_region"]
                assert bool(red["is_minimum_cardinality"])==(rec["feature_mode"]=="REDUCT")
                pos_checks+=1
            if c.algorithm=="ripper_corrected":
                native=local["native"]
                trace.append(dict(dataset=c.dataset_id,scenario=c.scenario,mode=rec["feature_mode"],
                    client=client,class_counts=native["class_counts"],status=native["status"],
                    rules=local["rule_count"],default=native["native_default"],
                    growth_reasons=dict(Counter(e["reason"] for e in native.get("growth_events",[]))),
                    deletion_count=len(native.get("deletion_events",[])),
                    native_training_accuracy=native["native_training_accuracy"],classes=native["classes"]))
        if c.algorithm=="lem2" and rec["feature_mode"]=="REDUCT":
            # Exact cache is independently checked against canonical exhaustive
            # search on 6-column prefixes from the same client tables.
            for f in clients.values():
                small=attrs[:6]
                old=select_minimum_reduct(f,small,c.target)
                new=exact_cached(f,sorted(small),c.target)
                assert tuple(new.selected)==old.selected_reduct and new.candidate_count==old.candidate_count
                parity+=1
        for m in rec["metrics"]:
            assert set(m)==set(FULL19)|{"rule_variant"}
            assert m["covered_count"]+m["no_match_count"]==m["test_rows"]
            assert m["true_in_candidate_count"]<=m["covered_count"]
        assert len(rec["metrics"])==12
        m=next(m for m in rec["metrics"] if m["rule_variant"]=="B2_TRUE_AS_FALLBACK" and m["selection_policy"]=="STANDARD_VOTING")
        row=dict(dataset=c.dataset_id,algorithm=c.algorithm,mode=rec["feature_mode"],scenario=c.scenario,
                 rules=m["rule_count"],accuracy_pct=round(m["accuracy_pct"],3),
                 ba_pct=round(m["balanced_accuracy_pct"],3),
                 train_coverage_pct=round(d["coverage"]["train"]["B2_TRUE_AS_FALLBACK"]["covered_pct"],3),
                 test_coverage_pct=round(m["test_coverage_pct"],3),
                 selected_features=[len(l["features"]) for l in d["local"].values()],
                 reduct_seconds=round(sum(t["reduct_seconds"] for t in rec["timings"].values()),4),
                 induction_seconds=round(sum(t["induction_seconds"] for t in rec["timings"].values()),4))
        if c.algorithm=="ripper_corrected" and c.scenario=="CENTRALIZED":
            # Native ordered inference is separate from pooled unordered voting.
            local=d["local"]["central"]; native=local["native"]; rules,_=induce_local(
                c.algorithm,clients["central"],local["features"],c.target,"central",SEED)
            f=tables["test"]; pred=np.full(len(f),native["native_default"],dtype=object)
            unseen=np.ones(len(f),dtype=bool)
            for rule in rules:
                hit=unseen.copy()
                for a,v in rule.conditions: hit &= f[a].astype(str).to_numpy()==str(v)
                pred[hit]=str(rule.decision); unseen &= ~hit
            row["native_first_match_accuracy_pct"]=round(100*scores(f[c.target].astype(str),pred)["accuracy"],3)
        summary.append(row)
    assert all(len(v)==1 for v in pair.values())
    # Repeat the precise original 6-feature failure as train-only diagnostic.
    oldpath,oldfields,_=write_data(source,"cancer6_original",load_breast_cancer,6)
    oldtrace=[]
    for mode in ("ALL_FEATURES","REDUCT"):
        c=Case.from_dict(dict(dataset_id="cancer6_original",csv=str(oldpath),target="target",features=oldfields,
            algorithm="ripper_corrected",scenario="FED_A01",seed=SEED,split="64_16_20",
            options={"feature_mode":mode,"bins":3,"continuous":oldfields}))
        tables,clients,attrs,prep,*_=prepare(c,pd.read_csv(oldpath),_settings(c))
        for client,f in clients.items():
            selected=attrs if mode=="ALL_FEATURES" else list(select_minimum_reduct(f,attrs,c.target).selected_reduct)
            rules,meta=induce_local(c.algorithm,f,selected,c.target,client,SEED)
            oldtrace.append({"mode":mode,"client":client,"rows":len(f),"selected":len(selected),
                "rules":len(rules),**meta})
    pd.DataFrame(summary).to_csv(out/"HIGH_FEATURE_FIXED_POLICY.csv",index=False)
    (out/"RIPPER_CLIENT_TRACE.json").write_text(json.dumps({"original_cancer6":oldtrace,"high_feature":trace},indent=2))
    report={"seed":SEED,"schemas":schemas,"expected":len(jobs),"success":len(records),
            "failed":batch["failed"],"failures":batch["failures"],"pair_groups":len(pair),
            "positive_region_checks":pos_checks,"exact_cache_prefix_parity":parity,
            "full19_rows":len(records)*12,
            "success_counts":[{"dataset":d,"algorithm":a,"success":counts[(d,a)]} for d,_,_,_ in PLANS for a in ALGORITHMS],
            "zero_rule_cases":[x for x in summary if x["rules"]==0],
            "original_cancer6_trace":oldtrace,
            "summary":summary}
    (out/"HIGH_FEATURE_REPORT.json").write_text(json.dumps(report,indent=2))
    print("HIGH_FEATURE_REPORT_BEGIN")
    print(json.dumps(report))
    print("HIGH_FEATURE_REPORT_END")
    assert len(records)==len(jobs) and not batch["failed"],batch["failures"]
    resume=run_batch(manifest,out/"results",timeout=90)
    assert resume["skipped_verified"]==len(jobs) and resume["failed"]==0
    print("HIGH_FEATURE_RESUME",resume["skipped_verified"])

if __name__=="__main__": main()
