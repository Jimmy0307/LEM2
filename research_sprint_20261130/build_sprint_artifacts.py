"""Build additive sprint tables from prior checkpoints and B01-B07 fixtures.

No model training is performed here. Historical sources are copied under raw/.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fedrs.induce import beta_positive_mask, induce_federation, union_rules
from fedrs.predict import build_context, candidate_profile, match_matrix

OUT = ROOT / "research_sprint_20261130"
RAW = OUT / "raw"
COMMIT = subprocess.check_output(
    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
).strip()
LAYER2_COMMIT = "aa8be93eb3ec119c9aab343adef9c0f884b19c3d"
LEGACY_COMPARISON = RAW / "prior_replay" / "CENTRALIZED_FEDERATED_COMPARISON.csv"
REPLAY_DIAGNOSTICS = RAW / "prior_replay" / "CONFLICT_DIAGNOSTICS_PER_MODEL.csv.gz"
FEATURE_PILOT = RAW / "high_feature_pilot"
RIPPER_DEFAULT_PILOT = RAW / "ripper_default_pilot"


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False, quoting=csv.QUOTE_MINIMAL)


def iid_partition_audit() -> list[dict]:
    from fedrs.partition import original_partition

    counts = {"A": 8, "B": 4, "C": 2}
    frame = pd.DataFrame({"label": [label for label, n in counts.items() for _ in range(n)]})
    frame["__row_id__"] = np.arange(len(frame), dtype=int)
    clients = original_partition(frame, "label", 3, 17, "IID")
    id_sets = [set(client["__row_id__"].astype(int)) for client in clients.values()]
    disjoint = all(not (id_sets[i] & id_sets[j]) for i in range(3) for j in range(i + 1, 3))
    union_exact = set.union(*id_sets) == set(frame["__row_id__"].astype(int))
    rows = []
    for client_name, client in clients.items():
        client_index = int(client_name.rsplit("_", 1)[1])
        for label in counts:
            n_class = int((client["label"] == label).sum())
            rows.append({
                "Dataset": "SYNTHETIC_STRATIFIED_RR_FIXTURE", "Seed": 17,
                "Protocol": "SYNTHETIC_PARTITION_AUDIT", "Scenario": "FED_IID",
                "Algorithm": "LEM2", "Feature_Set": "NOT_APPLICABLE",
                "Reduct_Mode": "NOT_APPLICABLE", "Policy": "NOT_APPLICABLE",
                "Variant": "NOT_APPLICABLE", "Commit_SHA": COMMIT,
                "Allocation_Method": "STRATIFIED_ROUND_ROBIN_PER_CLASS",
                "Client": client_name, "Client_Rows": len(client),
                "Class": label, "Class_Rows": n_class,
                "Class_Proportion_Within_Client": n_class / len(client),
                "Source_Class_Rows": counts[label],
                "Expected_Class_Rows_Per_Client": int(counts[label] // 3 + (client_index <= counts[label] % 3)),
                "Rows_Disjoint": disjoint, "Union_Equals_Training_Set": union_exact,
                "Scope": "synthetic fixture; historical per-client IDs were not exported",
            })
    return rows


def default_class_audit() -> list[dict]:
    common = {
        "Dataset": "SYNTHETIC_TIE_FIXTURE", "Seed": 0, "Protocol": "B04",
        "Algorithm": "LEM2", "Feature_Set": "NOT_APPLICABLE",
        "Reduct_Mode": "NOT_APPLICABLE", "Policy": "DEFAULT_CLASS",
        "Tie_Count": 2,
    }
    rows = [
        {**common, "Scenario": "CENTRALIZED", "Variant": "HISTORICAL_INSERTION_ORDER",
         "Commit_SHA": "PREPATCH_BEHAVIOR_REPRODUCED_BY_INITIAL_FAILING_TEST",
         "Row_Order": "beta,alpha,beta,alpha", "Client_Order": "NOT_APPLICABLE",
         "Default_Class": "beta", "Fallback_Prediction": "beta", "Status": "HISTORICAL_ORDER_SENSITIVE"},
        {**common, "Scenario": "CENTRALIZED", "Variant": "HISTORICAL_INSERTION_ORDER",
         "Commit_SHA": "PREPATCH_BEHAVIOR_REPRODUCED_BY_INITIAL_FAILING_TEST",
         "Row_Order": "alpha,beta,alpha,beta", "Client_Order": "NOT_APPLICABLE",
         "Default_Class": "alpha", "Fallback_Prediction": "alpha", "Status": "HISTORICAL_ORDER_SENSITIVE"},
        {**common, "Scenario": "FED_IID", "Variant": "HISTORICAL_INSERTION_ORDER",
         "Commit_SHA": "PREPATCH_BEHAVIOR_REPRODUCED_BY_INITIAL_FAILING_TEST",
         "Row_Order": "beta,alpha within each client", "Client_Order": "beta then alpha",
         "Default_Class": "beta", "Fallback_Prediction": "beta", "Status": "HISTORICAL_ORDER_SENSITIVE"},
        {**common, "Scenario": "FED_IID", "Variant": "DETERMINISTIC_LEXICAL_TIEBREAK",
         "Commit_SHA": COMMIT, "Row_Order": "both row orders",
         "Client_Order": "all client permutations", "Default_Class": "alpha",
         "Fallback_Prediction": "alpha", "Status": "PASS_ORDER_INVARIANT"},
        {**common, "Dataset": "SYNTHETIC_NUMERIC_TIE_FIXTURE",
         "Scenario": "CENTRALIZED", "Variant": "NATIVE_LABEL_TYPE",
         "Commit_SHA": COMMIT, "Row_Order": "[2, 1]",
         "Client_Order": "NOT_APPLICABLE", "Default_Class": 1,
         "Fallback_Prediction": 1, "Default_Class_Type": "int",
         "Historical_Default_Class_Type": "str",
         "Status": "PASS_NATIVE_TYPE_AND_DETERMINISTIC_TIE"},
        {**common, "Dataset": "SYNTHETIC_NUMERIC_TIE_FIXTURE",
         "Scenario": "FED_IID", "Variant": "NATIVE_LABEL_TYPE",
         "Commit_SHA": COMMIT, "Row_Order": "one label per client",
         "Client_Order": "client_a=2 then client_b=1", "Default_Class": 1,
         "Fallback_Prediction": 1, "Default_Class_Type": "int",
         "Historical_Default_Class_Type": "str",
         "Status": "PASS_NATIVE_TYPE_AND_DETERMINISTIC_TIE"},
    ]
    return rows


def local_global_pos_analysis() -> list[dict]:
    clients = {
        "c0": pd.DataFrame({"f": ["0"] * 4 + ["1"] * 2, "label": ["A"] * 4 + ["B"] * 2}),
        "c1": pd.DataFrame({"f": ["0"] + ["1"] * 3, "label": ["C"] + ["B"] * 3}),
    }
    local_pos = sum(int(beta_positive_mask(frame, ["f"], "label", 1.0).sum())
                    for frame in clients.values())
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    global_pos = int(beta_positive_mask(pooled, ["f"], "label", 1.0).sum())
    local_models = induce_federation(clients, ["f"], "label")
    local_rules, _ = union_rules(local_models)
    central = induce_federation({"central": pooled}, ["f"], "label")["central"]
    probe = pd.DataFrame({"f": ["0", "1", "2"]})

    def profile(rules):
        ctx = build_context(rules, pooled, "label", "B")
        return candidate_profile(match_matrix(probe, rules), ctx, ["A", "B", "C"])

    fed_profile, central_profile = profile(local_rules), profile(central.rules)
    return [{
        "Dataset": "SYNTHETIC_FIXED_CONDITION_FIXTURE", "Seed": 0,
        "Protocol": "B07_FIXED_CONDITION_F_EQUALS", "Scenario": "LOCAL_UNION_VS_CENTRALIZED",
        "Algorithm": "LEM2", "Feature_Set": "{f}", "Reduct_Mode": "FIXED_CONDITION_SET",
        "Policy": "CANDIDATE_PROFILE", "Variant": "A_ALL_RULES", "Commit_SHA": COMMIT,
        "Train_Rows": len(pooled), "Local_POS_Rows": local_pos,
        "Local_POS_Fraction": local_pos / len(pooled), "Global_POS_Rows": global_pos,
        "Global_POS_Fraction": global_pos / len(pooled),
        "Global_POS_Subset_Of_Pooled_Local_POS": global_pos <= local_pos,
        "Local_Only_Positive_Objects": local_pos - global_pos,
        "Global_Boundary_Objects_Local_Positive": local_pos - global_pos,
        "Local_Rule_Count_After_Union": len(local_rules), "Central_Rule_Count": len(central.rules),
        "Probe_Test_Rows": len(probe),
        "Local_Coverage_Rate_pct": 100 * float((~fed_profile["no_hit"]).mean()),
        "Local_Conflict_Rate_pct": 100 * float(fed_profile["multi"].mean()),
        "Local_NoRule_Rate_pct": 100 * float(fed_profile["no_hit"].mean()),
        "Central_Coverage_Rate_pct": 100 * float((~central_profile["no_hit"]).mean()),
        "Central_Conflict_Rate_pct": 100 * float(central_profile["multi"].mean()),
        "Central_NoRule_Rate_pct": 100 * float(central_profile["no_hit"].mean()),
        "Scope": "synthetic mathematical counterexample; same feature and discretization",
    }]


def high_feature_rows() -> list[dict]:
    rows = []
    names = {"wine13": "sklearn_wine", "cancer12": "sklearn_breast_cancer_first12",
             "cancer30": "sklearn_breast_cancer_all30"}
    feature_counts = {"wine13": 13, "cancer12": 12, "cancer30": 30}
    for path in sorted((FEATURE_PILOT / "results").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("status") != "SUCCESS" or record.get("algorithm") != "lem2":
            continue
        case = record["case"]
        dataset_id, mode = case["dataset_id"], record["feature_mode"]
        reduct_mode = ("ALL_FEATURES" if mode == "ALL_FEATURES" else
                       "GREEDY_POS" if mode == "GREEDY_POS" else "EXACT_REDUCT")
        diagnostics = record.get("model_diagnostics", {})
        lengths = [len(rule.get("conditions", [])) for rule in diagnostics.get("rules", [])]
        for metric in record["metrics"]:
            rows.append({
                "Dataset": names[dataset_id], "Seed": int(case["seed"]),
                "Protocol": "NESTED_64_16_20", "Scenario": case["scenario"],
                "Algorithm": "LEM2", "Feature_Set": f"{reduct_mode}_{feature_counts[dataset_id]}",
                "Feature_Budget": feature_counts[dataset_id], "Reduct_Mode": reduct_mode,
                "Policy": metric["selection_policy"], "Variant": metric["rule_variant"],
                "Commit_SHA": LAYER2_COMMIT, "Engine_Content_SHA256": record["software_sha"],
                "Source_Data_SHA256": record["source_sha256"], "Pair_SHA256": record["pair_sha256"],
                "Run_ID": record["run_id"], "Test_Rows": metric["test_rows"],
                "Rule_Count": metric["rule_count"],
                "Mean_Rule_Length_Including_TRUE": float(np.mean(lengths)) if lengths else np.nan,
                "Accuracy_pct": metric["accuracy_pct"],
                "Balanced_Accuracy_pct": metric["balanced_accuracy_pct"],
                "Overall_Conflict_Rate_pct": metric["conflict_rate_pct"],
                "Test_Coverage_pct": metric["test_coverage_pct"],
                "Candidate_Coverage_pct": metric["candidate_coverage_pct"],
                "NoRule_Rate_pct": 100 * metric["no_match_count"] / metric["test_rows"],
                "True_In_Candidate_Count": metric["true_in_candidate_count"],
                "Selected_Features_Per_Client": json.dumps(
                    [len(client["features"]) for client in diagnostics.get("local", {}).values()]),
                "Reduct_Engine": case.get("options", {}).get("reduct_engine", "NOT_USED"),
                "Status": "REUSED_SUCCESSFUL_CHECKPOINT",
            })
    return rows


def ripper_default_rows() -> list[dict]:
    rows = []
    names = {"iris": "sklearn_iris", "wine_first6": "sklearn_wine_first6",
             "breast_cancer_first6": "sklearn_breast_cancer_first6"}
    budgets = {"iris": 4, "wine_first6": 6, "breast_cancer_first6": 6}
    for path in sorted((RIPPER_DEFAULT_PILOT / "results").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        case = record.get("case", {})
        if record.get("status") != "SUCCESS" or record.get("algorithm") != "lem2":
            continue
        dataset_id = case["dataset_id"]
        mode = record["feature_mode"]
        reduct_mode = "ALL_FEATURES" if mode == "ALL_FEATURES" else "EXACT_REDUCT"
        local = record.get("model_diagnostics", {}).get("local", {})
        lengths = [len(rule.get("conditions", []))
                   for rule in record.get("model_diagnostics", {}).get("rules", [])]
        for metric in record["metrics"]:
            rows.append({
                "Dataset": names[dataset_id], "Seed": int(case["seed"]),
                "Protocol": "NESTED_64_16_20", "Scenario": case["scenario"],
                "Algorithm": "LEM2", "Feature_Set": f"{reduct_mode}_{budgets[dataset_id]}",
                "Feature_Budget": budgets[dataset_id], "Reduct_Mode": reduct_mode,
                "Policy": metric["selection_policy"], "Variant": metric["rule_variant"],
                "Commit_SHA": LAYER2_COMMIT, "Engine_Content_SHA256": record["software_sha"],
                "Source_Data_SHA256": record["source_sha256"], "Pair_SHA256": record["pair_sha256"],
                "Run_ID": record["run_id"], "Test_Rows": metric["test_rows"],
                "Rule_Count": metric["rule_count"],
                "Mean_Rule_Length_Including_TRUE": float(np.mean(lengths)) if lengths else np.nan,
                "Accuracy_pct": metric["accuracy_pct"],
                "Balanced_Accuracy_pct": metric["balanced_accuracy_pct"],
                "Overall_Conflict_Rate_pct": metric["conflict_rate_pct"],
                "Test_Coverage_pct": metric["test_coverage_pct"],
                "Candidate_Coverage_pct": metric["candidate_coverage_pct"],
                "NoRule_Rate_pct": 100 * metric["no_match_count"] / metric["test_rows"],
                "True_In_Candidate_Count": metric["true_in_candidate_count"],
                "Selected_Features_Per_Client": json.dumps(
                    [len(client["features"]) for client in local.values()]
                ),
                "Reduct_Engine": case.get("options", {}).get("reduct_engine", "NOT_USED"),
                "Status": "REUSED_SUCCESSFUL_CHECKPOINT",
            })
    return rows


def mean_feature_rows(per_seed_rows: list[dict]) -> list[dict]:
    frame = pd.DataFrame(per_seed_rows)
    key_cols = ["Dataset", "Protocol", "Scenario", "Algorithm", "Feature_Set", "Feature_Budget",
                "Reduct_Mode", "Policy", "Variant", "Commit_SHA", "Reduct_Engine"]
    numeric_cols = ["Test_Rows", "Rule_Count", "Mean_Rule_Length_Including_TRUE", "Accuracy_pct",
                    "Balanced_Accuracy_pct", "Overall_Conflict_Rate_pct", "Test_Coverage_pct",
                    "Candidate_Coverage_pct", "NoRule_Rate_pct", "True_In_Candidate_Count"]
    result = []
    for key, group in frame.groupby(key_cols, dropna=False, sort=True):
        row = dict(zip(key_cols, key))
        seeds = sorted(int(x) for x in group["Seed"].dropna().unique())
        row.update({
            "Seed": f"{seeds[0]}-{seeds[-1]}" if len(seeds) > 1 else str(seeds[0]),
            "N_Seeds": len(seeds), "Aggregation": "MEAN_ACROSS_SEEDS; no STD",
            "Source_Data_SHA256": "SEE_SEED_LEVEL_SOURCE_HASHES",
            "Pair_SHA256": "SEE_SEED_LEVEL_PAIR_HASHES", "Run_ID": "SEE_SEED_LEVEL_RUN_IDS",
            "Selected_Features_Per_Client": "SEE_PER_SEED_ROWS",
        })
        for metric in numeric_cols:
            values = pd.to_numeric(group[metric], errors="coerce")
            row[f"Mean_{metric}"] = float(values.mean()) if values.notna().any() else "NOT_RECORDED"
        row["Status"] = "REUSED_CHECKPOINT_MEAN"
        result.append(row)
    return result


def feature_budget_pair_audit() -> list[dict]:
    index = {}
    for folder in (RIPPER_DEFAULT_PILOT / "results", FEATURE_PILOT / "results"):
        for path in folder.glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            case = record.get("case", {})
            if record.get("status") == "SUCCESS" and record.get("algorithm") == "lem2":
                index[(case.get("dataset_id"), case.get("seed"), case.get("scenario"),
                       record.get("feature_mode"))] = record
    comparisons = [
        ("wine_first6", "wine13", "WINE_F6_TO_F13"),
        ("breast_cancer_first6", "cancer12", "BREAST_CANCER_F6_TO_F12"),
        ("breast_cancer_first6", "cancer30", "BREAST_CANCER_F6_TO_F30"),
    ]
    rows = []
    for small_id, large_id, label in comparisons:
        for mode in ("ALL_FEATURES", "REDUCT"):
            for scenario in ("CENTRALIZED", "FED_IID"):
                left = index.get((small_id, 38, scenario, mode))
                right = index.get((large_id, 38, scenario, mode))
                if not left or not right:
                    continue
                lp, rp = left["pair_contract"], right["pair_contract"]
                rows.append({
                    "Dataset_Pair": label, "Seed": 38, "Protocol": "NESTED_64_16_20",
                    "Scenario": scenario, "Algorithm": "LEM2", "Feature_Mode": mode,
                    "Feature_Set": f"{small_id} nested prefix of {large_id}",
                    "Reduct_Mode": "ALL_FEATURES" if mode == "ALL_FEATURES" else "EXACT_REDUCT",
                    "Policy": "ALL_SIX_POLICIES", "Variant": "A_ALL_RULES_AND_B2",
                    "Commit_SHA": LAYER2_COMMIT,
                    "Split_Row_Hashes_Equal": lp["split_row_hashes"] == rp["split_row_hashes"],
                    "Client_Partition_Hash_Equal": lp["client_partition_sha256"] == rp["client_partition_sha256"],
                    "Source_Hash_Equal": left["source_sha256"] == right["source_sha256"],
                    "Feature_Sets_Differ": lp["features"] != rp["features"],
                    "Small_Pair_SHA256": left["pair_sha256"], "Large_Pair_SHA256": right["pair_sha256"],
                    "Small_Partition_SHA256": lp["client_partition_sha256"],
                    "Large_Partition_SHA256": rp["client_partition_sha256"],
                    "Status": "PAIR_HASH_EXPECTED_TO_DIFFER_BY_FEATURE_CONFIG",
                })
    return rows


def feature_budget_status_rows() -> list[dict]:
    available = {
        ("sklearn_iris", 4): "REUSED_MEAN_10_SEEDS",
        ("sklearn_wine_first6", 6): "REUSED_MEAN_10_SEEDS",
        ("sklearn_wine", 13): "REUSED_SEED_38",
        ("sklearn_breast_cancer_first6", 6): "REUSED_MEAN_10_SEEDS",
        ("sklearn_breast_cancer_first12", 12): "REUSED_SEED_38",
        ("sklearn_breast_cancer_all30", 30): "REUSED_SEED_38",
    }
    datasets = {"sklearn_iris": 4, "sklearn_wine": 13, "sklearn_breast_cancer": 30}
    budgets = (2, 4, 6, 8, 12, 16, "FULL")
    rows = []
    for dataset, full_count in datasets.items():
        for budget in budgets:
            count = full_count if budget == "FULL" else int(budget)
            if count > full_count:
                continue
            if dataset == "sklearn_wine" and count == 6:
                identity = "sklearn_wine_first6"
            elif dataset == "sklearn_breast_cancer" and count == 6:
                identity = "sklearn_breast_cancer_first6"
            elif dataset == "sklearn_breast_cancer" and count == 12:
                identity = "sklearn_breast_cancer_first12"
            elif dataset == "sklearn_breast_cancer" and count == 30:
                identity = "sklearn_breast_cancer_all30"
            else:
                identity = dataset
            status = available.get((identity, count))
            if count == full_count and status is None:
                status = "NOT_RUN"
            rows.append({
                "Dataset": dataset, "Seed": "38-47" if status == "REUSED_MEAN_10_SEEDS" else
                "38" if status == "REUSED_SEED_38" else "NOT_RUN",
                "Protocol": "NESTED_64_16_20", "Scenario": "NOT_APPLICABLE",
                "Algorithm": "LEM2", "Feature_Set": f"{identity}_F{count}",
                "Feature_Budget": count, "Reduct_Mode": "ALL_FEATURES_AND_REDUCT",
                "Policy": "ALL_SIX_POLICIES" if status else "NOT_RUN",
                "Variant": "A_AND_B2" if status else "NOT_RUN", "Commit_SHA": LAYER2_COMMIT,
                "Status": status or "NOT_RUN_RESOURCE_PRIORITY",
                "Note": "existing pilot only; no new run launched",
            })
    return rows


def reduct_ablation_rows(feature_rows: list[dict]) -> list[dict]:
    result = []
    datasets = sorted({r["Dataset"] for r in feature_rows})
    for dataset in datasets:
        modes = sorted({r["Reduct_Mode"] for r in feature_rows if r["Dataset"] == dataset})
        for mode in modes:
            for policy in sorted({r["Policy"] for r in feature_rows}):
                for variant in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
                    scope = [r for r in feature_rows if r["Dataset"] == dataset and r["Reduct_Mode"] == mode
                             and r["Policy"] == policy and r["Variant"] == variant]
                    for seed in sorted({r["Seed"] for r in scope}):
                        seed_scope = [r for r in scope if r["Seed"] == seed]
                        cen = next((r for r in seed_scope if r["Scenario"] == "CENTRALIZED"), None)
                        iid = next((r for r in seed_scope if r["Scenario"] == "FED_IID"), None)
                        if cen and iid:
                            result.append({
                                "Dataset": dataset, "Seed": seed, "Protocol": "NESTED_64_16_20",
                                "Scenario": "CENTRALIZED_vs_FED_IID", "Algorithm": "LEM2",
                                "Feature_Set": cen["Feature_Set"], "Feature_Count": cen["Feature_Budget"],
                            "Reduct_Mode": mode,
                            "Ablation_Arm": ("R0_ALL_FEATURES" if mode == "ALL_FEATURES" else
                                             "R2_GREEDY_POS" if mode == "GREEDY_POS" else "R2_LOCAL_REDUCT"),
                            "Policy": policy, "Variant": variant,
                                "Commit_SHA": LAYER2_COMMIT,
                                "Central_Rules": cen["Rule_Count"], "Fed_IID_Rules": iid["Rule_Count"],
                                "Central_Mean_Rule_Length": cen["Mean_Rule_Length_Including_TRUE"],
                                "Fed_IID_Mean_Rule_Length": iid["Mean_Rule_Length_Including_TRUE"],
                                "Central_Coverage_pct": cen["Test_Coverage_pct"],
                                "Fed_IID_Coverage_pct": iid["Test_Coverage_pct"],
                                "Central_Conflict_pct": cen["Overall_Conflict_Rate_pct"],
                                "Fed_IID_Conflict_pct": iid["Overall_Conflict_Rate_pct"],
                                "Central_Accuracy_pct": cen["Accuracy_pct"], "Fed_IID_Accuracy_pct": iid["Accuracy_pct"],
                                "Fed_IID_minus_Central_Accuracy_pp": iid["Accuracy_pct"] - cen["Accuracy_pct"],
                                "Central_Selected_Features": cen["Selected_Features_Per_Client"],
                                "Fed_IID_Selected_Features": iid["Selected_Features_Per_Client"],
                                "Status": "REUSED_LAYER2_PILOT_PAIR; NOT_FULL_188_DATASET_ABLATION",
                            })

    table = pd.read_csv(LEGACY_COMPARISON)
    policy_columns = {
        "FIRST_MATCH": "mean_accuracy_FIRST_MATCH", "GLOBAL_STRENGTH": "mean_accuracy_GLOBAL_STRENGTH",
        "POPULATION_GLOBAL": "mean_accuracy_POPULATION_GLOBAL",
        "POPULATION_STANDARD": "mean_accuracy_POPULATION_STANDARD",
        "SIMPLE_VOTING": "mean_accuracy_SIMPLE_VOTING", "STANDARD_VOTING": "mean_accuracy_STANDARD_VOTING",
    }
    central = table[table["scenario"] == "CENTRALIZED"].iloc[0]
    fed = table[table["scenario"] == "FED_IID"].iloc[0]
    for policy, column in policy_columns.items():
        result.append({
            "Dataset": "181_COMMON_PAIRED_DATASET_AGGREGATE", "Seed": "POOLED_SEEDS_NOT_EXPORTED",
            "Protocol": "NOT_RECORDED_IN_SOURCE_AGGREGATE", "Scenario": "CENTRALIZED_vs_FED_IID",
            "Algorithm": "LEM2", "Feature_Set": "PER_DATASET_REGISTRY; NOT_RETAINED_HERE",
            "Feature_Count": "NOT_RECORDED", "Reduct_Mode": "NOT_EXPORTED",
            "Ablation_Arm": "HISTORICAL_DEFAULT_PIPELINE_MODE_NOT_EXPLICITLY_EXPORTED",
            "Policy": policy, "Variant": "A_ALL_RULES", "Commit_SHA": "NOT_RECORDED_IN_SOURCE_AGGREGATE",
            "Dataset_Count": int(central["datasets"]), "Central_Runs": int(central["valid_runs"]),
            "Fed_IID_Runs": int(fed["valid_runs"]), "Central_Accuracy_pct": central[column],
            "Fed_IID_Accuracy_pct": fed[column], "Fed_IID_minus_Central_Accuracy_pp": fed[column] - central[column],
            "Central_Rules": central["mean_rule_count"], "Fed_IID_Rules": fed["mean_rule_count"],
            "Central_Coverage_pct": central["mean_coverage_pct"], "Fed_IID_Coverage_pct": fed["mean_coverage_pct"],
            "Central_Conflict_pct": central["mean_conflict_rate_pct"],
            "Fed_IID_Conflict_pct": fed["mean_conflict_rate_pct"],
            "Central_NoRule_pct": central["mean_norule_rate_pct"], "Fed_IID_NoRule_pct": fed["mean_norule_rate_pct"],
            "Status": "HISTORICAL_POOLED_MEANS_ONLY; protocol/seed/head not exported in source row",
        })
    result.append({
        "Dataset": "NOT_RUN", "Seed": "NOT_RUN", "Protocol": "NOT_RUN",
        "Scenario": "CENTRALIZED_vs_FED_IID", "Algorithm": "LEM2",
        "Feature_Set": "SHARED_GLOBAL_REDUCT", "Feature_Count": "NOT_RUN",
        "Reduct_Mode": "SHARED_GLOBAL_REDUCT", "Ablation_Arm": "R1_SHARED_GLOBAL_REDUCT",
        "Policy": "ALL_SIX_POLICIES",
        "Variant": "A_ALL_RULES_AND_B2", "Commit_SHA": COMMIT,
        "Status": "NOT_RUN; planned controlled-information research arm",
    })
    return result


def conflict_decomposition_rows() -> list[dict]:
    source = pd.read_csv(REPLAY_DIAGNOSTICS)
    rows = []
    for row in source.to_dict(orient="records"):
        n, covered, conflict, single, no_rule = (
            int(row["test_rows"]), int(row["covered_rows"]), int(row["conflict_rows"]),
            int(row["single_candidate_rows"]), int(row["norule_rows"]),
        )
        rows.append({
            "Dataset": row["dataset"], "Seed": row["seed"],
            "Protocol": "NOT_RECORDED_IN_REPLAY_EXPORT", "Scenario": row["scenario"],
            "Algorithm": "LEM2", "Feature_Set": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Reduct_Mode": "NOT_RECORDED_IN_REPLAY_EXPORT", "Policy": row["policy"],
            "Variant": row["rule_variant"], "Commit_SHA": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Replay_Sample": "83 datasets x seeds 1-3; per-dataset max rows <= 1500",
            "Test_Rows": n, "Covered_Rows": covered, "Conflict_Rows": conflict,
            "Single_Decision_Rows": single, "NoRule_Rows": no_rule,
            "Overall_Conflict_Rate_pct": 100 * conflict / n if n else "NOT_APPLICABLE",
            "Conditional_Conflict_Rate_pct": 100 * conflict / covered if covered else "NOT_APPLICABLE",
            "Coverage_pct": 100 * covered / n if n else "NOT_APPLICABLE",
            "NoRule_Rate_pct": 100 * no_rule / n if n else "NOT_APPLICABLE",
            "Single_Decision_Match_Rate_pct": 100 * single / n if n else "NOT_APPLICABLE",
            "Candidate_Coverage_pct": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Conflict_Only_Accuracy_pct": row["conflict_only_accuracy_pct"] if conflict else "NOT_APPLICABLE",
            "NoRule_Default_Accuracy_pct": row["norule_default_accuracy_pct"] if no_rule else "NOT_APPLICABLE",
            "Rule_Covered_Accuracy_pct": row["rule_covered_accuracy_pct"] if covered else "NOT_APPLICABLE",
            "Overall_Accuracy_pct": row["overall_accuracy_pct"],
            "Rule_Count": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Mean_Rule_Length": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "TRUE_Rule_Contribution": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Local_POS": "NOT_RECORDED_IN_REPLAY_EXPORT", "Global_POS": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Status": "REUSED_REPLAY; unavailable fields remain explicitly marked",
        })
    return rows


def conflict_decomposition_summary(rows: list[dict]) -> list[dict]:
    frame = pd.DataFrame(rows)
    metrics = [
        "Overall_Conflict_Rate_pct", "Conditional_Conflict_Rate_pct", "Coverage_pct",
        "NoRule_Rate_pct", "Single_Decision_Match_Rate_pct",
        "Conflict_Only_Accuracy_pct", "NoRule_Default_Accuracy_pct", "Rule_Covered_Accuracy_pct",
    ]
    out = []
    for (scenario, variant, policy), group in frame.groupby(["Scenario", "Variant", "Policy"], sort=True):
        row = {
            "Dataset": "83_DATASET_REPLAY_SAMPLE_MEAN", "Seed": "SEEDS_1_TO_3",
            "Protocol": "NOT_RECORDED_IN_REPLAY_EXPORT", "Scenario": scenario,
            "Algorithm": "LEM2", "Feature_Set": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Reduct_Mode": "NOT_RECORDED_IN_REPLAY_EXPORT", "Policy": policy,
            "Variant": variant, "Commit_SHA": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Models": int(len(group)), "Datasets": int(group["Dataset"].nunique()),
            "Aggregation": "MEAN_ACROSS_MODEL_RATES; no STD",
        }
        for metric in metrics:
            values = pd.to_numeric(group[metric], errors="coerce")
            row[f"Mean_{metric}"] = float(values.mean()) if values.notna().any() else "NOT_APPLICABLE"
        tests = int(group["Test_Rows"].sum())
        covered = int(group["Covered_Rows"].sum())
        conflicts = int(group["Conflict_Rows"].sum())
        row["Pooled_Overall_Conflict_Rate_pct"] = 100.0 * conflicts / tests if tests else "NOT_APPLICABLE"
        row["Pooled_Conditional_Conflict_Rate_pct"] = 100.0 * conflicts / covered if covered else "NOT_APPLICABLE"
        row["Status"] = "REUSED_REPLAY; model mean and pooled-count rates are both shown"
        out.append(row)
    return out


def build_manifest() -> None:
    rows = []
    for path in sorted(OUT.rglob("*")):
        if not path.is_file() or path.name == "EVIDENCE_MANIFEST.csv":
            continue
        rel = path.relative_to(ROOT).as_posix()
        if (rel.startswith("research_sprint_20261130/raw/high_feature_pilot/")
                or rel.startswith("research_sprint_20261130/raw/ripper_default_pilot/")):
            source_type, source_commit = "REUSED_LAYER2_HIGH_FEATURE_PILOT", LAYER2_COMMIT
        elif rel.startswith("research_sprint_20261130/raw/prior_replay/"):
            source_type, source_commit = "COPIED_PRIOR_REPLAY_OR_AGGREGATE", "NOT_RECORDED_IN_REPLAY_EXPORT"
        else:
            source_type, source_commit = "SPRINT_WORKTREE_OR_GENERATED_ARTIFACT", COMMIT
        rows.append({
            "Path": rel, "SHA256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "Bytes": path.stat().st_size, "Source_Type": source_type,
            "Source_Code_Commit": source_commit,
        })
    write_csv(OUT / "EVIDENCE_MANIFEST.csv", rows)


def main() -> None:
    write_csv(OUT / "IID_PARTITION_AUDIT.csv", iid_partition_audit())
    write_csv(OUT / "DEFAULT_CLASS_AUDIT.csv", default_class_audit())
    write_csv(OUT / "LOCAL_GLOBAL_POS_ANALYSIS.csv", local_global_pos_analysis())
    feature_rows = high_feature_rows() + ripper_default_rows()
    write_csv(OUT / "FEATURE_SCALING_RESULTS_PER_SEED.csv", feature_rows)
    write_csv(OUT / "FEATURE_SCALING_RESULTS.csv", mean_feature_rows(feature_rows))
    write_csv(OUT / "FEATURE_BUDGET_PAIR_AUDIT.csv", feature_budget_pair_audit())
    write_csv(OUT / "FEATURE_BUDGET_STATUS.csv", feature_budget_status_rows())
    write_csv(OUT / "REDUCT_ABLATION_RESULTS.csv", reduct_ablation_rows(feature_rows))
    decomposition = conflict_decomposition_rows()
    write_csv(OUT / "CONFLICT_DECOMPOSITION.csv", decomposition)
    write_csv(OUT / "CONFLICT_DECOMPOSITION_SUMMARY.csv", conflict_decomposition_summary(decomposition))
    build_manifest()
    print(json.dumps({
        "feature_metric_rows_per_seed": len(feature_rows),
        "feature_metric_mean_rows": len(pd.read_csv(OUT / "FEATURE_SCALING_RESULTS.csv")),
        "feature_budget_pair_rows": len(pd.read_csv(OUT / "FEATURE_BUDGET_PAIR_AUDIT.csv")),
        "conflict_replay_rows": len(pd.read_csv(OUT / "CONFLICT_DECOMPOSITION.csv")),
        "reduct_ablation_rows": len(pd.read_csv(OUT / "REDUCT_ABLATION_RESULTS.csv")),
        "iid_partition_rows": len(pd.read_csv(OUT / "IID_PARTITION_AUDIT.csv")),
        "evidence_manifest_rows": len(pd.read_csv(OUT / "EVIDENCE_MANIFEST.csv")),
    }, indent=2))


if __name__ == "__main__":
    main()
