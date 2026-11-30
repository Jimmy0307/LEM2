#!/usr/bin/env python3
"""Build additive, read-only analyses from already materialized sprint artifacts.

This script does not train models, mutate historical artifacts, or touch checkpoints.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]
SPRINT = ROOT / "research_sprint_20261130"
OUT = SPRINT / "addenda"
EXPANDED = Path(r"D:\Desk\LEM2_expanded_resume")
ANALYSIS_SHA = "2fb5787dc31b0e04023147ff120f47e5bdeecc40"
FIX_SHA = "272c94aaa721111ac0bec0918f5bf2ca45c7ec3e"
REPLAY_SHA = "56e293c7ddcaadc39d44d6e7522842c2b04b33e0"
RUN_PROTOCOL_SHA = "d24d1cc6b23106b7218c1516352e9639dc2c05a5"
RUN_P602020_SHA = "21ce17d5f35b69c0d99262d41276892a32d66d89"
NOW = datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_gzip_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0]) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def number(value: Any) -> float:
    return float(value)


def key(row: dict[str, str], policy_field: str) -> tuple[str, ...]:
    return (row["dataset"], row["seed"], row["scenario"], row["rule_variant"], row[policy_field])


def scenario_group(scenario: str) -> str:
    if scenario == "CENTRALIZED":
        return "CENTRALIZED"
    if scenario == "FED_IID":
        return "FED_IID"
    if scenario == "FED_A01":
        return "NON_IID_ALPHA_0.1"
    if scenario == "FED_A05":
        return "NON_IID_ALPHA_0.5"
    return scenario


def normalize_dataset(dataset_dir: str) -> str:
    return dataset_dir.replace("__", ":", 1)


def mean(values: Iterable[float]) -> float | str:
    values = list(values)
    return sum(values) / len(values) if values else "NOT_APPLICABLE"


def metric_mean(rows: list[dict[str, Any]], field: str) -> float | str:
    values = []
    for row in rows:
        value = row[field]
        if value in ("NOT_APPLICABLE", "NOT_RECORDED_IN_REPLAY_EXPORT", None, ""):
            continue
        values.append(number(value))
    return mean(values)


def build_replay_outputs() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    replay_path = SPRINT / "raw/prior_replay/CONFLICT_DIAGNOSTICS_PER_MODEL.csv.gz"
    model_path = EXPANDED / "report_data_interim_20261130/MODEL_RESULTS_main_complete.csv.gz"
    replay = read_gzip_csv(replay_path)
    model_rows = read_gzip_csv(model_path)
    model_map = {key(row, "selection_policy"): row for row in model_rows}
    if len(model_map) != len(model_rows):
        raise ValueError("Duplicate compound keys in completed model results")
    if len({key(row, "policy") for row in replay}) != len(replay):
        raise ValueError("Duplicate compound keys in conflict replay")

    missing = 0
    parity = {"accuracy": 0, "coverage": 0, "conflict": 0}
    candidate_nonintegral = 0
    joined: list[dict[str, Any]] = []
    paired_accuracy: dict[tuple[str, str, str, str], dict[str, float]] = defaultdict(dict)

    for row in replay:
        model = model_map.get(key(row, "policy"))
        if model is None:
            missing += 1
            continue
        n = int(row["test_rows"])
        covered = int(row["covered_rows"])
        conflicts = int(row["conflict_rows"])
        no_rule = int(row["norule_rows"])
        accuracy = number(row["overall_accuracy_pct"])
        coverage = 100.0 * covered / n if n else math.nan
        conflict_rate = 100.0 * conflicts / n if n else math.nan
        if abs(accuracy - number(model["accuracy_pct"])) > 1e-7:
            parity["accuracy"] += 1
        if abs(coverage - number(model["coverage_pct"])) > 1e-7:
            parity["coverage"] += 1
        if abs(conflict_rate - number(model["conflict_rate_pct"])) > 1e-7:
            parity["conflict"] += 1
        candidate_pct = number(model["candidate_coverage_pct"])
        candidate_rows_raw = candidate_pct * n / 100.0
        candidate_rows = round(candidate_rows_raw)
        if abs(candidate_rows_raw - candidate_rows) > 1e-5:
            candidate_nonintegral += 1

        scenario = row["scenario"]
        gap_key = (row["dataset"], row["seed"], row["rule_variant"], row["policy"])
        paired_accuracy[gap_key][scenario] = accuracy
        joined.append({
            "Dataset": row["dataset"],
            "Seed": row["seed"],
            "Protocol": "NESTED_64_16_20 inferred by exact join to main result; replay itself omits protocol",
            "Scenario": scenario,
            "Scenario_Group": scenario_group(scenario),
            "Algorithm": "LEM2",
            "Feature_Set": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Reduct_Mode": "NOT_RECORDED_IN_REPLAY_EXPORT",
            "Policy": row["policy"],
            "Variant": row["rule_variant"],
            "Replay_Source_Commit": REPLAY_SHA,
            "Analysis_Commit": ANALYSIS_SHA,
            "Test_Rows": n,
            "Covered_Rows": covered,
            "Conflict_Rows": conflicts,
            "Single_Decision_Rows": int(row["single_candidate_rows"]),
            "NoRule_Rows": no_rule,
            "Overall_Conflict_Rate_pct": conflict_rate,
            "Conditional_Conflict_Rate_pct": 100.0 * conflicts / covered if covered else "NOT_APPLICABLE",
            "Coverage_pct": coverage,
            "NoRule_Rate_pct": 100.0 * no_rule / n if n else math.nan,
            "Default_Accuracy_pct": number(row["norule_default_accuracy_pct"]) if no_rule else "NOT_APPLICABLE",
            "Rule_Covered_Accuracy_pct": number(row["rule_covered_accuracy_pct"]) if covered else "NOT_APPLICABLE",
            "Conflict_Only_Accuracy_pct": number(row["conflict_only_accuracy_pct"]) if conflicts else "NOT_APPLICABLE",
            "Candidate_Coverage_pct": candidate_pct,
            "Candidate_Coverage_Rows_Recovered": candidate_rows,
            "Overall_Accuracy_pct": accuracy,
            "Historical_Default_Prediction_Share_pct": number(row["default_prediction_share_pct"]),
            "Historical_Default_Contribution_To_Correct_pct": number(row["default_contribution_to_correct_pct"]),
            "Historical_Default_Class": "NOT_RECORDED_IN_REPLAY_OR_MODEL_RESULT",
            "PostFix_Default_Class": "NOT_RECOMPUTED",
            "PostFix_Prediction_Accuracy_pct": "NOT_RECOMPUTED",
            "PostFix_Accuracy_Delta_pp": "NOT_RECOMPUTED",
            "Potentially_Impactable_Rows_Upper_Bound": no_rule if row["policy"] == "FIRST_MATCH" else no_rule + conflicts,
            "Impact_Upper_Bound_Mechanism": "NoRule only for FIRST_MATCH; NoRule plus conflict tie for voting policies; loose bound, not an estimate",
            "Evidence_Status": "EXACT_KEY_MATCH; replay Accuracy/Coverage/Conflict parity checked against completed result",
        })

    if len(replay) != 11952 or missing:
        raise ValueError(f"Unexpected replay/join scope: rows={len(replay)} missing={missing}")

    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in joined:
        groups[(row["Scenario"], row["Variant"], row["Policy"])].append(row)
    summary: list[dict[str, Any]] = []
    for (scenario, variant, policy), rows in sorted(groups.items()):
        sum_test = sum(int(r["Test_Rows"]) for r in rows)
        sum_covered = sum(int(r["Covered_Rows"]) for r in rows)
        sum_conflict = sum(int(r["Conflict_Rows"]) for r in rows)
        sum_no_rule = sum(int(r["NoRule_Rows"]) for r in rows)
        sum_candidate = sum(int(r["Candidate_Coverage_Rows_Recovered"]) for r in rows)
        summary.append({
            "Scenario": scenario,
            "Scenario_Group": scenario_group(scenario),
            "Variant": variant,
            "Policy": policy,
            "Models": len(rows),
            "Datasets": len({r["Dataset"] for r in rows}),
            "Seeds": len({r["Seed"] for r in rows}),
            "Conditional_Conflict_Models": sum(int(r["Covered_Rows"]) > 0 for r in rows),
            "Default_Accuracy_Models": sum(int(r["NoRule_Rows"]) > 0 for r in rows),
            "Rule_Covered_Accuracy_Models": sum(int(r["Covered_Rows"]) > 0 for r in rows),
            "Conflict_Only_Accuracy_Models": sum(int(r["Conflict_Rows"]) > 0 for r in rows),
            "Aggregation": "MEAN_OF_MODEL_RATES plus pooled count ratios; no STD",
            "Mean_Overall_Conflict_Rate_pct": mean(number(r["Overall_Conflict_Rate_pct"]) for r in rows),
            "Mean_Conditional_Conflict_Rate_pct": mean(number(r["Conditional_Conflict_Rate_pct"]) for r in rows if isinstance(r["Conditional_Conflict_Rate_pct"], (int, float))),
            "Mean_Coverage_pct": mean(number(r["Coverage_pct"]) for r in rows),
            "Mean_NoRule_Rate_pct": mean(number(r["NoRule_Rate_pct"]) for r in rows),
            "Mean_Default_Accuracy_pct": metric_mean(rows, "Default_Accuracy_pct"),
            "Mean_Rule_Covered_Accuracy_pct": metric_mean(rows, "Rule_Covered_Accuracy_pct"),
            "Mean_Conflict_Only_Accuracy_pct": metric_mean(rows, "Conflict_Only_Accuracy_pct"),
            "Mean_Candidate_Coverage_pct": mean(number(r["Candidate_Coverage_pct"]) for r in rows),
            "Pooled_Test_Rows": sum_test,
            "Pooled_Covered_Rows": sum_covered,
            "Pooled_Conflict_Rows": sum_conflict,
            "Pooled_NoRule_Rows": sum_no_rule,
            "Pooled_Overall_Conflict_Rate_pct": 100.0 * sum_conflict / sum_test if sum_test else "NOT_APPLICABLE",
            "Pooled_Conditional_Conflict_Rate_pct": 100.0 * sum_conflict / sum_covered if sum_covered else "NOT_APPLICABLE",
            "Pooled_Coverage_pct": 100.0 * sum_covered / sum_test if sum_test else "NOT_APPLICABLE",
            "Pooled_NoRule_Rate_pct": 100.0 * sum_no_rule / sum_test if sum_test else "NOT_APPLICABLE",
            "Pooled_Candidate_Coverage_Rows_Recovered": sum_candidate,
            "Pooled_Candidate_Coverage_pct": 100.0 * sum_candidate / sum_test if sum_test else "NOT_APPLICABLE",
        })

    gaps: dict[tuple[str, str], list[float]] = defaultdict(list)
    for (dataset, seed, variant, policy), pair in paired_accuracy.items():
        if "CENTRALIZED" in pair and "FED_IID" in pair:
            gaps[(variant, policy)].append(pair["FED_IID"] - pair["CENTRALIZED"])
    gap_rows = [{
        "Dataset_Count": 83,
        "Paired_Models": len(values),
        "Seeds": "1-3",
        "Variant": variant,
        "Policy": policy,
        "Mean_Fed_IID_minus_Centralized_Accuracy_pp": mean(values),
        "PostFix_Gap": "NOT_RECOMPUTED; replay lacks default labels and row predictions",
        "Source_Commit": REPLAY_SHA,
        "Evidence_Status": "HISTORICAL_PRE_FIX_REPLAY; exact matched keys",
    } for (variant, policy), values in sorted(gaps.items())]
    write_csv(OUT / "CONFLICT_DECOMPOSITION_RECONCILED.csv", joined)
    write_csv(OUT / "CONFLICT_DECOMPOSITION_RECONCILED_SUMMARY.csv", summary)
    write_csv(OUT / "DEFAULT_CLASS_IMPACT_ANALYSIS.csv", joined)
    write_csv(OUT / "DEFAULT_CLASS_PAIRED_GAP.csv", gap_rows)
    parity_report = {
        "replay_rows": len(replay),
        "unique_replay_keys": len({key(row, "policy") for row in replay}),
        "model_rows": len(model_rows),
        "exact_compound_key_matches": len(replay) - missing,
        "missing_model_keys": missing,
        "accuracy_mismatches": parity["accuracy"],
        "coverage_mismatches": parity["coverage"],
        "conflict_mismatches": parity["conflict"],
        "candidate_coverage_nonintegral_recovery_rows": candidate_nonintegral,
    }
    return joined, summary, {"parity": parity_report, "gap_rows": gap_rows}


def build_fallback_source_pilot() -> list[dict[str, Any]]:
    source = read_csv(SPRINT / "raw/ripper_default_pilot/ALL_ROWS.csv")
    arms = {"ripper_native_default", "ripper_shared_majority"}
    paired: dict[tuple[str, ...], dict[str, dict[str, str]]] = defaultdict(dict)
    fields = ("dataset", "seed", "scenario", "feature_mode", "rule_variant", "policy")
    for row in source:
        if row["arm"] in arms:
            paired[tuple(row[name] for name in fields)][row["arm"]] = row
    output = []
    for run_key, pair in sorted(paired.items()):
        if arms - pair.keys():
            continue
        native = pair["ripper_native_default"]
        shared = pair["ripper_shared_majority"]
        output.append({
            **dict(zip(("Dataset", "Seed", "Scenario", "Feature_Mode", "Rule_Variant", "Policy"), run_key)),
            "Fallback_Comparison": "RIPPER_NATIVE_DEFAULT_VS_SHARED_POOLED_MAJORITY; not the 272c94a code patch",
            "Native_Default_Class": native["default_class"],
            "Shared_Majority_Default_Class": shared["default_class"],
            "Default_Changed": native["default_class"] != shared["default_class"],
            "Same_Rules_SHA256": native["rules_sha256"] == shared["rules_sha256"],
            "Same_NoRule_pct": native["no_match_pct"] == shared["no_match_pct"],
            "Same_Conflict_pct": native["conflict_pct"] == shared["conflict_pct"],
            "NoRule_pct": native["no_match_pct"],
            "Conflict_pct": native["conflict_pct"],
            "Native_Accuracy_pct": native["accuracy_pct"],
            "Shared_Majority_Accuracy_pct": shared["accuracy_pct"],
            "Shared_minus_Native_Accuracy_pp": number(shared["accuracy_pct"]) - number(native["accuracy_pct"]),
            "Source_Commit": "aa8be93eb3ec119c9aab343adef9c0f884b19c3d",
            "Evidence_Status": "REUSED_CONTROL_PILOT; aggregate accuracy only; not post-fix replay",
        })
    write_csv(OUT / "FALLBACK_SOURCE_SENSITIVITY_PILOT.csv", output)
    return output


def build_feature_export() -> list[dict[str, Any]]:
    source = read_csv(SPRINT / "FEATURE_SCALING_RESULTS_PER_SEED.csv")
    mapping = {
        "sklearn_wine_first6": ("Wine", 6),
        "sklearn_wine": ("Wine", 13),
        "sklearn_breast_cancer_first6": ("Breast Cancer", 6),
        "sklearn_breast_cancer_first12": ("Breast Cancer", 12),
        "sklearn_breast_cancer_all30": ("Breast Cancer", 30),
    }
    output: list[dict[str, Any]] = []
    for row in source:
        if row["Dataset"] not in mapping:
            continue
        display_name, budget = mapping[row["Dataset"]]
        try:
            per_client = json.loads(row["Selected_Features_Per_Client"])
        except (TypeError, json.JSONDecodeError):
            per_client = []
        if not isinstance(per_client, list):
            per_client = []
        per_client_sizes = [int(x) for x in per_client if isinstance(x, (int, float))]
        mode = row["Reduct_Mode"]
        output.append({
            "Dataset": display_name,
            "Dataset_Source_Key": row["Dataset"],
            "Seed": row["Seed"],
            "Protocol": row["Protocol"],
            "Scenario": row["Scenario"],
            "Algorithm": row["Algorithm"],
            "Feature_Budget": budget,
            "Feature_Set": row["Feature_Set"],
            "Feature_Mode": mode,
            "Rule_Variant": row["Variant"],
            "Conflict_Policy": row["Policy"],
            "Accuracy_pct": row["Accuracy_pct"],
            "Coverage_pct": row["Test_Coverage_pct"],
            "Conflict_pct": row["Overall_Conflict_Rate_pct"],
            "Rule_Count": row["Rule_Count"],
            "Reduct_Size_Per_Client_JSON": json.dumps(per_client_sizes, separators=(",", ":")),
            "Reduct_Size_Total": sum(per_client_sizes) if per_client_sizes else "NOT_RECORDED",
            "Reduct_Size_Mean_Per_Client": mean(per_client_sizes) if per_client_sizes else "NOT_RECORDED",
            "Reduct_Engine": row["Reduct_Engine"],
            "Run_ID": row["Run_ID"],
            "Source_Data_SHA256": row["Source_Data_SHA256"],
            "Pair_SHA256": row["Pair_SHA256"],
            "Source_Commit": row["Commit_SHA"],
            "Status": row["Status"],
        })
    if not output:
        raise ValueError("No Wine/Breast Cancer F6/F12/F13/F30 records were found")
    write_csv(OUT / "FEATURE_SCALING_WINE_BREAST_CANCER.csv", output)
    return output


def build_dataset_scope() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    status_dir = EXPANDED / "audit_20261130/raw"
    report_dir = EXPANDED / "report_data_interim_20261130"
    fullscale_dir = ROOT / "docs/research/full_scale_20261118"
    main_plan = {normalize_dataset(r["dataset_dir"]): r for r in read_csv(status_dir / "status_by_dataset_main.csv")}
    protocol_plan = {normalize_dataset(r["dataset_dir"]): r for r in read_csv(status_dir / "status_by_dataset_protocol.csv")}
    p60_plan = {normalize_dataset(r["dataset_dir"]): r for r in read_csv(status_dir / "status_by_dataset_p60.csv")}
    main_complete_rows = {normalize_dataset(r["dataset_dir"]): r for r in read_csv(report_dir / "COMPLETENESS_main.csv")}
    protocol_complete_rows = {normalize_dataset(r["dataset_dir"]): r for r in read_csv(report_dir / "COMPLETENESS_protocol.csv")}

    main_ids = set(main_plan)
    protocol_ids = set(protocol_plan)
    p60_ids = set(p60_plan)
    base_data = read_csv(fullscale_dir / "DATASET_BEST.csv")
    retry1_data = read_csv(fullscale_dir / "retry_44458946036/DATASET_BEST.csv")
    retry2_data = read_csv(fullscale_dir / "retry_44465026637/DATASET_BEST.csv")

    def scenario_sets(rows: list[dict[str, str]]) -> dict[str, set[str]]:
        out: dict[str, set[str]] = defaultdict(set)
        for row in rows:
            out[row["scenario"]].add(row["dataset"])
        return out

    base_sets = scenario_sets(base_data)
    retry1_sets = scenario_sets(retry1_data)
    retry2_sets = scenario_sets(retry2_data)
    base_all4 = set.intersection(*(base_sets[s] for s in ("CENTRALIZED", "FED_IID", "FED_A01", "FED_A05")))
    retry1_all4 = set.intersection(*(retry1_sets[s] for s in ("CENTRALIZED", "FED_IID", "FED_A01", "FED_A05")))
    retry2_all4 = set.intersection(*(retry2_sets[s] for s in ("CENTRALIZED", "FED_IID", "FED_A01", "FED_A05")))
    main_full = {d for d, r in main_complete_rows.items() if int(r["ok"]) == 168 and int(r["failed"]) == 0}
    protocol_full = {d for d, r in protocol_complete_rows.items() if int(r["ok"]) == 168 and int(r["failed"]) == 0}

    scopes: list[tuple[str, set[str], str, str, str, str, str]] = []
    def add_scope(scope_id: str, ids: set[str], criteria: str, completion: str, version: str, artifact: str, status: str = "MEMBERSHIP"):
        scopes.append((scope_id, ids, criteria, completion, version, artifact, status))

    add_scope("FULLSCALE_BASE_ALL4_179", base_all4,
              "dataset has rows for CENTRALIZED, FED_IID, FED_A01, FED_A05 in baseline full-scale export",
              "four scenario rows each carry n_seeds=5", "full-scale base; SHA 549174ced482ad01dd51852b2ceb77eb6f6a4674",
              "docs/research/full_scale_20261118/DATASET_BEST.csv", "COMPLETE_IN_ALL_FOUR_SCENARIOS")
    add_scope("FULLSCALE_BASE_CENTRALIZED_183", base_sets["CENTRALIZED"],
              "dataset appears in baseline full-scale CENTRALIZED scenario output",
              "scenario row has n_seeds=5", "full-scale base; SHA 549174ced482ad01dd51852b2ceb77eb6f6a4674",
              "docs/research/full_scale_20261118/DATASET_BEST.csv", "SCENARIO_ROW_PRESENT")
    add_scope("FULLSCALE_BASE_FED_IID_180", base_sets["FED_IID"],
              "dataset appears in baseline full-scale FED_IID scenario output",
              "scenario row has n_seeds=5", "full-scale base; SHA 549174ced482ad01dd51852b2ceb77eb6f6a4674",
              "docs/research/full_scale_20261118/DATASET_BEST.csv", "SCENARIO_ROW_PRESENT")
    add_scope("FULLSCALE_RETRY1_ALL4_131", retry1_all4,
              "dataset has rows for all four scenarios in retry run 44458946036",
              "four scenario rows each carry n_seeds=5", "retry 44458946036; SHA fba15d9087157ce1b566cf260bd7d93098ae731e",
              "docs/research/full_scale_20261118/retry_44458946036/DATASET_BEST.csv", "COMPLETE_IN_ALL_FOUR_SCENARIOS; SUPERSEDED")
    add_scope("FULLSCALE_RETRY2_ALL4_181", retry2_all4,
              "dataset has rows for all four scenarios in retry run 44465026637",
              "four scenario rows each carry n_seeds=5", "retry 44465026637; SHA 1d64ff0b74e90301109393bb1f575eb961a331ad",
              "docs/research/full_scale_20261118/retry_44465026637/DATASET_BEST.csv", "COMPLETE_IN_ALL_FOUR_SCENARIOS")
    add_scope("EXPANDED42_MAIN_PLANNED_188", main_ids,
              "planned main scope after 212 source records minus 24 same-origin exclusions",
              "per dataset ok=168 and failed=0; 168 is 42 seeds x four scenarios",
              "expanded 42-seed main; source SHA 56e293c7ddcaadc39d44d6e7522842c2b04b33e0",
              "report_data_interim_20261130/COMPLETENESS_main.csv", "PLANNED_SCOPE")
    add_scope("EXPANDED42_MAIN_COMPLETE_180", main_full,
              "subset of the 188 main plan with all 168 expected per-dataset records successful",
              "ok=168 and failed=0", "expanded 42-seed main; source SHA 56e293c7ddcaadc39d44d6e7522842c2b04b33e0",
              "report_data_interim_20261130/COMPLETENESS_main.csv", "COMPLETE")
    add_scope("PROTOCOL_PLANNED_186", protocol_ids,
              "dataset IDs in protocol runner status snapshot; includes 7 deferred IDs",
              "168 expected model results per dataset; OK=168 and NOT_DECIDED=0",
              f"#4 protocol; code SHA {RUN_PROTOCOL_SHA}; status snapshot from audit_20261130",
              "audit_20261130/raw/status_by_dataset_protocol.csv", "PLANNED_SCOPE")
    add_scope("P602020_PLANNED_186", p60_ids,
              "dataset IDs in 60/20/20 runner status snapshot; same 186 IDs as protocol scope",
              "168 expected model results per dataset; OK=168 and NOT_DECIDED=0",
              f"60/20/20 active run; code SHA {RUN_P602020_SHA}; status snapshot from audit_20261130",
              "audit_20261130/raw/status_by_dataset_p60.csv", "PLANNED_SCOPE; RUNNING")
    add_scope("PROTOCOL_RESULTS_184", set(protocol_complete_rows),
              "dataset IDs with any row in protocol completeness export",
              "per dataset ok=168 and failed=0 for complete; partial rows remain partial",
              f"#4 protocol results; runner code SHA {RUN_PROTOCOL_SHA}",
              "report_data_interim_20261130/COMPLETENESS_protocol.csv", "RESULT_ROWS_PRESENT")
    add_scope("PROTOCOL_COMPLETE_181", protocol_full,
              "subset of 186 planned protocol IDs with all 168 expected records successful",
              "ok=168 and failed=0", f"#4 protocol results; runner code SHA {RUN_PROTOCOL_SHA}",
              "report_data_interim_20261130/COMPLETENESS_protocol.csv", "COMPLETE")

    main_status_map = {}
    for dataset, row in main_complete_rows.items():
        if int(row["ok"]) == 168 and int(row["failed"]) == 0:
            main_status_map[dataset] = "COMPLETE"
        else:
            main_status_map[dataset] = f"PARTIAL ok={row['ok']} failed={row['failed']}"
    protocol_status_map = {}
    for dataset, row in protocol_plan.items():
        ok, pending = int(row["OK"]), int(row["NOT_DECIDED"])
        protocol_status_map[dataset] = "COMPLETE" if ok == 168 and pending == 0 else f"IN_PROGRESS OK={ok} NOT_DECIDED={pending}"
    p60_status_map = {}
    for dataset, row in p60_plan.items():
        ok, pending = int(row["OK"]), int(row["NOT_DECIDED"])
        p60_status_map[dataset] = "COMPLETE" if ok == 168 and pending == 0 else f"IN_PROGRESS OK={ok} NOT_DECIDED={pending}"

    output: list[dict[str, Any]] = []
    for scope_id, ids, criteria, completion, version, artifact, status_mode in scopes:
        for dataset in sorted(ids):
            if scope_id.startswith("EXPANDED42_MAIN"):
                current_status = main_status_map.get(dataset, "STATUS_NOT_RECORDED")
            elif scope_id == "PROTOCOL_PLANNED_186":
                current_status = protocol_status_map.get(dataset, "STATUS_NOT_RECORDED")
            elif scope_id == "P602020_PLANNED_186":
                current_status = p60_status_map.get(dataset, "STATUS_NOT_RECORDED")
            elif scope_id == "PROTOCOL_RESULTS_184":
                r = protocol_complete_rows[dataset]
                current_status = "COMPLETE" if int(r["ok"]) == 168 and int(r["failed"]) == 0 else f"PARTIAL ok={r['ok']} failed={r['failed']}"
            elif scope_id == "PROTOCOL_COMPLETE_181":
                current_status = "COMPLETE"
            else:
                current_status = status_mode
            output.append({
                "Scope_ID": scope_id,
                "Reported_Count": len(ids),
                "Dataset_ID": dataset,
                "Inclusion_Criteria": criteria,
                "Completion_Criterion": completion,
                "Dataset_Status": current_status,
                "Result_Version": version,
                "Source_Artifact": artifact,
                "Analysis_Commit": ANALYSIS_SHA,
                "Notes": "Counts with the same numeral refer to different dataset ID sets/versions unless the set-diff file proves otherwise.",
            })

    comparisons = [
        ("FULLSCALE_BASE_ALL4_179", base_all4, "FULLSCALE_RETRY2_ALL4_181", retry2_all4),
        ("EXPANDED42_MAIN_COMPLETE_180", main_full, "PROTOCOL_COMPLETE_181", protocol_full),
        ("FULLSCALE_RETRY2_ALL4_181", retry2_all4, "PROTOCOL_COMPLETE_181", protocol_full),
        ("EXPANDED42_MAIN_PLANNED_188", main_ids, "PROTOCOL_PLANNED_186", protocol_ids),
        ("PROTOCOL_PLANNED_186", protocol_ids, "PROTOCOL_RESULTS_184", set(protocol_complete_rows)),
        ("FULLSCALE_BASE_FED_IID_180", base_sets["FED_IID"], "EXPANDED42_MAIN_COMPLETE_180", main_full),
    ]
    diff_rows = []
    for a_name, a_set, b_name, b_set in comparisons:
        diff_rows.append({
            "Left_Scope": a_name,
            "Right_Scope": b_name,
            "Left_Count": len(a_set),
            "Right_Count": len(b_set),
            "Overlap_Count": len(a_set & b_set),
            "Left_Only_IDs": ";".join(sorted(a_set - b_set)),
            "Right_Only_IDs": ";".join(sorted(b_set - a_set)),
            "Rationale_For_Differences": "No omission/exclusion rationale is asserted unless an artifact explicitly records it.",
        })
    if protocol_ids != p60_ids:
        diff_rows.append({"Left_Scope": "PROTOCOL_PLANNED_186", "Right_Scope": "P602020_PLANNED_186",
                          "Left_Count": len(protocol_ids), "Right_Count": len(p60_ids), "Overlap_Count": len(protocol_ids & p60_ids),
                          "Left_Only_IDs": ";".join(sorted(protocol_ids-p60_ids)), "Right_Only_IDs": ";".join(sorted(p60_ids-protocol_ids)),
                          "Rationale_For_Differences": "Status snapshots have different scope IDs; inspect exact listed sets."})
    else:
        diff_rows.append({"Left_Scope": "PROTOCOL_PLANNED_186", "Right_Scope": "P602020_PLANNED_186",
                          "Left_Count": len(protocol_ids), "Right_Count": len(p60_ids), "Overlap_Count": len(protocol_ids),
                          "Left_Only_IDs": "", "Right_Only_IDs": "", "Rationale_For_Differences": "Exact same dataset ID set in archived status snapshots."})

    write_csv(OUT / "DATASET_SCOPE_RECONCILIATION.csv", output)
    write_csv(OUT / "DATASET_SCOPE_SET_DIFFS.csv", diff_rows)
    return output, diff_rows


def build_running_audit() -> list[dict[str, Any]]:
    rows = [
        {
            "Run": "#4 protocol_compare_20261128",
            "Repository": "/home/user/lem2_protocol",
            "Orchestrator_PID_At_Audit": "1839",
            "Runner": "experiments.protocol_compare_20261128.run",
            "Code_Commit": RUN_PROTOCOL_SHA,
            "Working_Tree": "CLEAN_AT_AUDIT",
            "Default_Class_Implementation": "LEGACY: centralized idxmax cast to str; client counts cast to str then Counter.most_common(1), insertion-order ties",
            "Fix_272c94a_In_Ancestry": "NO",
            "Result_Mixing_Risk": "NO CROSS-VERSION MIXING FOUND: runner maps to this clean repo/commit at audit; no source switch evidence",
            "Status": "ACTIVE_AT_AUDIT",
            "Source_Commit": ANALYSIS_SHA,
            "Audit_Time_UTC": NOW,
        },
        {
            "Run": "60/20/20 protocol_602020_20261130",
            "Repository": "/home/user/lem2_p602020",
            "Orchestrator_PID_At_Audit": "80190",
            "Runner": "experiments.protocol_602020_20261130.run -> shared protocol_compare scoring",
            "Code_Commit": RUN_P602020_SHA,
            "Working_Tree": "CLEAN_AT_AUDIT",
            "Default_Class_Implementation": "LEGACY: centralized idxmax cast to str; client counts cast to str then Counter.most_common(1), insertion-order ties",
            "Fix_272c94a_In_Ancestry": "NO",
            "Result_Mixing_Risk": "NO CROSS-VERSION MIXING FOUND: runner maps to this clean repo/commit at audit; no source switch evidence",
            "Status": "ACTIVE_AT_AUDIT",
            "Source_Commit": ANALYSIS_SHA,
            "Audit_Time_UTC": NOW,
        },
    ]
    write_csv(OUT / "RUNNING_EXPERIMENT_VERSION_AUDIT.csv", rows)
    return rows


def write_readme_and_manifest(paths: list[Path], metadata: dict[str, Any]) -> None:
    readme = f"""# Low-cost research continuation addendum

Generated {NOW} UTC from already materialized artifacts. No model training was started and no checkpoint was read for mutation.

## Provenance

- Preserved repository HEAD: `{ANALYSIS_SHA}`.
- Default-class fix commit under review: `{FIX_SHA}`.
- Historical full-scale source reported by the completed result package: `{REPLAY_SHA}`.
- Live #4 source: `{RUN_PROTOCOL_SHA}`; live 60/20/20 source: `{RUN_P602020_SHA}`.
- The replay contains {metadata['replay']['replay_rows']:,} unique rows. All compound keys matched the 42-seed completed result; accuracy, coverage, and conflict metrics had {metadata['replay']['accuracy_mismatches']}, {metadata['replay']['coverage_mismatches']}, and {metadata['replay']['conflict_mismatches']} mismatches respectively.

## Files

- `DEFAULT_CLASS_IMPACT_ANALYSIS.csv`: historical per-model predictions metrics with post-fix outputs explicitly `NOT_RECOMPUTED` because defaults and row predictions were not stored.
- `DEFAULT_CLASS_PAIRED_GAP.csv`: pre-fix paired Fed IID minus Centralized Accuracy by variant and policy; no post-fix gap is claimed.
- `FALLBACK_SOURCE_SENSITIVITY_PILOT.csv`: existing RIPPER native-default versus shared-majority control. It changes fallback source, not the deterministic tie-breaking patch.
- `RUNNING_EXPERIMENT_VERSION_AUDIT.csv`: source commit and default-class code path for live runs.
- `DATASET_SCOPE_RECONCILIATION.csv` and `DATASET_SCOPE_SET_DIFFS.csv`: ID-level scope crosswalk and exact ID set differences.
- `CONFLICT_DECOMPOSITION_RECONCILED.csv` and `_SUMMARY.csv`: per-model and grouped mean/pooled decomposition, retaining scenario/policy/variant.
- `FEATURE_SCALING_WINE_BREAST_CANCER.csv`: all existing Wine and Breast Cancer seed-level F6/F12/F13/F30 rows, with no STD or cross-seed inference.
- `CURRENT_RESOURCE_SNAPSHOT.csv`: read-only active-run and capacity snapshot; new fits remain deferred while workers are active.
- `LITERATURE_MATRIX_ADDENDUM.md`: additional primary-source evidence for reducts, rule coverage/overlap, and federated rule learning.
- `TEACHER_REPORT_ADDENDUM.html`: offline-only report draft. It is not published.
- `LOW_COST_CONTINUATION_REPORT.md`: results, limits, and resource needs.
- `ADDENDUM_EVIDENCE_MANIFEST.csv`: hashes for this addendum's outputs.

The B04 deterministic tie fix may affect predictions when training majority counts tie. The numeric-label type change does not by itself imply an Accuracy shift in the FedRS scoring path: the existing implementation stringifies the default in `fedrs.predict.build_context`, and protocol scoring stringifies truth labels. The generic roughset evaluator may behave differently for native numeric labels. Neither effect can be quantified for the historical 83-dataset replay without training labels/class counts and row-level predictions/candidate scores.
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")

    sources = [
        SPRINT / "raw/prior_replay/CONFLICT_DIAGNOSTICS_PER_MODEL.csv.gz",
        EXPANDED / "report_data_interim_20261130/MODEL_RESULTS_main_complete.csv.gz",
        SPRINT / "raw/ripper_default_pilot/ALL_ROWS.csv",
        SPRINT / "FEATURE_SCALING_RESULTS_PER_SEED.csv",
        SPRINT / "FEATURE_BUDGET_PAIR_AUDIT.csv",
        SPRINT / "LOCAL_GLOBAL_POS_ANALYSIS.csv",
        SPRINT / "CORRECTNESS_TEST_REPORT.md",
        EXPANDED / "audit_20261130/raw/status_by_dataset_main.csv",
        EXPANDED / "audit_20261130/raw/status_by_dataset_protocol.csv",
        EXPANDED / "audit_20261130/raw/status_by_dataset_p60.csv",
        EXPANDED / "report_data_interim_20261130/COMPLETENESS_main.csv",
        EXPANDED / "report_data_interim_20261130/COMPLETENESS_protocol.csv",
        ROOT / "docs/research/full_scale_20261118/DATASET_BEST.csv",
        ROOT / "docs/research/full_scale_20261118/retry_44458946036/DATASET_BEST.csv",
        ROOT / "docs/research/full_scale_20261118/retry_44465026637/DATASET_BEST.csv",
    ]
    evidence = [(p, "REUSED_SOURCE_EVIDENCE") for p in sources]
    evidence.extend((p, "ADDITIVE_ANALYSIS_OR_REPORT") for p in paths)
    evidence.append((SPRINT / "WEEKLY_RESEARCH_REPORT.md", "UPDATED_PARENT_REPORT"))
    entries = []
    seen: set[Path] = set()
    for path, source_type in sorted(evidence, key=lambda item: str(item[0])):
        if path.name == "ADDENDUM_EVIDENCE_MANIFEST.csv" or path in seen or not path.is_file():
            continue
        seen.add(path)
        data = path.read_bytes()
        try:
            path_text = str(path.relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            path_text = str(path)
        entries.append({
            "Path": path_text,
            "SHA256": hashlib.sha256(data).hexdigest(),
            "Bytes": len(data),
            "Source_Type": source_type,
            "Analysis_Commit": ANALYSIS_SHA,
            "Historical_Result_Commit": REPLAY_SHA if path.name in {"CONFLICT_DIAGNOSTICS_PER_MODEL.csv.gz", "MODEL_RESULTS_main_complete.csv.gz"} else "MULTIPLE_OR_NOT_APPLICABLE",
            "Fix_Commit": FIX_SHA,
        })
    write_csv(OUT / "ADDENDUM_EVIDENCE_MANIFEST.csv", entries)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    joined, conflict_summary, replay_meta = build_replay_outputs()
    fallback = build_fallback_source_pilot()
    feature = build_feature_export()
    scopes, diffs = build_dataset_scope()
    running = build_running_audit()
    metadata = {
        "analysis_commit": ANALYSIS_SHA,
        "fix_commit": FIX_SHA,
        "replay_source_commit": REPLAY_SHA,
        "replay": replay_meta["parity"],
        "conflict_summary_rows": len(conflict_summary),
        "fallback_sensitivity_rows": len(fallback),
        "feature_export_rows": len(feature),
        "dataset_scope_membership_rows": len(scopes),
        "dataset_scope_comparisons": len(diffs),
        "running_versions": [r["Code_Commit"] for r in running],
    }
    (OUT / "ADDENDUM_METADATA.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    write_readme_and_manifest(list(OUT.glob("*")), metadata)
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
