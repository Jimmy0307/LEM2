"""Run a complete, auditable federated PRISM simulation."""
import argparse
import hashlib
import json
import time
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
from config import Config
from datasets import load_dataset
from splitter import split_data
from client import Client
from server import Server
from metrics import evaluate
from inference import predict
from backends import backend_information, backend_tag

def _saved_partition(X, y, indices, clients):
    """Replay explicitly saved cleaned positional indices, validating the full partition."""
    train, test, parts = indices['train'], indices['test'], indices['clients']
    flat = [i for part in parts for i in part]
    all_rows = train + test
    if (any(type(i) is not int for i in all_rows + flat) or len(parts) != clients
            or any(not part for part in parts) or not train or not test
            or len(set(all_rows)) != len(all_rows) or set(all_rows) != set(range(len(X)))
            or len(set(flat)) != len(flat) or set(flat) != set(train)):
        raise ValueError('Saved split is not a disjoint, complete train/test/client partition')
    local = [(X.iloc[part].reset_index(drop=True), y.iloc[part].reset_index(drop=True)) for part in parts]
    return local, (X.iloc[test].reset_index(drop=True), y.iloc[test].reset_index(drop=True)), indices


def run(config, verbose=True, split_indices=None):
    """Keep global inference unchanged; evaluate locals on the same held-out test.

    All models use training-derived global bins. Each local model falls back to
    its own training majority (lexicographic ties); global fallback is unchanged.
    source_row is a positional index after complete-case deletion/reset, not an
    original CSV row number. Existing calls and global result fields are retained.
    split_indices can replay an explicitly saved, validated partition for comparisons.
    """
    started = time.perf_counter()
    X, y, provenance = load_dataset(config.dataset, config.data_dir, config.csv_path, config.target_column, config.drop_columns)
    backend = backend_information(config)
    if split_indices is None:
        local, (X_test, y_test), indices = split_data(X, y, config.clients,
            config.test_size, config.seed, config.stratify)
    else:
        local, (X_test, y_test), indices = _saved_partition(X, y, split_indices, config.clients)
    clients = [Client(i, a, b, min_coverage=config.min_coverage, prism_backend=config.prism_backend,
        github_min_coverage=config.github_min_coverage, github_min_prob=config.github_min_prob)
        for i, (a, b) in enumerate(local)]
    server = Server(config.bins)
    statistics = [c.statistics() for c in clients]
    shared_bins = server.prepare(statistics)
    local_rules = [c.learn(shared_bins) for c in clients]
    server.aggregate(local_rules)
    predictions, matched, rule_ids = server.predict(X_test)
    result = evaluate(y_test, predictions, matched, sorted(y.unique()))
    binned_test = shared_bins.transform(X_test)
    local_results, local_predictions = [], []
    for client in clients:
        counts = client.y.astype(str).value_counts().to_dict()
        fallback = sorted(counts, key=lambda label: (-counts[label], label))[0]
        pred, covered, ids = predict(binned_test, client.model.rules, fallback)
        item = evaluate(y_test, pred, covered, sorted(y.unique()))
        item.update({"client_id": client.client_id, "training_rows": len(client.y),
                     "training_class_counts": counts, "majority_class": fallback,
                     "number_of_rules": len(client.model.rules),
                     "mean_conditions_per_rule": float(np.mean([len(r.conditions) for r in client.model.rules])) if client.model.rules else None,
                     "mean_conditions_status": "defined" if client.model.rules else "undefined_no_rules",
                     "unresolved": client.model.unresolved,
                     "stop_reasons": client.model.stop_reasons,
                     "candidate_statistics": client.model.candidate_statistics})
        local_results.append(item)
        local_predictions.append(pd.DataFrame({"client_id": client.client_id,
            "source_row": indices["test"], "true": y_test, "predicted": pred,
            "rule_matched": covered, "rule_id": ids}))
    local_mean = float(np.mean([item["balanced_accuracy"] for item in local_results]))
    result.update({"number_of_rules": len(server.rules), "local_rule_counts": [len(r) for r in local_rules],
        "client_sizes": [len(c.y) for c in clients], "unresolved_local_positives": [c.model.unresolved for c in clients],
        "local_stop_reasons": [c.model.stop_reasons for c in clients],
        "majority_class": server.majority_class, "provenance": provenance,
        "cleaned_data_sha256": hashlib.sha256(pd.util.hash_pandas_object(
            pd.concat([X,y], axis=1), index=True).values.tobytes()).hexdigest(),
        "config": {k: str(v) if hasattr(v, "__fspath__") else v for k, v in asdict(config).items()},
        "split_indices": indices})
    result.update({"algorithm": "PRISM", "backend": backend, "local_evaluation": local_results,
        "local_mean_balanced_accuracy": local_mean,
        "global_minus_local_mean": result["balanced_accuracy"] - local_mean,
        "mean_conditions_per_rule": float(np.mean([len(r.conditions) for r in server.rules])) if server.rules else None,
        "mean_conditions_status": "defined" if server.rules else "undefined_no_rules",
        "evaluation_protocol": {"test_set": "same global held-out test for global and every local model",
            "bins": "shared global bins fitted on training clients only",
            "local_fallback": "local training majority; lexicographic label ties",
            "global_fallback": "global training majority; lexicographic label ties",
            "local_mean": "equal weight per client",
            "backend": backend['name'], "active_parameters": backend['active_parameters'],
            "min_coverage": config.min_coverage, "min_coverage_applies_to": "custom",
            "custom_min_coverage": config.min_coverage,
            "split_origin": "saved_indices" if split_indices is not None else "splitter_seed",
            "support_threshold": backend['support_scope'],
            "source_row": "zero-based position after complete-case deletion and index reset; not original CSV row"},
        "training_class_counts": y.iloc[indices["train"]].value_counts().to_dict(),
        "test_class_counts": y_test.value_counts().to_dict(),
        "duration_seconds": time.perf_counter() - started})
    config.output_dir.mkdir(parents=True, exist_ok=True)
    boundaries = {c: edges.tolist() for c, edges in shared_bins.boundaries.items()}
    (config.output_dir / "bins.json").write_text(json.dumps(boundaries, indent=2), encoding="utf-8")
    rules = [{"conditions": list(r.conditions), "class": r.label, "local_support_first_occurrence": r.support} for r in server.rules]
    (config.output_dir / "rules.json").write_text(json.dumps(rules, indent=2), encoding="utf-8")
    (config.output_dir / "rules.txt").write_text("\n".join(r.text(boundaries) for r in server.rules), encoding="utf-8")
    pd.DataFrame({"source_row": indices["test"], "true": y_test, "predicted": predictions,
                  "rule_matched": matched, "rule_id": rule_ids}).to_csv(config.output_dir / "predictions.csv", index=False)
    pd.concat(local_predictions, ignore_index=True).to_csv(config.output_dir / "local_predictions.csv", index=False)
    local_records = [{"client_id": c.client_id, "majority_class": item["majority_class"],
        "rules": [{"conditions": list(r.conditions), "class": r.label,
                   "local_support_first_occurrence": r.support} for r in c.model.rules]}
        for c, item in zip(clients, local_results)]
    (config.output_dir / "local_rules.json").write_text(json.dumps(local_records, indent=2), encoding="utf-8")
    origins = {}
    for client, learned in zip(clients, local_rules):
        for rule in learned:
            origins.setdefault(rule.key(), []).append(client.client_id)
    (config.output_dir / "rule_sources.json").write_text(json.dumps([
        {"rule_id": i, "source_clients": list(dict.fromkeys(origins[r.key()]))}
        for i, r in enumerate(server.rules)], indent=2), encoding="utf-8")
    details = {"backend": backend, "clients": [
        {"client_id": c.client_id, "backend": config.prism_backend,
         "details": getattr(c.model, 'details', {}),
         "unresolved_scope": "remaining target positives after class induction; upstream may remove negatives" if config.prism_backend == 'github' else "remaining target positives after stopping a class"}
        for c in clients],
        "global_rule_origins": [{"rule_id": i, "occurrences": [
            {"client_id": c.client_id, "local_rule_id": j}
            for c in clients for j, local_rule in enumerate(c.model.rules) if local_rule.key() == rule.key()]}
            for i, rule in enumerate(server.rules)]}
    (config.output_dir / 'backend_details.json').write_text(json.dumps(details, indent=2), encoding='utf-8')
    # Metrics is published last, after global/local evidence is saved.
    temporary = config.output_dir / "metrics.json.tmp"
    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temporary.replace(config.output_dir / "metrics.json")
    if verbose:
        print(f"Dataset: {config.dataset} | Clients: {config.clients} | Bins: {config.bins} | Seed: {config.seed}")
        print(f"Train: {sum(result['client_sizes'])} | Test: {len(y_test)} | Client sizes: {result['client_sizes']}")
        print(f"Number of Rules: {len(server.rules)}")
        print(f"Coverage: {result['coverage']:.4f} ({result['coverage']:.2%})")
        print(f"Balanced Accuracy: {result['balanced_accuracy']:.4f}")
        print(f"Accuracy: {result['accuracy']:.4f} | Backend: {backend_tag(config)}")
        print("Confusion Matrix (rows=true, columns=predicted):")
        print(pd.DataFrame(result["confusion_matrix"], index=result["labels"], columns=result["labels"]))
        print(f"Unresolved local positives: {result['unresolved_local_positives']}")
        print(f"Local mean BA: {local_mean:.4f} | Global minus local mean: {result['global_minus_local_mean']:+.4f}")
    return result

def main():
    """Run an explicitly specified headered CSV with any experiment name."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="breast_cancer", help="Experiment name only; any name is allowed")
    parser.add_argument("--csv", required=True, help="Headered CSV path; relative paths use the project directory")
    parser.add_argument("--target", default="target", help="Actual label column in the CSV")
    parser.add_argument("--drop-columns", nargs="*", default=[], help="Explicit columns to exclude; all must exist")
    parser.add_argument("--clients", type=int, choices=[2, 3, 4, 5], default=3)
    parser.add_argument("--bins", type=int, default=4)
    parser.add_argument("--min-coverage", type=int, default=1)
    parser.add_argument('--prism-backend', choices=['custom', 'github'], default='custom')
    parser.add_argument('--github-min-coverage', type=int, default=10)
    parser.add_argument('--github-min-prob', type=float, default=.75)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stratify", action="store_true")
    parser.add_argument("--output", type=str, default=None)
    args = parser.parse_args()
    config = replace(Config(), csv_path=args.csv, target_column=args.target, drop_columns=tuple(args.drop_columns), dataset=args.dataset, clients=args.clients, bins=args.bins,
                     seed=args.seed, stratify=args.stratify, min_coverage=args.min_coverage,
                     prism_backend=args.prism_backend, github_min_coverage=args.github_min_coverage,
                     github_min_prob=args.github_min_prob)
    if args.output:
        config = replace(config, output_dir=Path(args.output))
    else:
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        config = replace(config, output_dir=config.output_dir / f'{config.dataset}_{backend_tag(config)}_{stamp}')
    run(config)

if __name__ == "__main__":
    main()
