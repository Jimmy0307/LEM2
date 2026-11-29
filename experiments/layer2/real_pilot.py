"""Small real-data acceptance; fixed seed and feature budgets, not a scientific benchmark."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.datasets import load_iris, load_wine, load_breast_cancer

from federated_decision_making.layer2 import (
    ALGORITHMS, FEATURE_MODES, SCENARIOS, VARIANTS, FULL19, run_batch,
    prepare, _settings, _partition,
)
from federated_decision_making.runner import Case, _split
from federated_decision_making.evaluation import scores
from fedrs.experiment import fit_model
from fedrs.predict import POLICIES, match_matrix, variant_matrix, resolve_scalable

SEED = 38
# Fixed before any run; 6-column budget for wine/cancer, not all original columns.
DATASETS = (("iris", load_iris, 4), ("wine_first6", load_wine, 6),
            ("breast_cancer_first6", load_breast_cancer, 6))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    source_dir = out/"datasets"
    source_dir.mkdir(exist_ok=True)
    jobs, data_info = [], {}
    for name, loader, budget in DATASETS:
        bundle = loader()
        features = [f"f{i+1}" for i in range(budget)]
        df = pd.DataFrame(bundle.data[:, :budget], columns=features)
        df["target"] = [str(bundle.target_names[i]) for i in bundle.target]
        path = source_dir/(name+".csv")
        df.to_csv(path,index=False)
        data_info[name] = {"rows":len(df),"original_features":len(bundle.feature_names),
                           "selected_features":list(bundle.feature_names[:budget]),
                           "classes":int(df.target.nunique())}
        for algorithm in ALGORITHMS:
            for mode in FEATURE_MODES:
                for scenario in SCENARIOS:
                    jobs.append(dict(dataset_id=name,csv=str(path),target="target",
                                     features=features,algorithm=algorithm,scenario=scenario,
                                     seed=SEED,split="64_16_20",
                                     options={"feature_mode":mode,"bins":3,"continuous":features}))
    manifest = out/"manifest.json"
    manifest.write_text(json.dumps({"api_version":"1.0","jobs":jobs},indent=2))
    batch = run_batch(manifest,out/"results",timeout=60)
    # Compare the successful records from this manifest only.
    export = Path(batch["exports"])
    index = json.loads((export/"RUN_INDEX.json").read_text())
    records = [json.loads((out/"results"/(r["run_id"]+".json")).read_text()) for r in index]
    counts = Counter((r["case"]["dataset_id"],r["algorithm"]) for r in records)
    required = {(d,a,m,s) for d,_,_ in DATASETS for a in ALGORITHMS
                for m in FEATURE_MODES for s in ("CENTRALIZED","FED_IID")}
    actual = {(r["case"]["dataset_id"],r["algorithm"],r["feature_mode"],r["case"]["scenario"])
              for r in records}
    assert required <= actual, {"missing_central_or_iid":sorted(required-actual)}
    groups = {}
    parity = 0
    nonzero = Counter()
    summary = []
    for r in records:
        c = Case.from_dict(r["case"])
        groups.setdefault((c.dataset_id,c.scenario),set()).add(r["pair_sha256"])
        assert len(r["metrics"])==12
        assert {(x["rule_variant"],x["selection_policy"]) for x in r["metrics"]}=={
            (v,p) for v in VARIANTS for p in POLICIES}
        for row in r["metrics"]:
            assert set(row)==set(FULL19)|{"rule_variant"}
            assert row["covered_count"]+row["no_match_count"]==row["test_rows"]
            assert 0<=row["true_in_candidate_count"]<=row["covered_count"]
        diagnostics=r["model_diagnostics"]
        for split in ("train","validation","test"):
            for variant in VARIANTS:
                p=diagnostics["coverage"][split][variant]
                assert p["covered_count"]+p["no_match_count"]==p["rows"]
                assert p["true_in_candidate_count"]<=p["covered_count"]
        raw=pd.read_csv(c.csv)
        tables,clients,attrs,prep,*_=prepare(c,raw,_settings(c))
        # Independent global support re-count using explicit Boolean predicates.
        pooled=pd.concat(list(clients.values()),ignore_index=True)
        for rule in diagnostics["rules"]:
            mask=pooled[c.target].astype(str).to_numpy()==rule["decision"]
            for attribute,value in rule["conditions"]:
                mask &= pooled[attribute].astype(str).to_numpy()==str(value)
            assert int(mask.sum())==rule["global_support"]
        if diagnostics["rules"]:
            nonzero[(c.dataset_id,c.algorithm)]+=1
        # Independently reproduce the frozen LEM2 REDUCT lane for the same rows.
        if c.algorithm=="lem2" and r["feature_mode"]=="REDUCT":
            tr,va,te=_split(raw,c.target,c.seed,c.split)
            raw_clients,*_=_partition(tr,c)
            fm=fit_model(c.features,prep["continuous"],prep["categorical"],c.target,
                         raw_clients,tr,va,te,"EQUAL_WIDTH_3","CLASSICAL",1.0)
            assert [(tuple(tuple(t) for t in x["conditions"]),x["decision"]) for x in diagnostics["rules"]]==[
                (x.conditions,str(x.decision)) for x in fm.rules]
            M=match_matrix(fm.frames["test"],fm.rules)
            truth=fm.frames["test"][c.target].astype(str).to_numpy()
            for row in r["metrics"]:
                expected=scores(truth,resolve_scalable(variant_matrix(M,fm.ctx,row["rule_variant"]),
                                                       fm.ctx,row["selection_policy"]))
                assert np.isclose(row["accuracy_pct"],100*expected["accuracy"])
                assert np.isclose(row["balanced_accuracy_pct"],100*expected["ba"])
            parity+=1
        # One predetermined policy/variant for readable smoke reporting, no test winner selection.
        m=next(x for x in r["metrics"] if x["rule_variant"]=="B2_TRUE_AS_FALLBACK"
               and x["selection_policy"]=="STANDARD_VOTING")
        summary.append({"dataset":c.dataset_id,"algorithm":c.algorithm,
                        "mode":r["feature_mode"],"scenario":c.scenario,"rules":m["rule_count"],
                        "accuracy_pct":round(m["accuracy_pct"],3),
                        "balanced_accuracy_pct":round(m["balanced_accuracy_pct"],3),
                        "train_coverage_pct":round(diagnostics["coverage"]["train"]["B2_TRUE_AS_FALLBACK"]["covered_pct"],3),
                        "test_coverage_pct":round(m["test_coverage_pct"],3),
                        "conflict_pct":round(m["conflict_rate_pct"],3)})
    assert all(len(v)==1 for v in groups.values()),"Mismatched row/preprocessing fingerprints"
    assert all(nonzero[(d,a)]>0 for d,_,_ in DATASETS for a in ALGORITHMS),"Engine did not produce rules on any arm"
    assert parity==12,"Missing frozen LEM2 parity cases"
    # Tiny non-IID stratified grow/prune failures are known, explicit prototype limitations.
    # Anything else is an integration failure, not a pass.
    unexpected=[]
    for f in batch["failures"]:
        c=f["case"]
        message=f["message"]
        expected=(c["algorithm"]=="ripper_prototype" and c["scenario"] in ("FED_A05","FED_A01")
                  and f["error"]=="ValueError" and ("least populated class" in message
                  or "number of classes" in message or "train set will be empty" in message))
        if not expected:
            unexpected.append(f)
    pd.DataFrame(summary).to_csv(out/"PILOT_FIXED_POLICY.csv",index=False)
    full = pd.read_csv(export/"CONTROLLED_RESULTS.csv")
    paired = pd.read_csv(export/"PAIRED_EFFECTS.csv")
    coverage = pd.read_csv(export/"SPLIT_COVERAGE.csv")
    assert len(full)==12*len(records) and len(coverage)==6*len(records)
    assert not full.duplicated(["run_id","rule_variant","selection_policy"]).any()
    for f in export.glob("FULL19_*.csv"):
        assert tuple(pd.read_csv(f).columns)==FULL19
    report={"seed":SEED,"datasets":data_info,"expected_models":len(jobs),
            "success":len(records),"failed":batch["failed"],"failures":batch["failures"],
            "unexpected_failures":unexpected,"full19_rows":len(full),
            "coverage_rows":len(coverage),"paired_rows":len(paired),
            "row_hash_groups":len(groups),"lem2_legacy_parity_models":parity,
            "success_by_dataset_algorithm":[{"dataset":d,"algorithm":a,"success":counts[(d,a)],"expected":8}
                for d,_,_ in DATASETS for a in ALGORITHMS],
            "fixed_policy_summary":summary,"status":"PASS" if not unexpected and not batch["failed"] else
                ("PASS_WITH_EXPLICIT_PROTOTYPE_LIMITATIONS" if not unexpected else "FAIL")}
    (out/"PILOT_REPORT.json").write_text(json.dumps(report,indent=2))
    print("PILOT_REPORT_BEGIN")
    print(json.dumps(report,ensure_ascii=False))
    print("PILOT_REPORT_END")
    assert not unexpected,unexpected
    # Re-run to prove verified skip even when known prototype cases fail.
    resume=run_batch(manifest,out/"results",timeout=60)
    assert resume["skipped_verified"]==len(records) and resume["new_success"]==0
    assert resume["failed"]==batch["failed"]
    print("PILOT_RESUME",json.dumps({"skipped_verified":resume["skipped_verified"],"failed":resume["failed"]}))


if __name__=="__main__":
    main()
