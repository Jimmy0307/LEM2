from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "runs"
ACTIVE_MANIFEST: dict[str, Any] | None = None
TARGET = "target"
SEED = 38
MAX_EXACT_FEATURES = 16
ALGORITHM_COMMIT = "272c94aaa721111ac0bec0918f5bf2ca45c7ec3e"
OLD_COMMIT = "21ce17d5f35b69c0d99262d41276892a32d66d89"
FOUR_COMMIT = "d24d1cc6b23106b7218c1516352e9639dc2c05a5"
POLICIES = ("FIRST_MATCH", "SIMPLE_VOTING", "STANDARD_VOTING", "GLOBAL_STRENGTH", "POPULATION_STANDARD", "POPULATION_GLOBAL")
DATASETS = {
    "Iris": ("research_sprint_20261130/raw/ripper_default_pilot/datasets/iris.csv", ["f1", "f2", "f3", "f4"]),
    "Wine": ("research_sprint_20261130/raw/high_feature_pilot/datasets/wine13.csv", [f"f{i}" for i in range(1, 14)]),
    "Breast Cancer": ("research_sprint_20261130/raw/high_feature_pilot/datasets/cancer30.csv", [f"f{i}" for i in range(1, 31)]),
}

sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd
from fedrs.experiment import nested_split
from fedrs.partition import original_partition
from roughset.core import Rule
from roughset.evaluation import (
    classification_accuracy,
    fit_rule_support_sets,
    fit_rule_weights,
    majority_class,
    majority_class_from_clients,
    matching_rules,
    predict_table,
)
from roughset.pipeline import build_rule_system
from roughset.preprocessing import apply_preprocessor, fit_shared_preprocessor


def require(condition: Any, message: str) -> None:
    if not bool(condition):
        raise RuntimeError(message)

def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def analysis_commit() -> str:
    return os.environ.get("LEM2_ANALYSIS_CODE_COMMIT", "NOT_SET")


def verify_driver_attestation() -> dict[str, str]:
    driver = Path(__file__).resolve()
    expected_commit = analysis_commit()
    expected_sha256 = os.environ.get("LEM2_ANALYSIS_DRIVER_SHA256", "")
    expected_blob = os.environ.get("LEM2_ANALYSIS_DRIVER_BLOB_OID", "")
    attestation_path_text = os.environ.get("LEM2_HOST_GIT_ATTESTATION_PATH", "")
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise RuntimeError("LEM2_ANALYSIS_CODE_COMMIT must be a full 40-character commit SHA.")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise RuntimeError("LEM2_ANALYSIS_DRIVER_SHA256 must be a 64-character SHA256.")
    if not re.fullmatch(r"[0-9a-f]{40}", expected_blob):
        raise RuntimeError("LEM2_ANALYSIS_DRIVER_BLOB_OID must be a full 40-character Git blob OID.")
    if not attestation_path_text:
        raise RuntimeError("Set LEM2_HOST_GIT_ATTESTATION_PATH to the host-side Git attestation JSON.")
    actual_sha256 = sha256_file(driver)
    driver_bytes = driver.read_bytes()
    actual_blob = hashlib.sha1(f"blob {len(driver_bytes)}\0".encode("ascii") + driver_bytes).hexdigest()
    if (actual_sha256, actual_blob) != (expected_sha256, expected_blob):
        raise RuntimeError("Analysis driver content/hash attestation mismatch; refusing to run.")
    attestation_path = Path(attestation_path_text).resolve()
    host_attestation = read_json(attestation_path)
    relative = driver.relative_to(ROOT).as_posix()
    if host_attestation.get("git_head") != expected_commit or host_attestation.get("git_branch") != "research/controlled-mechanisms-20261201":
        raise RuntimeError("Host Git attestation does not bind the expected analysis commit and branch.")
    if host_attestation.get("analysis_driver_path") != relative:
        raise RuntimeError("Host Git attestation driver path mismatch.")
    if host_attestation.get("analysis_driver_head_blob") != expected_blob or host_attestation.get("analysis_driver_worktree_blob") != expected_blob:
        raise RuntimeError("Host Git attestation does not show the committed driver blob equals the working file.")
    if host_attestation.get("analysis_driver_sha256") != actual_sha256:
        raise RuntimeError("Host Git attestation driver SHA256 mismatch.")
    if host_attestation.get("algorithm_source_commit") != ALGORITHM_COMMIT or host_attestation.get("algorithm_source_diff_quiet_exit_code") != 0:
        raise RuntimeError("Host Git attestation does not confirm unchanged algorithm sources at the fixed commit.")
    source_files = (
        "roughset/core.py", "roughset/evaluation.py", "roughset/federated.py", "roughset/pipeline.py",
        "roughset/preprocessing.py", "roughset/reduct.py", "roughset/splitting.py",
        "fedrs/partition.py", "fedrs/discretize.py", "fedrs/experiment.py", "fedrs/induce.py",
        "fedrs/predict.py", "fedrs/metrics.py",
    )
    attested_sources = host_attestation.get("algorithm_source_files", {})
    source_hashes = {relative_path: sha256_file(ROOT / relative_path) for relative_path in source_files}
    for relative_path in source_files:
        source_attestation = attested_sources.get(relative_path, {})
        if source_attestation.get("commit_blob") != source_attestation.get("worktree_blob") or source_attestation.get("sha256") != source_hashes[relative_path]:
            raise RuntimeError(f"Host Git algorithm-source attestation mismatch: {relative_path}")
    return {"commit": expected_commit, "sha256": actual_sha256, "git_blob_oid": actual_blob, "path": relative, "algorithm_source_commit": ALGORITHM_COMMIT, "algorithm_source_verification": "HOST_GIT_DIFF_AND_PER_FILE_BLOB_ATTESTATION", "algorithm_source_files_sha256": json.dumps(source_hashes, sort_keys=True), "host_git_attestation": json.dumps(host_attestation, sort_keys=True), "host_git_attestation_sha256": sha256_file(attestation_path), "host_git_attestation_source_path": str(attestation_path)}


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return sha256_bytes(encoded)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        atomic_write_bytes(path, b"")
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    from io import StringIO
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_bytes(path, buffer.getvalue().encode("utf-8"))


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def persist_progress_checkpoint(
    output: Path,
    manifest: dict[str, Any],
    execution_rows: list[dict[str, Any]],
    event: dict[str, Any],
) -> None:
    """Persist an append-only build journal and atomic progress snapshots."""
    model_events = [row for row in execution_rows if row.get("Phase") == "MODEL_BUILD"]
    manifest["new_training_started"] = any(row.get("Status") in {"STARTED", "COMPLETED", "FAILED"} for row in model_events)
    manifest["checkpoint_events"] = int(manifest.get("checkpoint_events", 0)) + 1
    record = {
        "checkpoint_sequence": manifest["checkpoint_events"],
        "checkpoint_utc": now_utc(),
        "run_id": manifest.get("run_id"),
        "run_status": manifest.get("status"),
        "execution_event_count": len(execution_rows),
        "model_build_event_count": len(model_events),
        "completed_build_count": sum(row.get("Status") == "COMPLETED" for row in model_events),
        "new_training_started": manifest["new_training_started"],
        **event,
    }
    checkpoint_path = output / "BUILD_CHECKPOINT.jsonl"
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    with checkpoint_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    log_path = output / "RESOURCE_EXECUTION_LOG.csv"
    fields = list(dict.fromkeys(key for row in execution_rows for key in row))
    from io import StringIO
    buffer = StringIO(newline="")
    if fields:
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(execution_rows)
    atomic_write_bytes(log_path, buffer.getvalue().encode("utf-8"))
    manifest["latest_checkpoint"] = record
    manifest_path = output / "RUN_MANIFEST.json"
    atomic_write_bytes(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False, default=str).encode("utf-8"))


def checkpoint_active_run(execution_rows: list[dict[str, Any]], event: dict[str, Any]) -> None:
    if ACTIVE_MANIFEST is not None:
        persist_progress_checkpoint(OUT, ACTIVE_MANIFEST, execution_rows, event)


def begin_output_finalization(manifest: dict[str, Any]) -> None:
    if manifest.get("status") != "FINALIZING":
        manifest["intended_terminal_status"] = manifest.get("status", "UNKNOWN")
        manifest["status"] = "FINALIZING"
    manifest["outputs_complete"] = False
    manifest["evidence_manifest_exclusions"] = ["RUN_MANIFEST.json", "EVIDENCE_MANIFEST.csv"]


def publish_terminal_manifest(output: Path, manifest: dict[str, Any]) -> None:
    terminal_status = manifest.get("intended_terminal_status")
    require(bool(terminal_status) and terminal_status != "FINALIZING", "terminal run status was not captured before output finalization")
    manifest["status"] = terminal_status
    manifest["outputs_complete"] = True
    manifest["finalized_utc"] = now_utc()
    atomic_write_bytes(output / "RUN_MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False, default=str).encode("utf-8"))


def old_majority_class(frame: pd.DataFrame, target: str) -> Any:
    """Exact pre-fix centralized helper at OLD_COMMIT."""
    return str(frame[target].value_counts().idxmax())


def old_majority_from_clients(clients: Mapping[str, pd.DataFrame], target: str) -> Any:
    """Exact pre-fix federated helper at OLD_COMMIT."""
    counts: Counter = Counter()
    for frame in clients.values():
        counts.update(frame[target].astype(str).value_counts().to_dict())
    if not counts:
        raise ValueError("No client labels available for default class.")
    return counts.most_common(1)[0][0]


def self_test() -> list[dict[str, Any]]:
    from roughset.evaluation import _resolve_vote

    checks: list[dict[str, Any]] = []
    tie = pd.DataFrame({"target": ["beta", "alpha"]})
    old_forward = old_majority_class(tie, "target")
    old_reverse = old_majority_class(tie.iloc[::-1], "target")
    fixed_forward = majority_class(tie, "target")
    fixed_reverse = majority_class(tie.iloc[::-1], "target")
    require(old_forward != old_reverse and fixed_forward == fixed_reverse == "alpha", "string tie row-order fixture failed")
    checks.append({"check": "STRING_TIE_ROW_ORDER", "status": "PASS", "old_forward": old_forward, "old_reverse": old_reverse, "fixed": fixed_forward})

    clients = OrderedDict((name, pd.DataFrame({"target": [label]})) for name, label in (("A", "beta"), ("B", "alpha")))
    old_ab = old_majority_from_clients(clients, "target")
    old_ba = old_majority_from_clients(OrderedDict(reversed(list(clients.items()))), "target")
    fixed_ab = majority_class_from_clients(clients, "target")
    fixed_ba = majority_class_from_clients(OrderedDict(reversed(list(clients.items()))), "target")
    require(old_ab != old_ba and fixed_ab == fixed_ba == "alpha", "string tie client-order fixture failed")
    checks.append({"check": "STRING_TIE_CLIENT_ORDER", "status": "PASS", "old_ab": old_ab, "old_ba": old_ba, "fixed": fixed_ab})

    numeric = pd.DataFrame({"x": ["a", "b", "c"], "target": [1, 1, 0]})
    old_num = old_majority_class(numeric, "target")
    fixed_num = majority_class(numeric, "target")
    no_rule_test = pd.DataFrame({"x": ["z"], "target": [1]})
    old_pred, _ = predict_table(no_rule_test, [], old_num, "FIRST_MATCH")
    fixed_pred, _ = predict_table(no_rule_test, [], fixed_num, "FIRST_MATCH")
    require(old_num == "1" and fixed_num == 1 and old_pred != fixed_pred, "numeric label type fixture failed")
    require(classification_accuracy(no_rule_test.target, old_pred) == 0.0, "legacy numeric fallback accuracy fixture failed")
    require(classification_accuracy(no_rule_test.target, fixed_pred) == 1.0, "fixed numeric fallback accuracy fixture failed")
    checks.append({"check": "NUMERIC_LABEL_NO_RULE_FALLBACK", "status": "PASS", "old_default": old_num, "fixed_default": fixed_num, "old_accuracy": 0.0, "fixed_accuracy": 1.0})

    untied = pd.DataFrame({"target": ["major", "major", "minor"]})
    require(old_majority_class(untied, "target") == majority_class(untied, "target") == "major", "no-tie control fixture failed")
    checks.append({"check": "NO_TIE_STRING_CONTROL", "status": "PASS", "default": "major"})

    mixed = pd.DataFrame({"target": [2, "10"]})
    rules = [Rule(conditions=(("x", "v"),), decision=2), Rule(conditions=(("x", "v"),), decision="10")]
    row = pd.Series({"x": "v"})
    old_mixed = old_majority_class(mixed, "target")
    fixed_mixed = majority_class(mixed, "target")
    old_conflict = _resolve_vote({2: 1.0, "10": 1.0}, old_mixed)
    fixed_conflict = _resolve_vote({2: 1.0, "10": 1.0}, fixed_mixed)
    require(old_mixed == "2" and fixed_mixed == 2 and old_conflict == "10" and fixed_conflict == 2, "mixed numeric conflict-tie fixture failed")
    checks.append({"check": "MIXED_NUMERIC_CONFLICT_TIE", "status": "PASS", "old_default": old_mixed, "fixed_default": fixed_mixed, "old_prediction": old_conflict, "fixed_prediction": fixed_conflict})
    return checks


def resource_snapshot() -> dict[str, Any]:
    mem: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, rest = line.split(":", 1)
            mem[key] = int(rest.strip().split()[0]) * 1024
    except (OSError, ValueError):
        pass
    try:
        loads = [float(x) for x in Path("/proc/loadavg").read_text().split()[:3]]
    except (OSError, ValueError):
        loads = []
    disk_free = shutil.disk_usage("/mnt/d").free if Path("/mnt/d").exists() else None
    ps_ok = False
    supervisors_602020: list[int] = []
    supervisors_four: list[int] = []
    workers_four: list[int] = []
    workers: list[int] | None = None
    try:
        ps = subprocess.run(["ps", "-eo", "pid=,ppid=,stat=,args="], check=True, capture_output=True, text=True)
        processes = []
        for line in ps.stdout.splitlines():
            parts = line.strip().split(None, 3)
            if len(parts) < 4:
                continue
            pid, ppid, stat, args = int(parts[0]), int(parts[1]), parts[2], parts[3]
            processes.append((pid, ppid, stat, args))
            if "orchestrate.py" in args and "--main /home/user/lem2_runs/protocol_602020_20261130" in args:
                supervisors_602020.append(pid)
            if "orchestrate.py" in args and "--main /home/user/lem2_runs/protocol_compare_20261128" in args:
                supervisors_four.append(pid)
        four_supervisor_set = set(supervisors_four)
        workers_four = [
            pid for pid, ppid, stat, args in processes
            if "experiments.protocol_compare_20261128.run" in args
            and stat[:1] in {"R", "S", "D"}
            and (not four_supervisor_set or ppid in four_supervisor_set)
            and pid != os.getpid()
        ]
        if supervisors_602020:
            workers = [pid for pid, ppid, stat, args in processes if ppid in supervisors_602020 and "experiments.protocol_602020_20261130.run" in args and stat[:1] in {"R", "S", "D"}]
        else:
            # If the supervisor exited but launched workers remain, count every matching live process conservatively.
            workers = [pid for pid, _, stat, args in processes if "experiments.protocol_602020_20261130.run" in args and stat[:1] in {"R", "S", "D"} and pid != os.getpid()]
        ps_ok = True
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {
        "observed_utc": now_utc(), "logical_cpu_count": os.cpu_count(),
        "load_avg_1m_5m_15m": loads,
        "memory_available_bytes": mem.get("MemAvailable"),
        "memory_available_gib": round(mem.get("MemAvailable", 0) / 1024**3, 3),
        "disk_d_free_bytes": disk_free,
        "disk_d_free_gib": round(disk_free / 1024**3, 3) if disk_free is not None else None,
        "active_602020_direct_workers": len(workers) if workers is not None else None,
        "active_602020_worker_pids": workers,
        "protocol_602020_supervisor_pids": supervisors_602020,
        "protocol_compare_supervisor_pids": supervisors_four, "protocol_compare_worker_pids": workers_four,
        "process_audit_ok": ps_ok,
        "self_pid": os.getpid(), "platform": platform.platform(),
    }


def gate(snapshot: dict[str, Any]) -> tuple[bool, str]:
    load1 = snapshot["load_avg_1m_5m_15m"][0] if snapshot["load_avg_1m_5m_15m"] else 999.0
    worker_count = snapshot.get("active_602020_direct_workers")
    checks = {
        "mem_available_ge_4gib": snapshot["memory_available_gib"] >= 4.0,
        "load_1m_le_8": load1 <= 8.0,
        "logical_cpus_ge_8": (snapshot["logical_cpu_count"] or 0) >= 8,
        "disk_d_free_ge_50gib": (snapshot["disk_d_free_gib"] or 0) >= 50.0,
        "existing_active_workers_le_3": worker_count is not None and worker_count <= 3,
        "process_audit_ok": snapshot.get("process_audit_ok") is True,
        "protocol_compare_supervisor_absent": len(snapshot.get("protocol_compare_supervisor_pids", [])) == 0,
        "protocol_compare_workers_absent": len(snapshot.get("protocol_compare_worker_pids", [])) == 0,
    }
    failed = [key for key, value in checks.items() if not value]
    return not failed, "PASS" if not failed else "READY_NOT_SCHEDULED:" + ";".join(failed)

def hash_ids(frame: pd.DataFrame) -> str:
    return stable_hash(sorted(int(x) for x in frame["__row_id__"].tolist()))


def partition_hash(clients: Mapping[str, pd.DataFrame]) -> str:
    pairs = sorted((int(row_id), str(client)) for client, frame in clients.items() for row_id in frame["__row_id__"].tolist())
    return stable_hash(pairs)


def pos_row_ids(frame: pd.DataFrame, attrs: Sequence[str], target: str) -> set[int]:
    if not attrs:
        if frame[target].nunique(dropna=False) == 1:
            return set(int(x) for x in frame["__row_id__"])
        return set()
    output: set[int] = set()
    for _, group in frame.groupby(list(attrs), dropna=False, sort=False):
        if group[target].nunique(dropna=False) == 1:
            output.update(int(x) for x in group["__row_id__"])
    return output


def rule_stats(rules: Sequence[Rule]) -> tuple[int, float]:
    return len(rules), float(np.mean([len(rule.conditions) for rule in rules])) if rules else 0.0


def metric_bundle(test: pd.DataFrame, rules: Sequence[Rule], default: Any, weights: Mapping[Any, float], supports: Mapping[Any, Any], classes: Mapping[str, int], policy: str) -> dict[str, Any]:
    preds, matched = predict_table(test, rules, default, prediction_policy=policy, rule_weights=weights, rule_support_sets=supports, class_sizes=classes)
    truth = test[TARGET].to_numpy(dtype=object)
    pred = np.asarray(preds, dtype=object)
    correct = truth == pred
    covered_flags = np.asarray([bool(items) for items in matched], dtype=bool)
    decisions: list[set[str]] = [set(str(rule.decision) for rule in items) for items in matched]
    conflict_flags = np.asarray([len(decision_set) > 1 for decision_set in decisions], dtype=bool)
    candidate_flags = np.asarray([str(actual) in decision_set for actual, decision_set in zip(truth, decisions)], dtype=bool)
    n = len(test)
    covered = int(covered_flags.sum())
    conflict = int(conflict_flags.sum())
    covered_correct = int(np.sum(correct & covered_flags))
    fallback_correct = int(np.sum(correct & ~covered_flags))
    conflict_correct = int(np.sum(correct & conflict_flags))
    single_correct = int(np.sum(correct & covered_flags & ~conflict_flags))
    require(covered_correct + fallback_correct == int(correct.sum()), "overall accuracy contribution identity failed")
    require(conflict_correct + single_correct == covered_correct, "covered accuracy contribution identity failed")
    return {
        "test_count": n, "correct_count": int(correct.sum()),
        "accuracy_pct": 100 * float(correct.mean()) if n else float("nan"),
        "covered_count": covered, "no_rule_count": n - covered,
        "coverage_pct": 100 * covered / n if n else float("nan"),
        "no_rule_rate_pct": 100 * (n - covered) / n if n else float("nan"),
        "covered_correct_count": covered_correct,
        "covered_contribution_pp": 100 * covered_correct / n if n else float("nan"),
        "no_rule_correct_count": fallback_correct,
        "default_contribution_pp": 100 * fallback_correct / n if n else float("nan"),
        "conflict_count": conflict,
        "overall_conflict_pct": 100 * conflict / n if n else float("nan"),
        "conditional_conflict_pct": 100 * conflict / covered if covered else "NOT_APPLICABLE",
        "conflict_correct_count": conflict_correct,
        "conflict_contribution_pp": 100 * conflict_correct / n if n else float("nan"),
        "single_decision_correct_count": single_correct,
        "single_decision_contribution_pp": 100 * single_correct / n if n else float("nan"),
        "candidate_covered_count": int(candidate_flags.sum()),
        "candidate_coverage_pct": 100 * float(candidate_flags.mean()) if n else float("nan"),
    }


def model_parts(artifact: Any, scenario: str) -> tuple[Sequence[Rule], Any, Mapping[Any, float], Mapping[Any, Any], Mapping[str, int]]:
    if scenario == "CENTRALIZED":
        return artifact.central_rules, artifact.central_default_class, artifact.central_rule_weights, artifact.central_rule_support_sets, artifact.central_class_sizes
    return artifact.global_rules, artifact.default_class, artifact.global_rule_weights, artifact.global_rule_support_sets, artifact.global_class_sizes


def case_setup(dataset: str) -> dict[str, Any]:
    path_rel, features = DATASETS[dataset]
    source = ROOT / path_rel
    raw = pd.read_csv(source)
    raw = raw[[*features, TARGET]].copy()
    dev, val, test = nested_split(raw, TARGET, SEED)
    split_id_sets = [set(int(x) for x in frame["__row_id__"]) for frame in (dev, val, test)]
    require(all(not (left & right) for left, right in itertools.combinations(split_id_sets, 2)), f"{dataset} nested split contains overlapping row IDs")
    require(set().union(*split_id_sets) == set(range(len(raw))), f"{dataset} nested split loses or invents source row IDs")
    clients_raw = original_partition(dev, TARGET, 3, SEED, "IID")
    pooled = pd.concat(list(clients_raw.values()), ignore_index=True).sort_values("__row_id__", kind="stable").reset_index(drop=True)
    dev_sorted = dev.sort_values("__row_id__", kind="stable").reset_index(drop=True)
    require(dev_sorted["__row_id__"].tolist() == pooled["__row_id__"].tolist(), "IID recombination does not restore development row IDs")
    require(len(set().union(*(set(int(x) for x in frame["__row_id__"]) for frame in clients_raw.values()))) == len(dev), "client union does not match development rows")
    require(sum(len(frame) for frame in clients_raw.values()) == len(dev), "client partition count is not conserved")
    prep = fit_shared_preprocessor(clients_raw, features, TARGET, features, [], n_bins=3)
    cutpoints = {feature: [float(x) for x in np.asarray(edges, dtype=float)] for feature, edges in prep["bin_edges"].items()}
    cutpoint_hash = stable_hash(cutpoints)
    train = apply_preprocessor(dev_sorted, prep, TARGET)
    test_bin = apply_preprocessor(test, prep, TARGET)
    clients = {name: apply_preprocessor(frame, prep, TARGET) for name, frame in clients_raw.items()}
    require(all(len(prep["bin_edges"][feature]) == 4 for feature in features if feature in prep["continuous_columns"]), "equal-width-3 cutpoint audit failed")
    return {
        "dataset": dataset, "source": source, "source_sha256": sha256_file(source),
        "features": features, "feature_columns": prep["condition_columns"], "prep": prep, "cutpoints": cutpoints, "cutpoint_hash": cutpoint_hash,
        "train": train, "test": test_bin, "clients": clients, "clients_raw": clients_raw,
        "dev": dev_sorted, "val": val, "train_hash": hash_ids(train),
        "test_hash": hash_ids(test_bin), "partition_hash": partition_hash(clients),
        "split_hash": stable_hash({"dev": sorted(int(x) for x in train["__row_id__"]), "val": sorted(int(x) for x in val["__row_id__"]), "test": sorted(int(x) for x in test_bin["__row_id__"])}),
    }


def system_descriptor(setup: dict[str, Any], artifact: Any, scenario: str, reduct_mode: str, reduct_size: Any, reduct_overlap: Any, policy: str = "STANDARD_VOTING") -> dict[str, Any]:
    rules, default, weights, supports, classes = model_parts(artifact, scenario)
    result = metric_bundle(setup["test"], rules, default, weights, supports, classes, policy)
    rule_count, mean_length = rule_stats(rules)
    return {
        "Dataset": setup["dataset"], "Dataset_Source_Key": setup["source"].name,
        "Source_Data_SHA256": setup["source_sha256"],
        "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": scenario,
        "Algorithm": "LEM2", "Feature_Set": ";".join(setup["features"]),
        "Feature_Count": len(setup["features"]), "Feature_Mode": "ALL_FEATURES" if reduct_mode == "R0_ALL_FEATURES" else "EXACT_REDUCT", "Discretization_Method": "EQUAL_WIDTH_3_TRAIN_ONLY", "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "Reduct_Mode": reduct_mode,
        "Policy": policy, "Variant": "A_ALL_RULES", "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
        "Rows_Train": len(setup["train"]), "Rows_Test": len(setup["test"]),
        "Train_Row_Hash": setup["train_hash"], "Test_Row_Hash": setup["test_hash"],
        "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Method": "EQUAL_WIDTH_3_TRAIN_ONLY", "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"],
        "Rule_Count": rule_count, "Mean_Rule_Length": mean_length,
        "Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES" if reduct_mode == "R0_ALL_FEATURES" else reduct_size,
        "Reduct_Overlap_vs_Central": "NOT_APPLICABLE_ALL_FEATURES" if reduct_mode == "R0_ALL_FEATURES" else reduct_overlap,
        "Default_Class": repr(default), "Status": "COMPLETED", **result,
    }


def feature_usage_fields(
    candidate_attributes: Sequence[str],
    global_attributes: Sequence[str],
    local_attributes: Mapping[str, Sequence[str]],
    scenario: str,
    reduct_mode: str,
) -> dict[str, Any]:
    """Keep the original candidate space distinct from attributes used by a model."""
    candidate = tuple(candidate_attributes)
    global_used = tuple(global_attributes)
    mode = str(reduct_mode)
    if mode == "R2_LOCAL_EXACT_REDUCT" and scenario == "FED_IID":
        used_set = "CLIENT_SPECIFIC_LOCAL_REDUCTS"
        used_count = float(np.mean([len(values) for values in local_attributes.values()])) if local_attributes else 0.0
        used_semantics = "MEAN_PER_CLIENT_REDUCT_SIZE"
        used_attributes: Any = {name: list(local_attributes[name]) for name in sorted(local_attributes)}
    elif mode == "R0_ALL_FEATURES":
        used_set = ";".join(candidate)
        used_count = len(candidate)
        used_semantics = "EXACT_USED_ATTRIBUTE_COUNT"
        used_attributes = list(candidate)
    else:
        used_set = ";".join(global_used)
        used_count = len(global_used)
        used_semantics = "EXACT_USED_ATTRIBUTE_COUNT"
        used_attributes = list(global_used)
    return {
        "Feature_Set": ";".join(candidate),
        "Feature_Count": len(candidate),
        "Candidate_Feature_Set": ";".join(candidate),
        "Candidate_Feature_Count": len(candidate),
        "Feature_Count_Semantics": "CANDIDATE_SPACE_COUNT",
        "Used_Feature_Set": used_set,
        "Used_Feature_Count": used_count,
        "Used_Feature_Count_Semantics": used_semantics,
        "Used_Feature_Attributes_JSON": json.dumps(used_attributes, ensure_ascii=False, sort_keys=True),
    }


def feature_candidate_fields(candidate_attributes: Sequence[str], used_status: str = "NOT_AVAILABLE_NOT_RUN") -> dict[str, Any]:
    candidate = tuple(candidate_attributes)
    return {
        "Feature_Set": ";".join(candidate),
        "Feature_Count": len(candidate),
        "Candidate_Feature_Set": ";".join(candidate),
        "Candidate_Feature_Count": len(candidate),
        "Feature_Count_Semantics": "CANDIDATE_SPACE_COUNT",
        "Used_Feature_Set": used_status,
        "Used_Feature_Count": "NOT_APPLICABLE",
        "Used_Feature_Count_Semantics": "NOT_RUN",
        "Used_Feature_Attributes_JSON": used_status,
    }


def r1_dependency_rows(setup: dict[str, Any], status: str) -> list[dict[str, Any]]:
    candidate = tuple(setup["features"])
    rows = []
    for scenario in ("CENTRALIZED", "FED_IID"):
        rows.append({
            "Dataset": setup["dataset"], "Seed": SEED, "Protocol": "NESTED_64_16_20",
            "Scenario": scenario, "Algorithm": "LEM2",
            **feature_candidate_fields(candidate, "NOT_AVAILABLE_DEPENDENCY_R2"),
            "Feature_Mode": "EXACT_REDUCT", "Reduct_Mode": "R1_SHARED_GLOBAL_REDUCT_CONTROL",
            "Policy": "STANDARD_VOTING", "Variant": "A_ALL_RULES", "Commit_SHA": ALGORITHM_COMMIT,
            "Analysis_Code_Commit": analysis_commit(), "Train_Row_Hash": setup["train_hash"],
            "Test_Row_Hash": setup["test_hash"], "Split_Row_Hash": setup["split_hash"],
            "Client_Partition_Hash": setup["partition_hash"], "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"],
            "R1_Uses_Global_Information": True, "R1_Privacy_Claim": "NONE_RESEARCH_CONTROL_ONLY",
            "Status": status,
        })
    return rows


def make_pos_rows(setup: dict[str, Any], mode: str, global_attrs: Sequence[str], local_attrs: Mapping[str, Sequence[str]]) -> list[dict[str, Any]]:
    train = setup["train"]
    global_ids = pos_row_ids(train, global_attrs, TARGET)
    local_sets = {name: pos_row_ids(frame, local_attrs[name], TARGET) for name, frame in setup["clients"].items()}
    local_union = set().union(*local_sets.values()) if local_sets else set()
    same_basis = all(tuple(global_attrs) == tuple(local_attrs[name]) for name in local_sets)
    subset = global_ids <= local_union if same_basis else None
    local_only = local_union - global_ids if same_basis else None
    boundary_to_local = (local_union & (set(int(x) for x in train["__row_id__"]) - global_ids)) if same_basis else None
    if same_basis:
        require(subset is True, "fixed-B global positive region is not a subset of the local union")
        require(len(local_only) == len(boundary_to_local), "fixed-B boundary-to-local transition count mismatch")
    rows = [{
        "Dataset": setup["dataset"], "Seed": SEED, "Protocol": "NESTED_64_16_20",
        "POS_Mode": mode, "Feature_Basis_Same": same_basis,
        "Global_POS_Count": len(global_ids), "Global_POS_Fraction": len(global_ids) / len(train),
        "Pooled_Local_POS_Count": sum(len(values) for values in local_sets.values()),
        "Pooled_Local_POS_Fraction": sum(len(values) for values in local_sets.values()) / len(train),
        "Local_POS_Union_Count": len(local_union), "Global_POS_Subset_Local_POS_Union": subset,
        "Local_Only_Positive_Count": len(local_only) if local_only is not None else "NOT_COMPARABLE_DIFFERENT_B",
        "Global_Boundary_to_Local_Positive_Count": len(boundary_to_local) if boundary_to_local is not None else "NOT_COMPARABLE_DIFFERENT_B",
        "Global_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES" if mode == "R0_ALL_FEATURES" else len(global_attrs),
        "POS_Attribute_Basis_Size": len(global_attrs), "Global_Attributes": ";".join(global_attrs),
        "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Method": "EQUAL_WIDTH_3_TRAIN_ONLY", "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"],
        "Client_ID": "", "Local_POS_Count": "", "Local_POS_Fraction": "",
        "POS_Relation_Status": "VERIFIED_SAME_B" if same_basis else "DESCRIPTIVE_ONLY_DIFFERENT_B",
        "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
    }]
    for name, values in local_sets.items():
        rows.append({
            "Dataset": setup["dataset"], "Seed": SEED, "Protocol": "NESTED_64_16_20",
            "POS_Mode": f"{mode}_LOCAL_{name}", "Feature_Basis_Same": same_basis,
            "Global_POS_Count": "", "Global_POS_Fraction": "",
            "Pooled_Local_POS_Count": "", "Pooled_Local_POS_Fraction": "", "Client_ID": name, "Local_POS_Count": len(values), "Local_POS_Fraction": len(values) / len(setup["clients"][name]),
            "Local_POS_Union_Count": "", "Global_POS_Subset_Local_POS_Union": "NOT_TESTED",
            "Local_Only_Positive_Count": "NOT_COMPARABLE_DIFFERENT_B",
            "Global_Boundary_to_Local_Positive_Count": "NOT_COMPARABLE_DIFFERENT_B",
            "Global_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES" if mode == "R0_ALL_FEATURES" else len(global_attrs),
            "Local_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES" if mode == "R0_ALL_FEATURES" else len(local_attrs[name]),
            "POS_Attribute_Basis_Size": len(local_attrs[name]), "Global_Attributes": ";".join(local_attrs[name]),
            "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Method": "EQUAL_WIDTH_3_TRAIN_ONLY", "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"],
            "POS_Relation_Status": "LOCAL_POS_ONLY", "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
        })
    return rows


def paired_default_rows(setup: dict[str, Any], artifact: Any, scenario: str) -> list[dict[str, Any]]:
    rules, _, weights, supports, classes = model_parts(artifact, scenario)
    original_train = setup["train"]
    original_clients = setup["clients"]
    default_pairs: list[tuple[str, Any, Any]] = []
    cases: list[tuple[str, Any]] = []
    if scenario == "CENTRALIZED":
        cases.append(("ROW_ORDER_FORWARD", original_train))
        cases.append(("ROW_ORDER_REVERSED", original_train.iloc[::-1].reset_index(drop=True)))
        default_pairs = [(name, old_majority_class(frame, TARGET), majority_class(frame, TARGET)) for name, frame in cases]
    else:
        for order in itertools.permutations(list(original_clients.keys())):
            ordered_clients = OrderedDict((name, original_clients[name]) for name in order)
            order_name = "CLIENT_ORDER_" + ">".join(order)
            old = old_majority_from_clients(ordered_clients, TARGET)
            fixed = majority_class_from_clients(ordered_clients, TARGET)
            default_pairs.append((order_name, old, fixed))
        reversed_clients = OrderedDict((name, frame.iloc[::-1].reset_index(drop=True)) for name, frame in original_clients.items())
        default_pairs.append(("ROW_ORDER_REVERSED_WITHIN_CLIENT", old_majority_from_clients(reversed_clients, TARGET), majority_class_from_clients(reversed_clients, TARGET)))
    rule_order_hash = stable_hash([(tuple(rule.conditions), repr(rule.decision)) for rule in rules])
    rule_set_hash = stable_hash(sorted((tuple(rule.conditions), repr(rule.decision)) for rule in rules))
    support_hash = stable_hash(sorted((repr(key), sorted(repr(value) for value in values)) for key, values in supports.items()))
    weight_hash = stable_hash(sorted((repr(key), float(value)) for key, value in weights.items()))
    class_counts_json = json.dumps({str(key): int(value) for key, value in original_train[TARGET].value_counts().to_dict().items()}, sort_keys=True)
    rows = []
    y = setup["test"][TARGET].to_numpy(dtype=object)
    matched_all = [matching_rules(row, rules) for _, row in setup["test"].iterrows()]
    no_rule_mask = np.asarray([not items for items in matched_all], dtype=bool)
    conflict_mask = np.asarray([len({str(rule.decision) for rule in items}) > 1 for items in matched_all], dtype=bool)
    for order_name, old_default, fixed_default in default_pairs:
        for policy in POLICIES:
            old_pred, _ = predict_table(setup["test"], rules, old_default, policy, weights, supports, classes)
            fixed_pred, _ = predict_table(setup["test"], rules, fixed_default, policy, weights, supports, classes)
            old_array = np.asarray(old_pred, dtype=object)
            fixed_array = np.asarray(fixed_pred, dtype=object)
            changed = old_array != fixed_array
            old_acc = classification_accuracy(y, old_pred)
            fixed_acc = classification_accuracy(y, fixed_pred)
            rows.append({
                "Dataset": setup["dataset"], "Seed": SEED, "Protocol": "NESTED_64_16_20_RECONSTRUCTED_CONTROLLED_PILOT",
                "Scenario": scenario, "Algorithm": "LEM2", "Feature_Set": ";".join(setup["features"]),
                "Reduct_Mode": "ALL_FEATURES", "Policy": policy, "Variant": "A_ALL_RULES",
                "Order_Control": order_name, "Old_Commit": OLD_COMMIT, "Fixed_Commit": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
                "Old_Default_Class": repr(old_default), "Fixed_Default_Class": repr(fixed_default),
                "Default_Class_Changed": old_default != fixed_default, "Default_Class_Type_Changed": type(old_default).__name__ != type(fixed_default).__name__,
                "Training_TopClass_Tie": int((original_train[TARGET].value_counts() == original_train[TARGET].value_counts().max()).sum()) > 1,
                "Test_Count": len(y), "Old_Accuracy_pct": 100 * old_acc, "Fixed_Accuracy_pct": 100 * fixed_acc,
                "Accuracy_Delta_pp": 100 * (fixed_acc - old_acc),
                "Prediction_Changed_Count": int(changed.sum()),
                "NoRule_Count": int(no_rule_mask.sum()), "NoRule_Fallback_Changed_Count": int((changed & no_rule_mask).sum()),
                "Conflict_Count": int(conflict_mask.sum()), "Conflict_Tie_Changed_Count": int((changed & conflict_mask).sum()),
                "SingleDecision_Changed_Count": int((changed & ~no_rule_mask & ~conflict_mask).sum()),
                "Rule_Order_Changed": False, "Support_Context_Changed": False, "Rule_Set_SHA256": rule_set_hash, "Rule_Order_SHA256": rule_order_hash, "Support_Context_SHA256": support_hash, "Rule_Weights_SHA256": weight_hash, "Training_Class_Counts_JSON": class_counts_json,
                "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Method": "EQUAL_WIDTH_3_TRAIN_ONLY", "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"],
                "Evidence_Status": "RECONSTRUCTED_CONTROLLED_PILOT_SAME_ROWS_RULES_SUPPORT_ORDER",
            })
    return rows



def append_accuracy_gap_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    gaps = []
    for dataset in DATASETS:
        subset = [row for row in rows if row.get("Dataset") == dataset]
        central_by_policy = {row["Policy"]: row for row in subset if row.get("Scenario") == "CENTRALIZED" and row.get("Order_Control") == "ROW_ORDER_FORWARD"}
        fed_by_policy = {row["Policy"]: row for row in subset if row.get("Scenario") == "FED_IID" and row.get("Order_Control") == "CLIENT_ORDER_Client_1>Client_2>Client_3"}
        for policy in sorted(set(central_by_policy) & set(fed_by_policy)):
            central, fed = central_by_policy[policy], fed_by_policy[policy]
            old_gap = float(fed["Old_Accuracy_pct"]) - float(central["Old_Accuracy_pct"])
            fixed_gap = float(fed["Fixed_Accuracy_pct"]) - float(central["Fixed_Accuracy_pct"])
            gaps.append({
                "Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20_RECONSTRUCTED_CONTROLLED_PILOT",
                "Scenario": "FED_IID_MINUS_CENTRALIZED_GAP", "Algorithm": "LEM2", "Feature_Set": central["Feature_Set"],
                "Reduct_Mode": "ALL_FEATURES", "Policy": policy, "Variant": "A_ALL_RULES",
                "Order_Control": "ORIGINAL_ORDER_PAIRED_GAP", "Old_Commit": OLD_COMMIT, "Fixed_Commit": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
                "Old_Default_Class": f"CENTRALIZED={central['Old_Default_Class']};FED_IID={fed['Old_Default_Class']}",
                "Fixed_Default_Class": f"CENTRALIZED={central['Fixed_Default_Class']};FED_IID={fed['Fixed_Default_Class']}",
                "Central_Old_Accuracy_pct": central["Old_Accuracy_pct"], "Fed_IID_Old_Accuracy_pct": fed["Old_Accuracy_pct"],
                "Central_Fixed_Accuracy_pct": central["Fixed_Accuracy_pct"], "Fed_IID_Fixed_Accuracy_pct": fed["Fixed_Accuracy_pct"],
                "Old_Accuracy_Gap_pp": old_gap, "Fixed_Accuracy_Gap_pp": fixed_gap,
                "Accuracy_Gap_Shift_pp": fixed_gap - old_gap,
                "Prediction_Changed_Count": int(central["Prediction_Changed_Count"]) + int(fed["Prediction_Changed_Count"]),
                "Central_NoRule_Fallback_Changed_Count": central["NoRule_Fallback_Changed_Count"],
                "Fed_IID_NoRule_Fallback_Changed_Count": fed["NoRule_Fallback_Changed_Count"],
                "Central_Conflict_Tie_Changed_Count": central["Conflict_Tie_Changed_Count"],
                "Fed_IID_Conflict_Tie_Changed_Count": fed["Conflict_Tie_Changed_Count"],
                "Split_Row_Hash": central["Split_Row_Hash"], "Client_Partition_Hash": central["Client_Partition_Hash"],
                "Evidence_Status": "PAIRED_GAP_FROM_SAME_R0_RULE_CONTEXTS",
            })
    return [*rows, *gaps]
def synthetic_rows() -> list[dict[str, Any]]:
    checks = self_test()
    rows = []
    for check in checks:
        rows.append({"Dataset": "SYNTHETIC_FIXTURE", "Scenario": check["check"], "Old_Commit": OLD_COMMIT, "Fixed_Commit": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(), "Old_Default_Class": check.get("old_forward", check.get("old_default", check.get("old_ab", ""))), "Fixed_Default_Class": check.get("fixed", check.get("fixed_default", "")), "Old_Prediction": check.get("old_prediction", ""), "Fixed_Prediction": check.get("fixed_prediction", ""), "Old_Accuracy_pct": check.get("old_accuracy", ""), "Fixed_Accuracy_pct": check.get("fixed_accuracy", ""), "Status": check["status"], "Evidence_Status": "DETERMINISTIC_SYNTHETIC_FIXTURE"})
    return rows
def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_frame(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def protocol_completion() -> tuple[str, dict[str, Any]]:
    base = Path("/home/user/lem2_runs")
    compare = base / "protocol_compare_20261128"
    p602 = base / "protocol_602020_20261130"
    four_paths = {name: compare / name for name in ("RUN_MANIFEST.json", "STATUS.json", "COMPLETENESS.csv", "FAILURES.csv", "MISSING.csv", "DATASETS.txt", "ORCHESTRATOR_LOG.jsonl")}
    four = {name: path for name, path in four_paths.items() if path.exists()}
    if len(four) != len(four_paths):
        raise FileNotFoundError(f"Missing #4 audit artifacts: {sorted(set(four_paths) - set(four))}")
    manifest = read_json(four["RUN_MANIFEST.json"])
    status = read_json(four["STATUS.json"])
    comp = read_frame(four["COMPLETENESS.csv"])
    failures = read_frame(four["FAILURES.csv"])
    missing = read_frame(four["MISSING.csv"])
    selected_ids = [x.strip() for x in four["DATASETS.txt"].read_text().replace("\n", "").split(",") if x.strip()]
    events = [json.loads(line) for line in four["ORCHESTRATOR_LOG.jsonl"].read_text().splitlines() if line.strip()]
    last_events = events[-4:]
    done_events = [event for event in events if event.get("kind", event.get("event")) == "done"]
    start_events = [event for event in events if event.get("kind", event.get("event")) == "start"]
    start_job_ids = [str(event.get("job", "")) for event in start_events]
    done_job_ids = [str(event.get("job", "")) for event in done_events]
    selected_dataset_dirs = {value.replace(":", "__") for value in selected_ids}
    started_dataset_dirs = {job.split("/", 1)[0] for job in start_job_ids if job}
    plan_event = next((event for event in events if event.get("kind", event.get("event")) == "plan"), {})
    final_audit = next((event for event in reversed(events) if event.get("kind", event.get("event")) == "final_audit"), {})
    planned_jobs = int(plan_event.get("jobs", -1))
    selected_queue_drained = bool(
        done_events
        and planned_jobs >= 0
        and int(plan_event.get("datasets", -1)) == len(selected_ids)
        and len(selected_dataset_dirs) == len(selected_ids)
        and len(start_events) == planned_jobs
        and len(done_events) == planned_jobs
        and len(set(start_job_ids)) == len(start_job_ids)
        and set(start_job_ids) == set(done_job_ids)
        and started_dataset_dirs == selected_dataset_dirs
        and bool(final_audit)
        and events[-1] == final_audit
        and int(final_audit.get("jobs_done", -1)) == len(done_events)
        and int(done_events[-1].get("remaining_jobs", -1)) == 0
        and all(int(event.get("exit", 1)) == 0 for event in done_events)
    )
    registered_datasets = int(status.get("datasets", manifest.get("dataset_count", -1)))
    completeness_dataset_count = len(comp)
    completeness_complete_count = int((comp.get("status", pd.Series(dtype=str)).astype(str).str.upper() == "COMPLETE").sum())
    completeness_dataset_col = next((col for col in ("dataset_id", "dataset", "Dataset") if col in comp.columns), None)
    normalized_selected_ids = {value.replace(":", "__") for value in selected_ids}
    completeness_ids = {str(value).strip().replace(":", "__") for value in comp[completeness_dataset_col].dropna()} if completeness_dataset_col else set()
    completeness_id_set_matches_selection = bool(completeness_dataset_col) and completeness_ids == normalized_selected_ids
    registry_value = manifest.get("dataset_ids", manifest.get("datasets"))
    registry_ids = {str(value).strip().replace(":", "__") for value in registry_value} if isinstance(registry_value, list) else set()
    registry_id_set_matches_selection = not registry_ids or registry_ids == normalized_selected_ids
    four_registered_scope_complete = (
        str(status.get("status", "")).upper() == "COMPLETE"
        and registered_datasets == len(selected_ids)
        and int(status.get("complete_datasets", -1)) == registered_datasets
        and completeness_dataset_count == registered_datasets
        and completeness_complete_count == registered_datasets
        and completeness_id_set_matches_selection
        and registry_id_set_matches_selection
        and int(status.get("complete_models", status.get("completed_models", -1))) == int(status.get("expected_models", -2))
        and int(status.get("missing_models", -1)) == 0
        and missing.empty
        and failures.empty
    )
    dataset_col = next((col for col in ("dataset_id", "dataset", "Dataset") if col in missing.columns), None)
    missing_by_dataset = missing.groupby(dataset_col).size().to_dict() if dataset_col else {}
    incomplete = comp[comp.get("status", pd.Series(dtype=str)).astype(str).str.upper().ne("COMPLETE")]
    pid_check = subprocess.run(["ps", "-p", "1839", "-o", "args="], capture_output=True, text=True)
    pid_args = pid_check.stdout.strip()
    if not pid_args:
        pid1839 = "ABSENT"
    elif "protocol_compare_20261128" in pid_args:
        pid1839 = "ALIVE_MATCHING_PROTOCOL_COMPARE_PROCESS"
    else:
        pid1839 = "PID_REUSED_BY_DIFFERENT_PROCESS"
    full_reports = [str(p) for p in compare.glob("*REPORT*") if p.is_file()]
    p602_manifest_path = p602 / "RUN_MANIFEST.json"
    p602_manifest = read_json(p602_manifest_path) if p602_manifest_path.exists() else {}
    p602_status_path = p602 / "STATUS.json"
    p602_status = read_json(p602_status_path) if p602_status_path.exists() else {}
    p602_comp_path = p602 / "COMPLETENESS.csv"
    p602_comp = read_frame(p602_comp_path) if p602_comp_path.exists() else pd.DataFrame()
    p602_missing_path = p602 / "MISSING.csv"
    p602_missing = read_frame(p602_missing_path) if p602_missing_path.exists() else pd.DataFrame()
    p602_fail_path = p602 / "FAILURES.csv"
    p602_fail = read_frame(p602_fail_path) if p602_fail_path.exists() else pd.DataFrame()
    p602_log_path = p602 / "ORCHESTRATOR_LOG.jsonl"
    p602_events = [json.loads(line) for line in p602_log_path.read_text().splitlines() if line.strip()] if p602_log_path.exists() else []
    latest = p602_events[-1] if p602_events else {}
    proc = subprocess.run(["ps", "-eo", "pid=,ppid=,stat=,etime=,args="], check=True, capture_output=True, text=True)
    p602_processes = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 4)
        if len(parts) == 5:
            is_orchestrator = "orchestrate.py" in parts[4] and "--main /home/user/lem2_runs/protocol_602020_20261130" in parts[4]
            is_worker = "experiments.protocol_602020_20261130.run" in parts[4]
            if (is_orchestrator or is_worker) and "PILOT_DRIVER.py" not in parts[4]:
                p602_processes.append({"pid": int(parts[0]), "ppid": int(parts[1]), "stat": parts[2], "etime": parts[3], "args": parts[4]})
    active_process = p602_processes
    version = subprocess.run(["git", "-C", "/home/user/lem2_p602020", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    p602_git_status = subprocess.run(["git", "-C", "/home/user/lem2_p602020", "status", "--porcelain"], capture_output=True, text=True)
    p602_worktree_clean = p602_git_status.returncode == 0 and not p602_git_status.stdout.strip()
    p602_payload = {
        "run_manifest": p602_manifest, "persisted_status": p602_status, "completeness_rows": len(p602_comp),
        "complete_dataset_rows": int((p602_comp.get("status", pd.Series(dtype=str)).astype(str).str.upper() == "COMPLETE").sum()) if not p602_comp.empty else None,
        "missing_rows": len(p602_missing), "failure_rows": len(p602_fail),
        "latest_orchestrator_event": latest, "matching_live_processes": active_process,
        "repo_head": version, "worktree_clean": p602_worktree_clean,
    }
    snap = {
        "four_manifest": manifest, "four_status": status,
        "four_completeness_rows": len(comp), "four_complete_rows": int((comp.get("status", pd.Series(dtype=str)).astype(str).str.upper() == "COMPLETE").sum()),
        "four_incomplete_rows": incomplete.to_dict(orient="records"), "four_failures_rows": len(failures),
        "four_missing_rows": len(missing), "four_missing_by_dataset": {str(k): int(v) for k, v in missing_by_dataset.items()},
        "four_selected_dataset_ids": selected_ids, "four_selected_dataset_count": len(selected_ids), "four_registered_dataset_count": registered_datasets, "four_registered_scope_complete": four_registered_scope_complete, "four_completeness_dataset_count": completeness_dataset_count, "four_completeness_complete_count": completeness_complete_count, "four_completeness_id_set_matches_selection": completeness_id_set_matches_selection, "four_registry_id_set_matches_selection": registry_id_set_matches_selection, "four_last_orchestrator_events": last_events, "four_plan_event": plan_event, "four_start_events": len(start_events), "four_start_job_ids_unique": len(start_job_ids) == len(set(start_job_ids)), "four_started_dataset_dirs": sorted(started_dataset_dirs), "four_selected_dataset_dirs": sorted(selected_dataset_dirs), "four_start_done_job_ids_equal": set(start_job_ids) == set(done_job_ids), "four_done_events": len(done_events), "four_final_audit": final_audit, "four_selected_queue_drained": selected_queue_drained,
        "pid_1839_state": pid1839, "four_report_candidates": full_reports,
        "p602020": p602_payload,
    }
    def md_table(frame: pd.DataFrame, cols: Sequence[str]) -> str:
        if frame.empty:
            return "(none)"
        selected = [col for col in cols if col in frame.columns]
        if not selected:
            return "(no matching columns)"
        values = [[str(value).replace("|", "\\|") for value in row] for row in frame[selected].itertuples(index=False, name=None)]
        header = "| " + " | ".join(selected) + " |"
        separator = "| " + " | ".join("---" for _ in selected) + " |"
        body = ["| " + " | ".join(row) + " |" for row in values]
        return "\n".join([header, separator, *body])
    incomplete_text = md_table(incomplete, ["dataset", "cohort", "expected_models", "complete_models", "missing_models", "status"])
    missing_summary = missing.groupby(dataset_col).size().reset_index(name="missing_models") if dataset_col else pd.DataFrame()
    missing_text = md_table(missing_summary, [dataset_col or "dataset", "missing_models"])
    last_text = "\n".join("`" + json.dumps(item, sort_keys=True) + "`" for item in last_events)
    pid_interpretation = (
        "The process is absent, and the log ends with a zero-remaining final audit after every selected job has a unique successful completion. This is consistent with normal scheduler exit after draining the selected queue; the log does not record the OS-level termination cause."
        if pid1839 == "ABSENT" and selected_queue_drained
        else "The PID and selected-queue events do not jointly establish why the process disappeared; no completion claim is inferred from PID state alone."
    )
    report = f'''# Protocol Completion Verification\n\nGenerated {now_utc()} UTC. This is a read-only audit of the historical outputs.\n\n## #4 (`protocol_compare_20261128`)\n\n- `RUN_MANIFEST.json` registry: {status.get("datasets", "see embedded manifest snapshot")} datasets; git revision `{manifest.get("git_revision", manifest.get("git_commit", "NOT_RECORDED"))}`. The full manifest object is embedded in the new evidence output; the source file remains untouched.\n- `STATUS.json`: `{status.get("status", "UNKNOWN")}`, {status.get("complete_datasets", "?")}/{status.get("datasets", "?")} datasets, {status.get("complete_models", "?")}/{status.get("expected_models", "?")} model records; missing {status.get("missing_models", "?")}. Registered-scope completion verified={four_registered_scope_complete}.\n- `COMPLETENESS.csv`: {len(comp)} dataset rows; complete={int((comp.get("status", pd.Series(dtype=str)).astype(str).str.upper() == "COMPLETE").sum())}, incomplete={len(incomplete)}.\n\n{incomplete_text}\n\n- `FAILURES.csv`: {len(failures)} records. `MISSING.csv`: {len(missing)} records.\n\n{missing_text}\n\n- `DATASETS.txt` selects {len(selected_ids)} IDs while the registered status scope lists {registered_datasets}. The orchestrator plan lists {plan_event.get("datasets", "unknown")} datasets and {planned_jobs} jobs; observed starts={len(start_events)}, unique start IDs={len(set(start_job_ids))}, done events={len(done_events)}, unique start/done sets equal={set(start_job_ids) == set(done_job_ids)}, started dataset directories equal selection={started_dataset_dirs == selected_dataset_dirs}, final-audit jobs_done={final_audit.get("jobs_done", "unknown")}, last remaining_jobs={done_events[-1].get("remaining_jobs", "unknown") if done_events else "unknown"}, all selected exit codes zero={all(int(event.get("exit", 1)) == 0 for event in done_events)}; selected-queue-drained verification={selected_queue_drained}.\n- PID 1839 is `{pid1839}`. {pid_interpretation} The run remains incomplete against its registered scope; the two missing datasets are listed above, and their omission from the explicit selection has no recorded reason.\n- Last orchestrator events:\n{last_text}\n- Standalone consolidated report candidates under the run directory: {full_reports or "none found"}. There is no valid full-scope final report.\n\n## 60/20/20 (`protocol_602020_20261130`)\n\n- Persisted STATUS snapshot has {p602_status.get("complete_datasets", "?")}/{p602_status.get("datasets", "?")} completed datasets and {p602_status.get("complete_models", p602_status.get("completed_models", "?"))}/{p602_status.get("expected_models", "?")} completed model records; {len(p602_missing)} persisted missing rows; {len(p602_fail)} failure records. The snapshot may lag newer log events.\n- Latest orchestrator event: `{json.dumps(latest, sort_keys=True)}`. Matching live process count={len(active_process)}; process details are captured in the manifest. Checkout commit: `{version}`; expected pre-fix baseline `{OLD_COMMIT}`.\n- Historical #4 and 60/20/20 outputs remain on their original pre-fix versions. No checkpoint or run manifest was rewritten.\n\n## Resource and scheduling interpretation\n\nThe current host snapshot is captured in `RESOURCE_EXECUTION_LOG.csv`. A single sequential pilot is allowed only while every guard passes. Feature multi-seed expansion and high-dimensional Exact Reduct remain `READY_NOT_SCHEDULED` while 60/20/20 is active.\n'''
    return report, snap


def feature_scaling_reuse() -> list[dict[str, Any]]:
    base = ROOT / "research_sprint_20261130/mechanism_verification_20261201"
    source = base / "FEATURE_SCALING_MULTI_SEED.csv"
    audit_path = base / "FEATURE_BUDGET_COMPARABILITY.csv"
    data = pd.read_csv(source)
    audit = pd.read_csv(audit_path)
    data = data[(data["Dataset"].isin(["Wine", "Breast Cancer"])) & data["Scenario"].isin(["CENTRALIZED", "FED_IID"]) & data["Seed"].between(38, 47)].copy()
    pairs = []
    pair_specs = {"Wine": [(6, 13, "WINE_F6_TO_F13")], "Breast Cancer": [(6, 12, "BREAST_CANCER_F6_TO_F12"), (6, 30, "BREAST_CANCER_F6_TO_F30")]}
    matching = ["Dataset", "Seed", "Protocol", "Scenario", "Algorithm", "Feature_Mode", "Rule_Variant", "Conflict_Policy"]
    metrics = {"Accuracy_pct": "Accuracy", "Coverage_pct": "Coverage", "Conflict_pct": "Conflict", "Rule_Count": "Rule_Count", "Reduct_Size_Mean_Per_Client": "Reduct_Size_Mean_Per_Client"}
    for dataset, specs in pair_specs.items():
        subset = data[data["Dataset"] == dataset]
        for small_budget, large_budget, pair_key in specs:
            left = subset[subset["Feature_Budget"] == small_budget]
            right = subset[subset["Feature_Budget"] == large_budget]
            for _, big in right.iterrows():
                mask = np.ones(len(left), dtype=bool)
                for col in matching:
                    mask &= left[col].astype(str).to_numpy() == str(big[col])
                base_rows = left.loc[mask]
                if len(base_rows) != 1:
                    continue
                small = base_rows.iloc[0]
                audit_match = audit[(audit["Dataset_Pair"] == pair_key) & (audit["Seed"].astype(int) == int(big["Seed"])) & (audit["Protocol"] == big["Protocol"]) & (audit["Scenario"] == big["Scenario"]) & (audit["Algorithm"] == big["Algorithm"]) & (audit["Feature_Mode"] == ("REDUCT" if big["Feature_Mode"] == "EXACT_REDUCT" else big["Feature_Mode"]))]
                audit_row = audit_match.iloc[0].to_dict() if len(audit_match) else {}
                version_parity = bool(
                    audit_row
                    and str(audit_row.get("Status", "")) == "PAIR_HASH_EXPECTED_TO_DIFFER_BY_FEATURE_CONFIG"
                    and audit_row.get("Commit_SHA") == big["Source_Commit"] == small["Source_Commit"]
                    and audit_row.get("Analysis_Code_Commit") == big["Analysis_Code_Commit"] == small["Analysis_Code_Commit"]
                )
                pair_hash_parity = bool(
                    audit_row
                    and audit_row.get("Small_Pair_SHA256") == small.get("Pair_SHA256")
                    and audit_row.get("Large_Pair_SHA256") == big.get("Pair_SHA256")
                )
                version_parity = version_parity and pair_hash_parity
                row = {"Dataset": dataset, "Seed": int(big["Seed"]), "Protocol": big["Protocol"], "Scenario": big["Scenario"], "Algorithm": big["Algorithm"], "Feature_Mode": big["Feature_Mode"], "Rule_Variant": big["Rule_Variant"], "Conflict_Policy": big["Conflict_Policy"], "Small_Feature_Budget": int(small_budget), "Large_Feature_Budget": int(large_budget), "Small_Feature_Set": small["Feature_Set"], "Large_Feature_Set": big["Feature_Set"], "Small_Feature_Order": small["Feature_Order"], "Large_Feature_Order": big["Feature_Order"], "Small_Source_Commit": small["Source_Commit"], "Large_Source_Commit": big["Source_Commit"], "Small_Analysis_Code_Commit": small["Analysis_Code_Commit"], "Large_Analysis_Code_Commit": big["Analysis_Code_Commit"], "Audit_Source_Commit": audit_row.get("Commit_SHA", "NOT_AUDITED"), "Audit_Analysis_Code_Commit": audit_row.get("Analysis_Code_Commit", "NOT_AUDITED"), "Audit_Status": audit_row.get("Status", "NOT_AUDITED"), "Version_Parity": version_parity, "Pair_Hash_Parity": pair_hash_parity, "Small_Pair_SHA256": small.get("Pair_SHA256", "NOT_STORED"), "Large_Pair_SHA256": big.get("Pair_SHA256", "NOT_STORED"), "Audit_Small_Pair_SHA256": audit_row.get("Small_Pair_SHA256", "NOT_STORED"), "Audit_Large_Pair_SHA256": audit_row.get("Large_Pair_SHA256", "NOT_STORED"), "Small_Source_Hash": small["Source_Data_SHA256"], "Large_Source_Hash": big["Source_Data_SHA256"], "Small_Split_Row_SHA256": audit_row.get("Small_Split_Row_SHA256", "NOT_STORED_IN_HISTORICAL_AUDIT"), "Large_Split_Row_SHA256": audit_row.get("Large_Split_Row_SHA256", "NOT_STORED_IN_HISTORICAL_AUDIT"), "Split_Row_Hashes_Equal": audit_row.get("Split_Row_Hashes_Equal", "NOT_HASH_AUDITED"), "Client_Partition_Hash_Equal": audit_row.get("Client_Partition_Hash_Equal", "NOT_HASH_AUDITED"), "Small_Partition_SHA256": audit_row.get("Small_Partition_SHA256", "NOT_STORED"), "Large_Partition_SHA256": audit_row.get("Large_Partition_SHA256", "NOT_STORED"), "Evidence_Status": "REUSED_HISTORICAL_PAIRED_HASH_VERIFIED" if version_parity and str(audit_row.get("Split_Row_Hashes_Equal", "")).lower() == "true" and str(audit_row.get("Client_Partition_Hash_Equal", "")).lower() == "true" else "HISTORICAL_PAIR_UNVERIFIED_OR_VERSION_MISMATCH"}
                for column, stem in metrics.items():
                    row[f"Small_{stem}"] = small[column]
                    row[f"Large_{stem}"] = big[column]
                    row[f"Delta_{stem}"] = float(big[column]) - float(small[column])
                pairs.append(row)
    # Retain the first fixed policy/variant across the existing 10-seed F6 arm as replication context.
    for _, item in data[(data["Feature_Budget"] == 6) & (data["Rule_Variant"] == "A_ALL_RULES") & (data["Conflict_Policy"] == "STANDARD_VOTING")].iterrows():
        pairs.append({"Dataset": item["Dataset"], "Seed": int(item["Seed"]), "Protocol": item["Protocol"], "Scenario": item["Scenario"], "Algorithm": item["Algorithm"], "Feature_Mode": item["Feature_Mode"], "Rule_Variant": item["Rule_Variant"], "Conflict_Policy": item["Conflict_Policy"], "Small_Feature_Budget": 6, "Large_Feature_Budget": "", "Small_Feature_Set": item["Feature_Set"], "Large_Feature_Set": "", "Small_Feature_Order": item["Feature_Order"], "Large_Feature_Order": "", "Source_Commit": item["Source_Commit"], "Analysis_Code_Commit": item["Analysis_Code_Commit"], "Source_Hash": item["Source_Data_SHA256"], "Split_Row_Hashes_Equal": "NOT_APPLICABLE_SINGLE_BUDGET", "Client_Partition_Hash_Equal": "NOT_APPLICABLE_SINGLE_BUDGET", "Small_Partition_SHA256": "NOT_STORED", "Large_Partition_SHA256": "NOT_STORED", "Evidence_Status": "REUSED_F6_REPLICATION_ONLY_NO_BUDGET_CONTRAST", "Small_Accuracy": item["Accuracy_pct"], "Small_Coverage": item["Coverage_pct"], "Small_Conflict": item["Conflict_pct"], "Small_Rule_Count": item["Rule_Count"], "Small_Reduct_Size_Mean_Per_Client": item["Reduct_Size_Mean_Per_Client"]})
    # Keep F30 GREEDY_POS explicitly separate; there is no F30 Exact Reduct comparator.
    greedy = data[(data["Dataset"] == "Breast Cancer") & (data["Feature_Budget"] == 30) & (data["Feature_Mode"] == "GREEDY_POS") & (data["Rule_Variant"] == "A_ALL_RULES") & (data["Conflict_Policy"] == "STANDARD_VOTING")]
    for _, item in greedy.iterrows():
        pairs.append({"Dataset": item["Dataset"], "Seed": int(item["Seed"]), "Protocol": item["Protocol"], "Scenario": item["Scenario"], "Algorithm": item["Algorithm"], "Feature_Mode": "GREEDY_POS", "Rule_Variant": item["Rule_Variant"], "Conflict_Policy": item["Conflict_Policy"], "Small_Feature_Budget": 30, "Large_Feature_Budget": "", "Small_Feature_Set": item["Feature_Set"], "Large_Feature_Set": "", "Small_Feature_Order": item["Feature_Order"], "Large_Feature_Order": "", "Source_Commit": item["Source_Commit"], "Analysis_Code_Commit": item["Analysis_Code_Commit"], "Source_Hash": item["Source_Data_SHA256"], "Split_Row_Hashes_Equal": "NOT_A_PAIRED_EXACT_COMPARISON", "Client_Partition_Hash_Equal": "NOT_A_PAIRED_EXACT_COMPARISON", "Evidence_Status": "REUSED_GREEDY_POS_STANDALONE_NO_EXACT_F30_RESULT", "Small_Accuracy": item["Accuracy_pct"], "Small_Coverage": item["Coverage_pct"], "Small_Conflict": item["Conflict_pct"], "Small_Rule_Count": item["Rule_Count"], "Small_Reduct_Size_Mean_Per_Client": item["Reduct_Size_Mean_Per_Client"]})
    return pairs

def run_one_build(label: str, *, train: pd.DataFrame, test: pd.DataFrame, features: Sequence[str], clients: Mapping[str, pd.DataFrame], reduct_enabled: bool, run_central: bool, run_federated: bool, execution_rows: list[dict[str, Any]]) -> Any | None:
    snapshot = resource_snapshot()
    allowed, gate_status = gate(snapshot)
    active_602020 = bool(snapshot.get("protocol_602020_supervisor_pids") or snapshot.get("active_602020_worker_pids"))
    if reduct_enabled and active_602020 and len(features) > 4:
        allowed = False
        gate_status = "READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED"
    execution_rows.append({"Phase": "MODEL_BUILD", "Stage": label, "Observed_UTC": snapshot["observed_utc"], "Gate": gate_status, "Resource_JSON": json.dumps(snapshot, sort_keys=True), "Status": "STARTED" if allowed else (gate_status if gate_status.startswith("READY_NOT_SCHEDULED") else "READY_NOT_SCHEDULED")})
    checkpoint_active_run(execution_rows, {"event_type": "MODEL_BUILD_STARTED" if allowed else "MODEL_BUILD_NOT_STARTED", "stage": label, "gate": gate_status})
    if not allowed:
        return None
    started = time.perf_counter()
    try:
        artifact = build_rule_system(
            train, test, features, TARGET, clients=clients, reduct_enabled=reduct_enabled,
            run_central=run_central, run_federated=run_federated,
            metadata={"dataset": label.split(":")[0], "seed": SEED, "evaluation_mode": "HOLDOUT"},
            order_sensitivity_max_permutations=6,
        )
    except Exception as exc:
        execution_rows.append({"Phase": "MODEL_BUILD", "Stage": label, "Observed_UTC": now_utc(), "Gate": gate_status, "Resource_JSON": json.dumps(resource_snapshot(), sort_keys=True), "Status": "FAILED", "Elapsed_Seconds": round(time.perf_counter() - started, 6), "Error": f"{type(exc).__name__}: {exc}"})
        checkpoint_active_run(execution_rows, {"event_type": "MODEL_BUILD_FAILED", "stage": label, "error_type": type(exc).__name__, "error": str(exc)})
        return None
    seconds = time.perf_counter() - started
    execution_rows.append({"Phase": "MODEL_BUILD", "Stage": label, "Observed_UTC": now_utc(), "Gate": gate_status, "Resource_JSON": json.dumps(resource_snapshot(), sort_keys=True), "Status": "COMPLETED", "Elapsed_Seconds": round(seconds, 6), "Central_Rules": len(artifact.central_rules), "Local_Rules": sum(len(x) for x in artifact.local_rules.values()), "Global_Rules": len(artifact.global_rules), "Central_Reduct_Seconds": artifact.central_reduct_seconds, "Mean_Local_Reduct_Seconds": artifact.structural_metrics.get("mean_local_reduct_seconds")})
    checkpoint_active_run(execution_rows, {"event_type": "MODEL_BUILD_COMPLETED", "stage": label})
    return artifact


def run_minimum_feature_scaling_pilot(execution_rows: list[dict[str, Any]], reduct_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    completion: list[dict[str, Any]] = []
    for dataset in DATASETS:
        setup = case_setup(dataset)
        full_features = tuple(setup["feature_columns"])
        small_features = full_features[:2]
        small_setup = {**setup, "features": setup["features"][:2], "feature_columns": list(small_features)}
        full_rows = {
            row["Scenario"]: row for row in reduct_rows
            if row.get("Dataset") == dataset and row.get("Reduct_Mode") == "R0_ALL_FEATURES"
        }
        if set(full_rows) != {"CENTRALIZED", "FED_IID"}:
            r0_event = next((event for event in reversed(execution_rows) if event.get("Stage") == f"{dataset}:R0_ALL_FEATURES"), {})
            status = "READY_NOT_SCHEDULED_DEPENDENCY_R0" if str(r0_event.get("Status", "")).startswith("READY_NOT_SCHEDULED") else "FAILED_DEPENDENCY_R0"
            for scenario in ("CENTRALIZED", "FED_IID"):
                rows.append({
                    "Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": scenario,
                    "Algorithm": "LEM2", "Feature_Mode": "ALL_FEATURES", "Rule_Variant": "A_ALL_RULES",
                    "Conflict_Policy": "STANDARD_VOTING", "Small_Feature_Budget": 2,
                    "Large_Feature_Budget": len(full_features), "Small_Feature_Order": ";".join(small_features),
                    "Large_Feature_Order": ";".join(full_features), "Source_Data_SHA256": setup["source_sha256"],
                    "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"],
                    "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "Small_Train_Row_Hash": setup["train_hash"],
                    "Large_Train_Row_Hash": setup["train_hash"], "Small_Test_Row_Hash": setup["test_hash"],
                    "Large_Test_Row_Hash": setup["test_hash"], "Status": status, "Evidence_Status": status,
                    "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
                })
            completion.append({"Dataset": dataset, "Status": status})
            continue
        small_artifact = run_one_build(
            f"{dataset}:FEATURE_SCALING_F2_ALL_FEATURES",
            train=setup["train"], test=setup["test"], features=small_features, clients=setup["clients"],
            reduct_enabled=False, run_central=True, run_federated=True, execution_rows=execution_rows,
        )
        if small_artifact is None:
            failed_stage = next((event for event in reversed(execution_rows) if event.get("Stage") == f"{dataset}:FEATURE_SCALING_F2_ALL_FEATURES"), {})
            status = "READY_NOT_SCHEDULED_RESOURCE_GATE" if str(failed_stage.get("Status", "")).startswith("READY_NOT_SCHEDULED") else "FAILED"
            for scenario in ("CENTRALIZED", "FED_IID"):
                rows.append({
                    "Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": scenario,
                    "Algorithm": "LEM2", "Feature_Mode": "ALL_FEATURES", "Rule_Variant": "A_ALL_RULES",
                    "Conflict_Policy": "STANDARD_VOTING", "Small_Feature_Budget": 2,
                    "Large_Feature_Budget": len(full_features), "Small_Feature_Order": ";".join(small_features),
                    "Large_Feature_Order": ";".join(full_features), "Split_Row_Hash": setup["split_hash"],
                    "Client_Partition_Hash": setup["partition_hash"], "Small_Train_Row_Hash": setup["train_hash"],
                    "Large_Train_Row_Hash": setup["train_hash"], "Small_Test_Row_Hash": setup["test_hash"],
                    "Large_Test_Row_Hash": setup["test_hash"], "Status": status, "Evidence_Status": status,
                    "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
                })
            completion.append({"Dataset": dataset, "Status": status})
            continue
        for scenario in ("CENTRALIZED", "FED_IID"):
            small_row = system_descriptor(small_setup, small_artifact, scenario, "R0_ALL_FEATURES", len(small_features), "NOT_APPLICABLE_CENTRAL" if scenario == "CENTRALIZED" else 1.0)
            full_row = full_rows[scenario]
            identity_fields = ("Source_Data_SHA256", "Train_Row_Hash", "Test_Row_Hash", "Split_Row_Hash", "Client_Partition_Hash", "Discretization_Cutpoint_SHA256")
            expected_identity = {
                "Source_Data_SHA256": setup["source_sha256"], "Train_Row_Hash": setup["train_hash"],
                "Test_Row_Hash": setup["test_hash"], "Split_Row_Hash": setup["split_hash"],
                "Client_Partition_Hash": setup["partition_hash"], "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"],
            }
            field_equal = {key: small_row.get(key) == expected_identity[key] == full_row.get(key) for key in identity_fields}
            version_equal = full_row.get("Commit_SHA") == ALGORITHM_COMMIT and full_row.get("Analysis_Code_Commit") == analysis_commit()
            nested_order = tuple(small_features) == tuple(full_features[:len(small_features)])
            identity_matches = all(field_equal.values()) and version_equal and nested_order
            record = {
                "Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20",
                "Scenario": scenario, "Algorithm": "LEM2", "Feature_Mode": "ALL_FEATURES",
                "Reduct_Mode": "R0_ALL_FEATURES", "Rule_Variant": "A_ALL_RULES",
                "Conflict_Policy": "STANDARD_VOTING", "Policy": "STANDARD_VOTING", "Variant": "A_ALL_RULES",
                "Small_Feature_Budget": len(small_features), "Large_Feature_Budget": len(full_features),
                "Small_Feature_Set": ";".join(small_setup["features"]), "Large_Feature_Set": ";".join(setup["features"]),
                "Small_Feature_Order": ";".join(small_features), "Large_Feature_Order": ";".join(full_features),
                "Feature_Order_Policy": "NESTED_SOURCE_ORDER_PREFIX; F2 IS PREFIX OF FULL",
                "Small_Source_Commit": ALGORITHM_COMMIT, "Large_Source_Commit": ALGORITHM_COMMIT,
                "Small_Analysis_Code_Commit": analysis_commit(), "Large_Analysis_Code_Commit": analysis_commit(),
                "Small_Source_Hash": setup["source_sha256"], "Large_Source_Hash": setup["source_sha256"],
                "Split_Row_Hash": setup["split_hash"], "Split_Row_Hashes_Equal": field_equal["Split_Row_Hash"],
                "Client_Partition_Hash": setup["partition_hash"], "Client_Partition_Hash_Equal": field_equal["Client_Partition_Hash"],
                "Source_Data_Hash_Equal": field_equal["Source_Data_SHA256"], "Cutpoint_Hash_Equal": field_equal["Discretization_Cutpoint_SHA256"],
                "Version_Parity": version_equal, "Nested_Feature_Order_Verified": nested_order,
                "Small_Train_Row_Hash": setup["train_hash"], "Large_Train_Row_Hash": setup["train_hash"],
                "Small_Test_Row_Hash": setup["test_hash"], "Large_Test_Row_Hash": setup["test_hash"],
                "Discretization_Method": "EQUAL_WIDTH_3_TRAIN_ONLY_SHARED_FULL_TRAIN_FIT",
                "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "Status": "COMPLETED" if identity_matches else "FAIL_PAIRED_IDENTITY_CHECK",
                "Pair_Identity_Status": "VERIFIED" if identity_matches else "FAIL_SOURCE_SPLIT_PARTITION_CUTPOINT_OR_VERSION_PARITY",
                "Evidence_Status": "NEW_CONTROLLED_PAIRED_F2_TO_FULL" if identity_matches else "PAIR_IDENTITY_FAILED_DO_NOT_INTERPRET_DELTA",
                "Small_Accuracy": small_row["accuracy_pct"], "Large_Accuracy": full_row["accuracy_pct"],
                "Delta_Accuracy": full_row["accuracy_pct"] - small_row["accuracy_pct"],
                "Small_Coverage": small_row["coverage_pct"], "Large_Coverage": full_row["coverage_pct"],
                "Delta_Coverage": full_row["coverage_pct"] - small_row["coverage_pct"],
                "Small_Conflict": small_row["overall_conflict_pct"], "Large_Conflict": full_row["overall_conflict_pct"],
                "Delta_Conflict": full_row["overall_conflict_pct"] - small_row["overall_conflict_pct"],
                "Small_Conditional_Conflict": small_row["conditional_conflict_pct"],
                "Large_Conditional_Conflict": full_row["conditional_conflict_pct"],
                "Small_Candidate_Coverage": small_row["candidate_coverage_pct"],
                "Large_Candidate_Coverage": full_row["candidate_coverage_pct"],
                "Small_Rule_Count": small_row["Rule_Count"], "Large_Rule_Count": full_row["Rule_Count"],
                "Small_Mean_Rule_Length": small_row["Mean_Rule_Length"], "Large_Mean_Rule_Length": full_row["Mean_Rule_Length"],
                "Small_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES", "Large_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES",
                "Small_Used_Feature_Count": len(small_features), "Large_Used_Feature_Count": len(full_features),
                "Small_Covered_Correct_Count": small_row["covered_correct_count"],
                "Large_Covered_Correct_Count": full_row["covered_correct_count"],
                "Small_Default_Correct_Count": small_row["no_rule_correct_count"],
                "Large_Default_Correct_Count": full_row["no_rule_correct_count"],
                "Small_Conflict_Correct_Count": small_row["conflict_correct_count"],
                "Large_Conflict_Correct_Count": full_row["conflict_correct_count"],
                "Small_Single_Decision_Correct_Count": small_row["single_decision_correct_count"],
                "Large_Single_Decision_Correct_Count": full_row["single_decision_correct_count"],
                "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(),
            }
            if not identity_matches:
                for metric in ("Accuracy", "Coverage", "Conflict"):
                    record[f"Delta_{metric}"] = "NOT_COMPARABLE_IDENTITY_MISMATCH"
            rows.append(record)
        pair_status = "F2_TO_FULL_PAIRED_COMPLETE" if all(row.get("Evidence_Status") == "NEW_CONTROLLED_PAIRED_F2_TO_FULL" for row in rows[-2:]) else "FAIL_PAIRED_IDENTITY_CHECK"
        completion.append({"Dataset": dataset, "Status": pair_status, "Feature_Budgets": [2, len(full_features)]})
    return rows, completion


def r0_all_feature_evidence(setup: dict[str, Any], artifact: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    attrs = tuple(setup["feature_columns"])
    local_attrs = {name: attrs for name in setup["clients"]}
    pos_rows = make_pos_rows(setup, "R0_ALL_FEATURES", attrs, local_attrs)
    pos_summary = pos_rows[0]
    local_sizes = json.dumps({name: len(values) for name, values in local_attrs.items()}, sort_keys=True)
    rows = []
    for scenario in ("CENTRALIZED", "FED_IID"):
        row = system_descriptor(setup, artifact, scenario, "R0_ALL_FEATURES", len(attrs), "NOT_APPLICABLE_CENTRAL" if scenario == "CENTRALIZED" else 1.0)
        row.update({
            **feature_usage_fields(attrs, attrs, local_attrs, scenario, "R0_ALL_FEATURES"),
            "Central_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES", "Fed_Mean_Reduct_Size": "NOT_APPLICABLE_ALL_FEATURES",
            "Fed_Local_Reduct_Sizes_JSON": "NOT_APPLICABLE_ALL_FEATURES", "Fed_Local_Reduct_Pairwise_Mean_Jaccard": "NOT_APPLICABLE_ALL_FEATURES",
            "Used_Feature_Count": len(attrs), "Fed_Used_Feature_Counts_JSON": local_sizes,
            "Global_POS_Fraction": pos_summary["Global_POS_Fraction"],
            "Pooled_Local_POS_Fraction": pos_summary["Pooled_Local_POS_Fraction"],
            "Local_Only_Positive_Count": pos_summary["Local_Only_Positive_Count"],
            "Global_Boundary_to_Local_Positive_Count": pos_summary["Global_Boundary_to_Local_Positive_Count"],
            "Build_Elapsed_Seconds": artifact.structural_build_seconds, "Status": "COMPLETED_R0_ONLY",
        })
        rows.append(row)
    return rows, pos_rows


def run_pilot(execution_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    reduct_rows: list[dict[str, Any]] = []
    pos_rows: list[dict[str, Any]] = []
    default_rows: list[dict[str, Any]] = synthetic_rows()
    completion_rows: list[dict[str, Any]] = []
    for dataset in DATASETS:
        setup = case_setup(dataset)
        r0 = run_one_build(f"{dataset}:R0_ALL_FEATURES", train=setup["train"], test=setup["test"], features=setup["feature_columns"], clients=setup["clients"], reduct_enabled=False, run_central=True, run_federated=True, execution_rows=execution_rows)
        if r0 is None:
            completion_rows.append({"Dataset": dataset, "Status": "READY_NOT_SCHEDULED_OR_FAILED_R0"})
            continue
        r0_rows, r0_pos_rows = r0_all_feature_evidence(setup, r0)
        reduct_rows.extend(r0_rows)
        pos_rows.extend(r0_pos_rows)
        active = resource_snapshot()
        active_602020 = bool(active.get("protocol_602020_supervisor_pids") or active.get("active_602020_worker_pids"))
        feature_count = len(setup["feature_columns"])
        if feature_count > MAX_EXACT_FEATURES:
            block_status = "READY_NOT_SCHEDULED_EXACT_FEATURE_COUNT_EXCEEDS_16"
        elif active_602020 and feature_count > 4:
            block_status = "READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED"
        else:
            block_status = ""
        if block_status:
            for blocked_mode in ("R1_SHARED_GLOBAL_REDUCT_CONTROL", "R2_LOCAL_EXACT_REDUCT"):
                for scenario in ("CENTRALIZED", "FED_IID"):
                    reduct_rows.append({"Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": scenario, "Algorithm": "LEM2", **feature_candidate_fields(setup["features"], "NOT_AVAILABLE_RESOURCE_BLOCKED"), "Feature_Mode": "EXACT_REDUCT", "Reduct_Mode": blocked_mode, "Policy": "STANDARD_VOTING", "Variant": "A_ALL_RULES", "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(), "Train_Row_Hash": setup["train_hash"], "Test_Row_Hash": setup["test_hash"], "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "Status": block_status, "Exact_Reduct_Resource_Assessment": "research_sprint_20261130/mechanism_verification_20261201/EXACT_REDUCT_RESOURCE_ASSESSMENT.md"})
            default_rows.extend(paired_default_rows(setup, r0, "CENTRALIZED"))
            default_rows.extend(paired_default_rows(setup, r0, "FED_IID"))
            completion_rows.append({"Dataset": dataset, "Status": "R0_COMPLETE_R1_R2_" + block_status})
            continue
        r2 = run_one_build(f"{dataset}:R2_LOCAL_EXACT_REDUCT", train=setup["train"], test=setup["test"], features=setup["feature_columns"], clients=setup["clients"], reduct_enabled=True, run_central=True, run_federated=True, execution_rows=execution_rows)
        if r2 is None:
            default_rows.extend(paired_default_rows(setup, r0, "CENTRALIZED"))
            default_rows.extend(paired_default_rows(setup, r0, "FED_IID"))
            r2_event = next((event for event in reversed(execution_rows) if event.get("Stage") == f"{dataset}:R2_LOCAL_EXACT_REDUCT"), {})
            r2_status = r2_event.get("Status", "FAILED_R2")
            if r2_status == "READY_NOT_SCHEDULED":
                r2_status = r2_event.get("Gate", "READY_NOT_SCHEDULED_RESOURCE_GATE")
            reduct_rows.extend({"Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": scenario, "Algorithm": "LEM2", **feature_candidate_fields(setup["features"], "NOT_AVAILABLE_R2_NOT_COMPLETED"), "Feature_Mode": "EXACT_REDUCT", "Reduct_Mode": "R2_LOCAL_EXACT_REDUCT", "Policy": "STANDARD_VOTING", "Variant": "A_ALL_RULES", "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(), "Train_Row_Hash": setup["train_hash"], "Test_Row_Hash": setup["test_hash"], "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "Status": r2_status} for scenario in ("CENTRALIZED", "FED_IID"))
            r1_dependency_status = "READY_NOT_SCHEDULED_DEPENDENCY_R2" if str(r2_status).startswith("READY_NOT_SCHEDULED") else "NOT_RUN_DEPENDENCY_R2_FAILED"
            reduct_rows.extend(r1_dependency_rows(setup, r1_dependency_status))
            completion_rows.append({"Dataset": dataset, "Status": "R0_COMPLETE_" + str(r2_status) + "_R1_" + r1_dependency_status})
            continue
        if r2.central_reduct_result is None or not hasattr(r2.central_reduct_result, "selected_reduct"):
            r2_status = "FAILED_CENTRAL_GLOBAL_REDUCT_MISSING"
        else:
            r2_status = ""
        available_local_reducts = {name: result for name, result in r2.local_reduct_results.items() if result is not None}
        if r2_status or set(available_local_reducts) != set(setup["clients"]):
            default_rows.extend(paired_default_rows(setup, r0, "CENTRALIZED"))
            default_rows.extend(paired_default_rows(setup, r0, "FED_IID"))
            if not r2_status:
                r2_status = "FAILED_MISSING_CLIENT_REDUCT"
            reduct_rows.extend({"Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": scenario, "Algorithm": "LEM2", **feature_candidate_fields(setup["features"], "NOT_AVAILABLE_R2_FAILED"), "Feature_Mode": "EXACT_REDUCT", "Reduct_Mode": "R2_LOCAL_EXACT_REDUCT", "Policy": "STANDARD_VOTING", "Variant": "A_ALL_RULES", "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(), "Train_Row_Hash": setup["train_hash"], "Test_Row_Hash": setup["test_hash"], "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "Missing_Local_Reduct_Clients": sorted(set(setup["clients"]) - set(available_local_reducts)), "Status": r2_status} for scenario in ("CENTRALIZED", "FED_IID"))
            reduct_rows.extend(r1_dependency_rows(setup, "NOT_RUN_DEPENDENCY_R2_FAILED"))
            completion_rows.append({"Dataset": dataset, "Status": "R0_COMPLETE_R2_FAILED_" + str(r2_status) + "_R1_NOT_RUN_DEPENDENCY_R2_FAILED"})
            continue
        global_red = tuple(r2.central_reduct_result.selected_reduct)
        r1 = run_one_build(f"{dataset}:R1_SHARED_GLOBAL_REDUCT_CONTROL", train=setup["train"], test=setup["test"], features=global_red, clients=setup["clients"], reduct_enabled=False, run_central=False, run_federated=True, execution_rows=execution_rows)
        r1_event = next((event for event in reversed(execution_rows) if event.get("Stage") == f"{dataset}:R1_SHARED_GLOBAL_REDUCT_CONTROL"), {})
        r1_status = r1_event.get("Status", "FAILED_R1")
        if r1_status == "READY_NOT_SCHEDULED":
            r1_status = r1_event.get("Gate", "READY_NOT_SCHEDULED_RESOURCE_GATE")
        completion_rows.append({"Dataset": dataset, "Status": "R0_R1_R2_COMPLETE" if r1 is not None else "R0_R2_COMPLETE_R1_" + str(r1_status)})
        local_red = {name: tuple(result.selected_reduct) for name, result in available_local_reducts.items()}
        expected_hashes = (setup["train_hash"], setup["test_hash"], setup["partition_hash"], setup["split_hash"])
        require(expected_hashes == (hash_ids(r2.train), hash_ids(r2.test), setup["partition_hash"], setup["split_hash"]), "R2 rows or split hashes drifted from R0")
        mode_artifacts = {
            "R2_LOCAL_EXACT_REDUCT": (r2, global_red, local_red, len(global_red), [len(x) for x in local_red.values()]),
        }
        if r1 is not None:
            mode_artifacts["R1_SHARED_GLOBAL_REDUCT_CONTROL"] = (r1, global_red, {name: global_red for name in setup["clients"]}, len(global_red), [len(global_red)] * len(setup["clients"]))
        pos_summaries: dict[str, dict[str, Any]] = {}
        for mode, (fed_artifact, global_attrs, local_attrs, central_red_size, fed_red_sizes) in mode_artifacts.items():
            pos_records = make_pos_rows(setup, mode, global_attrs, local_attrs)
            pos_rows.extend(pos_records)
            pos_summaries[mode] = pos_records[0]
            mean_jaccard = float(np.mean([len(set(global_attrs) & set(attrs)) / len(set(global_attrs) | set(attrs)) if (set(global_attrs) | set(attrs)) else 1.0 for attrs in local_attrs.values()]))
            pairs = [(a, b) for a, b in itertools.combinations(local_attrs.values(), 2)]
            pair_jaccard = [len(set(a) & set(b)) / len(set(a) | set(b)) if set(a) | set(b) else 1.0 for a, b in pairs]
            modes_for_scenario = [("CENTRALIZED", r2)]
            if mode == "R1_SHARED_GLOBAL_REDUCT_CONTROL":
                if r1 is not None:
                    modes_for_scenario.append(("FED_IID", r1))
            else:
                modes_for_scenario.append(("FED_IID", fed_artifact))
            for scenario, artifact in modes_for_scenario:
                reduct_size = central_red_size if scenario == "CENTRALIZED" else float(np.mean(fed_red_sizes)) if fed_red_sizes else 0
                overlap = "NOT_APPLICABLE_CENTRAL" if scenario == "CENTRALIZED" else mean_jaccard
                row = system_descriptor(setup, artifact, scenario, mode, reduct_size, overlap)
                row.update({
                    **feature_usage_fields(setup["features"], global_attrs, local_attrs, scenario, mode),
                    "Central_Reduct_Size": len(global_attrs),
                    "Fed_Mean_Reduct_Size": float(np.mean(fed_red_sizes)) if fed_red_sizes else 0.0,
                    "Fed_Local_Reduct_Sizes_JSON": json.dumps({name: len(attrs) for name, attrs in local_attrs.items()}, sort_keys=True),
                    "Fed_Local_Reduct_Pairwise_Mean_Jaccard": float(np.mean(pair_jaccard)) if pair_jaccard else "NOT_APPLICABLE",
                    "Global_POS_Fraction": pos_summaries[mode]["Global_POS_Fraction"],
                    "Pooled_Local_POS_Fraction": pos_summaries[mode]["Pooled_Local_POS_Fraction"],
                    "Local_Only_Positive_Count": pos_summaries[mode]["Local_Only_Positive_Count"],
                    "Global_Boundary_to_Local_Positive_Count": pos_summaries[mode]["Global_Boundary_to_Local_Positive_Count"],
                    "Build_Elapsed_Seconds": artifact.structural_build_seconds,
                    "R1_Uses_Global_Information": mode == "R1_SHARED_GLOBAL_REDUCT_CONTROL",
                    "R1_Privacy_Claim": "NONE_RESEARCH_CONTROL_ONLY" if mode == "R1_SHARED_GLOBAL_REDUCT_CONTROL" else "NOT_APPLICABLE",
                })
                reduct_rows.append(row)
        if r1 is None:
            reduct_rows.append({"Dataset": dataset, "Seed": SEED, "Protocol": "NESTED_64_16_20", "Scenario": "FED_IID", "Algorithm": "LEM2", "Feature_Set": ";".join(setup["features"]), "Feature_Count": len(setup["features"]), "Candidate_Feature_Set": ";".join(setup["features"]), "Candidate_Feature_Count": len(setup["features"]), "Feature_Count_Semantics": "CANDIDATE_SPACE_COUNT", "Used_Feature_Set": ";".join(global_red), "Used_Feature_Count": len(global_red), "Used_Feature_Count_Semantics": "EXACT_USED_ATTRIBUTE_COUNT", "Used_Feature_Attributes_JSON": json.dumps(list(global_red), ensure_ascii=False), "Feature_Mode": "EXACT_REDUCT", "Reduct_Mode": "R1_SHARED_GLOBAL_REDUCT_CONTROL", "Policy": "STANDARD_VOTING", "Variant": "A_ALL_RULES", "Commit_SHA": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(), "Train_Row_Hash": setup["train_hash"], "Test_Row_Hash": setup["test_hash"], "Split_Row_Hash": setup["split_hash"], "Client_Partition_Hash": setup["partition_hash"], "Discretization_Cutpoint_SHA256": setup["cutpoint_hash"], "R1_Uses_Global_Information": True, "R1_Privacy_Claim": "NONE_RESEARCH_CONTROL_ONLY", "Status": r1_status})
        default_rows.extend(paired_default_rows(setup, r0, "CENTRALIZED"))
        default_rows.extend(paired_default_rows(setup, r0, "FED_IID"))
    return reduct_rows, pos_rows, default_rows, completion_rows


def evidence_manifest() -> list[dict[str, Any]]:
    rows = []
    driver_path = Path(__file__).resolve()
    inputs = [Path(__file__).resolve()] + [ROOT / path for path, _ in DATASETS.values()]
    inputs.extend([
        ROOT / "research_sprint_20261130/mechanism_verification_20261201/FEATURE_SCALING_MULTI_SEED.csv",
        ROOT / "research_sprint_20261130/mechanism_verification_20261201/FEATURE_BUDGET_COMPARABILITY.csv",
    ])
    inputs.append(ROOT / "research_sprint_20261130/raw/high_feature_pilot/manifest.json")
    historical = [Path("/home/user/lem2_runs/protocol_compare_20261128") / name for name in ("RUN_MANIFEST.json", "STATUS.json", "COMPLETENESS.csv", "FAILURES.csv", "MISSING.csv", "DATASETS.txt", "ORCHESTRATOR_LOG.jsonl")]
    historical.extend(Path("/home/user/lem2_runs/protocol_602020_20261130") / name for name in ("RUN_MANIFEST.json", "STATUS.json", "COMPLETENESS.csv", "FAILURES.csv", "MISSING.csv", "ORCHESTRATOR_LOG.jsonl"))
    for path in inputs + historical:
        if not path.is_file():
            continue
        normalized = path.as_posix()
        if path == driver_path:
            algorithm_source, analysis_source, provenance = ALGORITHM_COMMIT, analysis_commit(), "CONTROLLED_PILOT_DRIVER_ATTESTED"
        elif "protocol_compare_20261128" in normalized:
            algorithm_source, analysis_source, provenance = FOUR_COMMIT, "NOT_SEPARATELY_RECORDED", "HISTORICAL_PRE_FIX_RUN; revision from run manifest"
        elif "protocol_602020_20261130" in normalized:
            algorithm_source, analysis_source, provenance = OLD_COMMIT, "NOT_SEPARATELY_RECORDED", "HISTORICAL_PRE_FIX_RUN; checkout revision separately captured"
        elif path.name in {"FEATURE_SCALING_MULTI_SEED.csv", "FEATURE_BUDGET_COMPARABILITY.csv"}:
            algorithm_source, analysis_source, provenance = "MULTIPLE_ROW_LEVEL_COMMITS", "MULTIPLE_ROW_LEVEL_COMMITS", "HISTORICAL_ROW_LEVEL_PROVENANCE_IN_CSV"
        else:
            algorithm_source, analysis_source, provenance = "DATA_ONLY", "DATA_ONLY", "RAW_INPUT; no algorithm execution provenance"
        rows.append({"Artifact": str(path), "SHA256": sha256_file(path), "Bytes": path.stat().st_size, "Kind": "INPUT_READ_ONLY", "Algorithm_Source_Commit": algorithm_source, "Analysis_Code_Commit": analysis_source, "Provenance": provenance})
    for path in sorted(OUT.glob("*")):
        if path.is_file() and path.name not in {"EVIDENCE_MANIFEST.csv", "RUN_MANIFEST.json"}:
            rows.append({"Artifact": str(path), "SHA256": sha256_file(path), "Bytes": path.stat().st_size, "Kind": "GENERATED_OUTPUT", "Algorithm_Source_Commit": ALGORITHM_COMMIT, "Analysis_Code_Commit": analysis_commit(), "Provenance": "CONTROLLED_PILOT_OUTPUT"})
    return rows


def summarize_and_write(reduct_rows: list[dict[str, Any]], pos_rows: list[dict[str, Any]], default_rows: list[dict[str, Any]], feature_rows: list[dict[str, Any]], completion_rows: list[dict[str, Any]], execution_rows: list[dict[str, Any]], manifest: dict[str, Any], completion_report: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    begin_output_finalization(manifest)
    write_csv(OUT / "DEFAULT_CLASS_PAIRED_IMPACT.csv", default_rows)
    write_csv(OUT / "REDUCT_MECHANISM_RESULTS.csv", reduct_rows)
    write_csv(OUT / "REAL_DATASET_POS_ANALYSIS.csv", pos_rows)
    write_csv(OUT / "FEATURE_SCALING_PAIRED_RESULTS.csv", feature_rows)
    write_csv(OUT / "RESOURCE_EXECUTION_LOG.csv", execution_rows)
    (OUT / "PROTOCOL_COMPLETION_VERIFICATION.md").write_text(completion_report, encoding="utf-8")
    attestation_bytes = Path(manifest["host_git_attestation_source_path"]).read_bytes()
    require(sha256_bytes(attestation_bytes) == manifest["host_git_attestation_sha256"], "host Git attestation changed after verification")
    (OUT / "HOST_GIT_ATTESTATION.json").write_bytes(attestation_bytes)
    atomic_write_bytes(OUT / "RUN_MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False, default=str).encode("utf-8"))
    completed = [row for row in reduct_rows if row.get("accuracy_pct") not in (None, "")]
    hypotheses = [
        "# Research Hypothesis Evaluation", "",
        "## Confirmed in this controlled pilot", "",
        f"- Synthetic method fixtures passed: {sum(1 for r in default_rows if r.get('Evidence_Status') == 'DETERMINISTIC_SYNTHETIC_FIXTURE' and r.get('Status') == 'PASS')}/5. These verify order-sensitive legacy tie outcomes, deterministic fixed tie selection, numeric label type preservation, NoRule fallback, and one mixed-type conflict-tie case.",
        f"- Real pilot rows completed: {len(completed)} model-scenario rows across {len({r.get('Dataset') for r in completed})} datasets; seed={SEED}; protocol=NESTED_64_16_20; source rows and client assignment hashes are recorded.",
        f"- Same-B positive-region inclusion checks passed: {sum(1 for r in pos_rows if r.get('POS_Relation_Status') == 'VERIFIED_SAME_B')} summary rows; different-B R2 comparisons are descriptive and not used to assert inclusion.",
        "- R1 is a global-information research control and carries no federated privacy claim.",
        "", "## Descriptive observations", "",
    ]
    gap_rows = [row for row in default_rows if row.get("Scenario") == "FED_IID_MINUS_CENTRALIZED_GAP" and row.get("Policy") == "STANDARD_VOTING"]
    for row in gap_rows:
        hypotheses.append(f"- {row['Dataset']} Centralized/Fed IID gap: pre-fix={float(row['Old_Accuracy_Gap_pp']):.3f} pp, fixed={float(row['Fixed_Accuracy_Gap_pp']):.3f} pp, shift={float(row['Accuracy_Gap_Shift_pp']):+.3f} pp on a reconstructed seed-38 pilot with unchanged rules and support.")
    if reduct_rows:
        for dataset in sorted({r["Dataset"] for r in reduct_rows}):
            data = [r for r in reduct_rows if r["Dataset"] == dataset]
            by_mode = {}
            for mode in ("R0_ALL_FEATURES", "R1_SHARED_GLOBAL_REDUCT_CONTROL", "R2_LOCAL_EXACT_REDUCT"):
                vals = [r for r in data if r["Reduct_Mode"] == mode and r.get("accuracy_pct") not in (None, "")]
                if vals:
                    by_mode[mode] = {r["Scenario"]: round(float(r["accuracy_pct"]), 3) for r in vals}
            hypotheses.append(f"- {dataset}: Accuracy (percent) by mode/scenario = `{json.dumps(by_mode, sort_keys=True)}`. This is a seed-38 pilot, not a multi-seed estimate.")
    feature_detail = [r for r in feature_rows if r.get("Evidence_Status") == "REUSED_HISTORICAL_PAIRED_HASH_VERIFIED" and r.get("Feature_Mode") == "ALL_FEATURES" and r.get("Rule_Variant") == "A_ALL_RULES" and r.get("Conflict_Policy") == "STANDARD_VOTING"]
    for row in feature_detail:
        hypotheses.append(f"- Reused {row['Dataset']} {row['Scenario']} F{row['Small_Feature_Budget']} to F{row['Large_Feature_Budget']}: Conflict {float(row['Small_Conflict']):.3f}% to {float(row['Large_Conflict']):.3f}% (delta {float(row['Delta_Conflict']):+.3f} pp), Accuracy {float(row['Small_Accuracy']):.3f}% to {float(row['Large_Accuracy']):.3f}%, seed 38. This row is historical descriptive evidence.")
    for row in feature_rows:
        if row.get("Evidence_Status") == "NEW_CONTROLLED_PAIRED_F2_TO_FULL":
            hypotheses.append(f"- New same-version {row['Dataset']} {row['Scenario']} F2 to F{row['Large_Feature_Budget']}: Conflict changed by {float(row['Delta_Conflict']):+.3f} pp; Accuracy changed by {float(row['Delta_Accuracy']):+.3f} pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.")
    if feature_rows:
        paired = [r for r in feature_rows if r.get("Evidence_Status") == "REUSED_HISTORICAL_PAIRED_HASH_VERIFIED"]
        for dataset in sorted({r["Dataset"] for r in paired}):
            d = [r for r in paired if r["Dataset"] == dataset and r["Feature_Mode"] == "ALL_FEATURES" and r["Rule_Variant"] == "A_ALL_RULES" and r["Conflict_Policy"] == "STANDARD_VOTING"]
            deltas = [float(r["Delta_Conflict"]) for r in d if r.get("Delta_Conflict") not in (None, "")]
            if deltas:
                hypotheses.append(f"- Reused historical {dataset} ALL_FEATURES / A_ALL_RULES / STANDARD_VOTING pairs: mean Conflict change = {np.mean(deltas):.3f} percentage points across {len(deltas)} paired records; individual directions are retained in the CSV and no universal feature monotonicity is inferred.")
    hypotheses.extend([
        "", "## Not established", "",
        "- The real-data pilot does not establish a general Centralized-versus-Fed IID winner or explain the full 83-dataset historical accuracy gap.",
        "- Seed 38 does not establish a multi-seed feature-budget trend. Existing seeds 38-47 F6 rows are replication-only; higher-budget contrasts are principally seed 38.",
        "- Wine F13 Exact Reduct was not newly fit while 60/20/20 remained active; its R1/R2 arms are READY_NOT_SCHEDULED. Breast Cancer F30 Exact Reduct is READY_NOT_SCHEDULED above the documented 16-feature engine cap. Neither status is a timeout.",
        "- Missing feature budgets Wine F4/F8/F12 and Breast Cancer F4/F8/F16, alternative feature ordering, the 10-seed budget expansion, and additional algorithms remain READY_NOT_SCHEDULED. Reused historical Exact Reduct and GREEDY_POS rows remain separate from new ALL_FEATURES pairs.",
        "- F30 GREEDY_POS is retained as its own method and is not an Exact Minimum-cardinality Reduct result.",
        "- Historical #4 and 60/20/20 outputs remain pre-fix and are not reinterpreted as post-fix runs.",
    ])
    (OUT / "RESEARCH_HYPOTHESIS_EVALUATION.md").write_text("\n".join(hypotheses) + "\n", encoding="utf-8")
    four_snapshot = manifest.get("historical_completion_snapshot", {})
    p602_snapshot = four_snapshot.get("p602020", {})
    four_status_snapshot = four_snapshot.get("four_status", {})
    selected_queue_state = "verified drained" if four_snapshot.get("four_selected_queue_drained") else "drain not verified"
    registered_state = "complete" if four_snapshot.get("four_registered_scope_complete") else "incomplete"
    teacher = [
        "# Offline Teacher Report Draft: Controlled Mechanism Pilot", "",
        "**Status:** local controlled pilot; no publication or deployment. Historical #4 and 60/20/20 outputs retain their pre-fix code versions.", "",
        "## Previously verified correctness evidence", "", "The preceding correctness suite reported 15 passed. The confirmed defect was default-class tie selection that could depend on row/client insertion order, with numeric labels converted to strings in the legacy path. The correction is commit `272c94a`; #4 and 60/20/20 artifacts remain explicitly pre-fix. The earlier B07 fixed-attribute test verified Global POS is contained in the union of Local POS, with Global POS 5/10 and pooled Local POS 10/10 on the ten-object fixture.",
        "", "## Protocol completion", "", f"See `PROTOCOL_COMPLETION_VERIFICATION.md`: #4 selected {four_snapshot.get('four_selected_dataset_count', '?')} of {four_snapshot.get('four_registered_dataset_count', four_status_snapshot.get('datasets', '?'))} registered dataset IDs; selected-queue status is {selected_queue_state}, registered-scope status is {registered_state}. Persisted STATUS reports {four_status_snapshot.get('complete_datasets', '?')}/{four_status_snapshot.get('datasets', '?')} datasets and {four_status_snapshot.get('missing_models', '?')} missing model records. PID 1839 is {four_snapshot.get('pid_1839_state', 'NOT_RECORDED')}; its disappearance is interpreted only from the scheduler log evidence, not PID absence alone. 60/20/20 persisted status is {p602_snapshot.get('persisted_status', {}).get('complete_datasets', '?')}/{p602_snapshot.get('persisted_status', {}).get('datasets', '?')} datasets; checkout commit `{p602_snapshot.get('repo_head', 'NOT_RECORDED')}`, pre-fix expected `{OLD_COMMIT}`.",
        "", "## Default Class control", "", "The old-versus-fixed comparison reuses one R0 rule induction and its support context. Real-data rows are reconstructed seed-38 controlled pilots, not exact historical replay. Synthetic fixtures isolate tie order, numeric label type, no-rule fallback and conflict tie resolution.", "",
        "| Dataset | Scenario | Reduct mode | Accuracy (%) | Coverage (%) | Conflict (%) | Rule count | Status |", "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in reduct_rows:
        if row.get("accuracy_pct") in (None, ""):
            teacher.append(f"| {row.get('Dataset')} | {row.get('Scenario')} | {row.get('Reduct_Mode')} |  |  |  |  | {row.get('Status')} |")
        else:
            teacher.append(f"| {row.get('Dataset')} | {row.get('Scenario')} | {row.get('Reduct_Mode')} | {float(row.get('accuracy_pct')):.3f} | {float(row.get('coverage_pct')):.3f} | {float(row.get('overall_conflict_pct')):.3f} | {row.get('Rule_Count')} | {row.get('Status', 'COMPLETED')} |")
    teacher.extend(["", "Accuracy and conflict are from a single seed-38 pilot and are not population-level claims.", "", "## Local and global positive regions", "", "`REAL_DATASET_POS_ANALYSIS.csv` tests `global POS(B) is a subset of the union of local POS_c(B)` only when B is identical. R2 uses different local reducts and is explicitly marked descriptive across different B.", "", "## Feature scaling evidence", "", "Reused seed-38 ALL_FEATURES pairs show Wine Fed IID Conflict fell from 47.222% at F6 to 22.222% at F13; Breast Cancer Fed IID Conflict rose from 4.425% at F6 to 17.699% at F12 and 18.584% at F30. No new Wine F13 Exact Reduct was scheduled while 60/20/20 was active; Breast Cancer Exact Reduct F30 exceeds the documented engine cap. Its separate GREEDY_POS row is not an Exact Reduct result. These are dataset- and seed-specific observations, with no universal feature-conflict direction claimed."])
    for row in feature_rows:
        if row.get("Evidence_Status") == "NEW_CONTROLLED_PAIRED_F2_TO_FULL":
            teacher.append(f"- New fixed-version {row['Dataset']} {row['Scenario']} F2-to-F{row['Large_Feature_Budget']} pair: Accuracy {float(row['Small_Accuracy']):.3f}% to {float(row['Large_Accuracy']):.3f}%; Coverage {float(row['Small_Coverage']):.3f}% to {float(row['Large_Coverage']):.3f}%; Conflict {float(row['Small_Conflict']):.3f}% to {float(row['Large_Conflict']):.3f}% (delta {float(row['Delta_Conflict']):+.3f} pp).")
    teacher.extend(["", "## Provenance", "", "Pilot rows carry source row hashes, split hashes, client assignment hashes, cutpoint hashes, algorithm source commit `" + ALGORITHM_COMMIT + "`, and analysis-driver commit/hash/blob attestation in `RUN_MANIFEST.json`. R1 uses global information as a research control and has no federated privacy claim."])
    (OUT / "TEACHER_REPORT_DRAFT.md").write_text("\n".join(teacher) + "\n", encoding="utf-8")
    (OUT / "WEEKLY_RESEARCH_REPORT.md").write_text("# Weekly Research Report: Mechanism Verification\n\n" + "\n".join(hypotheses[1:]) + "\n\n## Pilot execution\n\n" + json.dumps({"completion": completion_rows, "feature_scaling_completion": manifest.get("feature_scaling_completion_by_dataset", []), "model_rows": len(reduct_rows), "pos_rows": len(pos_rows), "default_rows": len(default_rows), "feature_rows": len(feature_rows), "execution_events": len(execution_rows)}, indent=2) + "\n\nSee `TEACHER_REPORT_DRAFT.md`, `PROTOCOL_COMPLETION_VERIFICATION.md`, and the CSV evidence files for row-level provenance.\n", encoding="utf-8")
    rows = evidence_manifest()
    write_csv(OUT / "EVIDENCE_MANIFEST.csv", rows)


def main() -> int:
    global OUT, ACTIVE_MANIFEST
    parser = argparse.ArgumentParser(description="Resource-aware controlled mechanism pilot; never writes historical runs.")
    parser.add_argument("--preflight", action="store_true", help="Read-only completion/resource audit, synthetic checks, splits and feature reuse; no model induction.")
    parser.add_argument("--run", action="store_true", help="Run one sequential seed-38 pilot if resource gate passes.")
    parser.add_argument("--output-dir", help="New empty attempt directory; existing output is never overwritten.")
    args = parser.parse_args()
    if args.preflight == args.run:
        parser.error("Choose exactly one of --preflight or --run")
    attempt_time = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    phase_name = "preflight" if args.preflight else "pilot"
    OUT = Path(args.output_dir).resolve() if args.output_dir else (Path(__file__).resolve().parent / "runs" / f"{phase_name}_{attempt_time}")
    if OUT.exists() and any(OUT.iterdir()):
        raise FileExistsError(f"Refusing to overwrite existing attempt output directory: {OUT}")
    attestation = verify_driver_attestation()
    OUT.mkdir(parents=True, exist_ok=True)
    completion_report, completion_snapshot = protocol_completion()
    check_rows = self_test()
    setups = {name: case_setup(name) for name in DATASETS}
    feature_rows = feature_scaling_reuse()
    initial_resource = resource_snapshot()
    allowed, gate_status = gate(initial_resource)
    execution_rows = [{"Phase": "PRE-FLIGHT", "Stage": "RESOURCE_GATE", "Observed_UTC": initial_resource["observed_utc"], "Gate": gate_status, "Resource_JSON": json.dumps(initial_resource, sort_keys=True), "Status": "PASS" if allowed else "READY_NOT_SCHEDULED"}]
    manifest: dict[str, Any] = {
        "run_id": OUT.name, "output_directory": str(OUT),
        "created_utc": now_utc(), "analysis_branch": "research/controlled-mechanisms-20261201",
        "analysis_code_commit": attestation["commit"], "analysis_driver_sha256": attestation["sha256"], "analysis_driver_blob_oid": attestation["git_blob_oid"], "analysis_driver_path": attestation["path"],
        "host_git_attestation": json.loads(attestation["host_git_attestation"]), "host_git_attestation_sha256": attestation["host_git_attestation_sha256"], "host_git_attestation_source_path": attestation["host_git_attestation_source_path"],
        "algorithm_source_commit": ALGORITHM_COMMIT, "algorithm_source_verification": attestation["algorithm_source_verification"],
        "algorithm_source_files_sha256": json.loads(attestation["algorithm_source_files_sha256"]),
        "legacy_default_class_commit": OLD_COMMIT, "historical_runs_commit": "21ce17d5f35b69c0d99262d41276892a32d66d89",
        "scope": {"datasets": list(DATASETS), "seed": SEED, "protocol": "NESTED_64_16_20", "clients": 3, "scenario": "CENTRALIZED/FED_IID", "feature_mode": "ALL_FEATURES/EXACT_REDUCT/GREEDY_POS_SEPARATE", "feature_order_policy": "SOURCE_ORDER_FIXED; ALTERNATIVE_ORDER_NOT_SCHEDULED", "policy": "STANDARD_VOTING", "variant": "A_ALL_RULES", "new_model_build_calls_max": 8, "high_dim_exact": "F30_ALWAYS_BLOCKED; FEATURE_COUNT_GT_4_BLOCKED_WHILE_602020_ACTIVE", "minimum_feature_scaling_pair": "F2_TO_FULL_ALL_FEATURES_FIXED_VERSION", "feature_budgets_remaining_ready_not_scheduled": {"Wine": [4, 8, 12], "Breast Cancer": [4, 8, 16], "alternative_ordering": True, "multi_seed_expansion": True}},
        "sources": {name: {"path": str(setup["source"]), "sha256": setup["source_sha256"], "features": setup["features"], "split_hash": setup["split_hash"], "train_row_hash": setup["train_hash"], "test_row_hash": setup["test_hash"], "client_partition_hash": setup["partition_hash"], "train_rows": len(setup["train"]), "test_rows": len(setup["test"]), "client_rows": {client: len(frame) for client, frame in setup["clients"].items()}} for name, setup in setups.items()},
        "historical_completion_snapshot": completion_snapshot,
        "resource_initial": initial_resource,
        "checkpoint_policy": {"journal": "BUILD_CHECKPOINT.jsonl", "progress_snapshots": ["RESOURCE_EXECUTION_LOG.csv", "RUN_MANIFEST.json"], "write_semantics": "APPEND_ONLY_JOURNAL_AND_ATOMIC_SNAPSHOTS", "model_object_resume": "NOT_IMPLEMENTED; checkpoint preserves per-build state and audit trail"},
        "new_training_started": False,
        "feature_scaling_reuse_rows": len(feature_rows),
        "preflight_checks": check_rows,
    }
    if args.preflight:
        manifest["status"] = "PREFLIGHT_PASS_READY" if allowed else "READY_NOT_SCHEDULED"
        summarize_and_write([], [], synthetic_rows(), feature_rows, [], execution_rows, manifest, completion_report)
        publish_terminal_manifest(OUT, manifest)
        print(json.dumps({"status": manifest["status"], "resource_gate": gate_status, "preflight_checks": check_rows, "feature_reuse_rows": len(feature_rows), "output": str(OUT)}, indent=2))
        return 0
    if not allowed:
        manifest["status"] = "READY_NOT_SCHEDULED"
        summarize_and_write([], [], synthetic_rows(), feature_rows, [{"Dataset": name, "Status": "READY_NOT_SCHEDULED_RESOURCE_GATE"} for name in DATASETS], execution_rows, manifest, completion_report)
        publish_terminal_manifest(OUT, manifest)
        print(json.dumps({"status": manifest["status"], "resource_gate": gate_status, "output": str(OUT)}, indent=2))
        return 0
    ACTIVE_MANIFEST = manifest
    manifest["status"] = "RUNNING"
    checkpoint_active_run(execution_rows, {"event_type": "RUN_STARTED", "gate": gate_status})
    reduct_rows, pos_rows, default_rows, completion_rows = run_pilot(execution_rows)
    default_rows = append_accuracy_gap_rows(default_rows)
    new_feature_rows, feature_completion = run_minimum_feature_scaling_pilot(execution_rows, reduct_rows)
    feature_rows.extend(new_feature_rows)
    manifest["new_training_started"] = any(row.get("Status") in {"STARTED", "COMPLETED", "FAILED"} for row in execution_rows if row.get("Phase") == "MODEL_BUILD")
    def mechanism_state_is_complete_or_explicitly_deferred(state: str) -> bool:
        return (
            state == "R0_R1_R2_COMPLETE"
            or state.startswith("R0_COMPLETE_R1_R2_READY_NOT_SCHEDULED")
            or state.startswith("R0_COMPLETE_READY_NOT_SCHEDULED")
            or state.startswith("R0_R2_COMPLETE_R1_READY_NOT_SCHEDULED")
        )
    mechanism_complete = bool(completion_rows) and all(mechanism_state_is_complete_or_explicitly_deferred(str(row["Status"])) for row in completion_rows)
    feature_complete = bool(feature_completion) and all(row["Status"] == "F2_TO_FULL_PAIRED_COMPLETE" for row in feature_completion)
    feature_resource_blocked = bool(feature_completion) and all(row["Status"] in {"F2_TO_FULL_PAIRED_COMPLETE", "READY_NOT_SCHEDULED_RESOURCE_GATE"} for row in feature_completion) and any(row["Status"] == "READY_NOT_SCHEDULED_RESOURCE_GATE" for row in feature_completion)
    if mechanism_complete and feature_complete:
        manifest["status"] = "PILOT_COMPLETED_WITH_DECLARED_RESOURCE_BLOCKS"
    elif mechanism_complete and feature_resource_blocked:
        manifest["status"] = "PILOT_MECHANISM_COMPLETE_FEATURE_SCALING_RESOURCE_BLOCKED"
    else:
        manifest["status"] = "PILOT_PARTIAL_OR_BLOCKED"
    manifest["completion_by_dataset"] = completion_rows
    manifest["feature_scaling_completion_by_dataset"] = feature_completion
    manifest["execution_summary"] = {"model_build_events": sum(1 for row in execution_rows if row.get("Phase") == "MODEL_BUILD" and row.get("Status") == "COMPLETED"), "failed_or_blocked_events": [row for row in execution_rows if row.get("Phase") == "MODEL_BUILD" and row.get("Status") not in {"COMPLETED", "STARTED"}]}
    intended_terminal_status = manifest["status"]
    begin_output_finalization(manifest)
    checkpoint_active_run(execution_rows, {"event_type": "PILOT_FINALIZATION_STARTED", "intended_terminal_status": intended_terminal_status})
    summarize_and_write(reduct_rows, pos_rows, default_rows, feature_rows, completion_rows, execution_rows, manifest, completion_report)
    publish_terminal_manifest(OUT, manifest)
    print(json.dumps({"status": manifest["status"], "completion_by_dataset": completion_rows, "feature_scaling_completion": feature_completion, "reduct_rows": len(reduct_rows), "pos_rows": len(pos_rows), "default_rows": len(default_rows), "feature_rows": len(feature_rows), "execution_events": len(execution_rows), "output": str(OUT)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
