"""Configuration-driven experiments with verified, content-addressed resume."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product
from pathlib import Path
import csv
import importlib.metadata
import json
import platform
import time
import traceback
import numpy as np
from .algorithms import make_backend
from .aggregation import aggregate, conflict_metrics
from .datasets import load_dataset
from .evaluation import evaluate
from .inference import predict
from .io import digest, encode, file_sha, write_json
from .partitioning import split_data, validate_partition
from .preprocessing import SharedPreprocessor

ROOT = Path(__file__).resolve().parents[1]

def resolve(path):
    path = Path(path).expanduser()
    return path if path.is_absolute() else ROOT / path

def code_fingerprint():
    return digest({str(p.relative_to(ROOT)): file_sha(p)
                   for p in sorted((ROOT / "federated_prism").rglob("*.py"))})

def task_fingerprint(task):
    return digest({"schema": 1, "task": task, "data": file_sha(resolve(task["dataset"]["csv_path"])),
                   "partition": file_sha(resolve(task["partition_path"])) if task.get("partition_path") else None,
                   "code": code_fingerprint(), "python": platform.python_version(),
                   "packages": {p: importlib.metadata.version(p) for p in ("numpy", "pandas", "scikit-learn", "scipy")}})

def write_csv(path, rows, fields=None):
    path = Path(path)
    fields = fields or list(dict.fromkeys(k for row in rows for k in row))
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: encode(v) if isinstance(v, (list, dict)) else v for k, v in row.items()} for row in rows)
    temp.replace(path)

def read_cache(folder, fingerprint):
    try:
        completion = json.loads((folder / "completion.json").read_text())
        if completion["fingerprint"] != fingerprint:
            return None
        if not all(file_sha(folder / name) == value for name, value in completion["artifacts"].items()):
            return None
        return json.loads((folder / "result.json").read_text())
    except (OSError, ValueError, KeyError):
        return None

def majority(y):
    counts = y.astype(str).value_counts().to_dict()
    return sorted(counts, key=lambda label: (-counts[label], label))[0]

def train_evaluate(X, y, indices, *, bins, method, backend, parameters):
    frames = [X.iloc[part].reset_index(drop=True) for part in indices["clients"]]
    targets = [y.iloc[part].reset_index(drop=True) for part in indices["clients"]]
    prep = SharedPreprocessor(bins, method).fit(frames)
    exports = []
    for frame, target in zip(frames, targets):
        model = make_backend(backend, parameters)
        if not model.supports_common_rules:
            raise ValueError("This Union experiment requires a lossless common rule export")
        model.fit_local(prep.transform(frame), target, preprocessing=prep.metadata)
        exports.append(model.export_rules())
    rules, records = aggregate(exports, prep.metadata["fingerprint"])
    fallback = majority(y.iloc[indices["train"]])
    test = prep.transform(X.iloc[indices["test"]])
    truth = y.iloc[indices["test"]].to_numpy()
    predictions, matched, rule_ids = predict(test, rules, fallback)
    metrics, target_coverage = evaluate(test, truth, rules, predictions, sorted(y.unique()))
    conflicts, evidence = conflict_metrics(rules, records, prep.metadata["fingerprint"])
    local = []
    for cid, (export, target) in enumerate(zip(exports, targets)):
        lp, lm, _ = predict(test, export.common_rules, majority(target))
        local.append({"client_id": cid, "training_rows": len(target),
                      "test_rows": len(test), "local_accuracy": float((lp == truth).mean()),
                      "fallback_rows": int((~lm).sum()), "fallback_class": majority(target),
                      "evaluation_scope": "shared held-out test"})
    return {"metrics": {**metrics, **conflicts, "global_fallback": fallback,
                        "global_rules": len(rules), "local_rules_total": sum(len(e.common_rules) for e in exports),
                        "client_sizes": list(map(len, frames)),
                        "local_mean_accuracy_shared_test": float(np.mean([v["local_accuracy"] for v in local]))},
            "rules": records, "local_exports": [{"client_id": i, "native": e.native, "metadata": e.metadata}
                                               for i, e in enumerate(exports)],
            "local_metrics": local, "preprocessing": prep.metadata,
            "conflicts": evidence, "target_coverage": target_coverage,
            "predictions": [{"test_index": row, "true": a, "predicted": b,
                             "global_rule_id": int(rid), "rule_matched": bool(hit)}
                            for row, a, b, rid, hit in zip(indices["test"], truth, predictions, rule_ids, matched)]}

def run_task(task, output):
    started = time.monotonic()
    fp = task_fingerprint(task)
    folder = resolve(output) / fp
    cached = read_cache(folder, fp)
    if cached is not None:
        return {**cached, "cache_reused": True, "seconds_this_run": time.monotonic() - started}
    dataset = task["dataset"]
    X, y, provenance = load_dataset(dataset["name"], None,
        csv_path=resolve(dataset["csv_path"]), target_column=dataset.get("target_column", "target"),
        drop_columns=dataset.get("drop_columns", []))
    for column in dataset.get("categorical_columns", []):
        if column not in X:
            raise ValueError(f"Unknown categorical column: {column}")
        X[column] = X[column].astype(str)
    if task.get("partition_path"):
        indices = json.loads(resolve(task["partition_path"]).read_text())
        indices = validate_partition(indices, len(X), task["clients"])
        if len(indices["train"]) != int(len(X) * task["train_fraction"]):
            # train_test_split rounds the held-out count up, leaving floor(n*f).
            raise ValueError("Imported partition does not match configured train fraction")
    else:
        _, _, indices = split_data(X, y, clients=task["clients"], test_size=1-task["train_fraction"],
                                   seed=task["seed"], stratify=task["stratify"])
    artifacts = train_evaluate(X, y, indices, bins=task["bins"], method=task["method"],
                              backend=task["backend"], parameters=task["parameters"])
    result = {"fingerprint": fp, "dataset": dataset["name"],
              **{k: task[k] for k in ("clients", "bins", "method", "seed", "backend", "train_fraction")},
              **artifacts.pop("metrics"), "status": "SUCCESS", "cache_reused": False,
              "seconds_this_run": time.monotonic() - started, "result_dir": str(folder)}
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for name, data in {"task": task, "data_provenance": provenance, "partition": indices,
                       **{k: v for k, v in artifacts.items() if k not in ("predictions", "target_coverage")},
                       "result": result}.items():
        path = folder / (name + ".json")
        write_json(path, data)
        files.append(path.name)
    for name in ("predictions", "target_coverage"):
        path = folder / (name + ".csv")
        write_csv(path, artifacts[name])
        files.append(path.name)
    write_json(folder / "completion.json", {"fingerprint": fp, "artifacts": {n: file_sha(folder/n) for n in files}})
    return result

def expand_config(config):
    allowed = {"datasets", "clients", "bins", "seeds", "train_fractions", "backends", "methods",
               "workers", "stratify", "parameters", "output_dir", "partition_path"}
    if set(config) - allowed:
        raise ValueError(f"Unknown configuration fields: {sorted(set(config)-allowed)}")
    for key in ("datasets", "clients", "bins", "seeds", "train_fractions", "backends", "methods"):
        if not isinstance(config.get(key), list) or not config[key]:
            raise ValueError(f"{key} must be a nonempty list")
    if type(config.get("workers", 1)) is not int or config.get("workers", 1) < 1:
        raise ValueError("workers must be a positive integer")
    tasks = []
    for dataset, clients, bins, seed, fraction, backend, method in product(*(config[k] for k in (
            "datasets", "clients", "bins", "seeds", "train_fractions", "backends", "methods"))):
        if type(clients) is not int or clients < 2 or type(bins) is not int or bins < 2:
            raise ValueError("clients and bins must be integers >= 2")
        if type(seed) is not int or not 0 < fraction < 1:
            raise ValueError("Invalid seed or train fraction")
        if backend not in ("custom", "github") or method not in ("equal_width", "histogram_equalization"):
            raise ValueError("Unknown backend or preprocessing method")
        if not isinstance(dataset, dict) or not dataset.get("name") or not dataset.get("csv_path"):
            raise ValueError("Each dataset needs name and explicit csv_path")
        tasks.append(dict(dataset=dataset, clients=clients, bins=bins, seed=seed, train_fraction=fraction,
                          backend=backend, method=method, stratify=config.get("stratify", False),
                          parameters=config.get("parameters", {}).get(backend, {}),
                          partition_path=config.get("partition_path")))
    if len({encode(t) for t in tasks}) != len(tasks):
        raise ValueError("Duplicate experiment tasks are not allowed")
    return tasks

def run(config_path):
    config = json.loads(resolve(config_path).read_text(encoding="utf-8"))
    tasks = expand_config(config)
    output = config.get("output_dir", "results")
    resolve(output).mkdir(parents=True, exist_ok=True)
    started, successes, failures, rows = time.monotonic(), 0, 0, []
    print(f"total={len(tasks)} completed=0 failed=0 elapsed=0s ETA=unknown", flush=True)
    def consume(task, future=None):
        nonlocal successes, failures
        try:
            row = future.result() if future else run_task(task, output)
            successes += 1
        except Exception as error:
            failures += 1
            row = {"status": "FAILED", "task": task, "error": f"{type(error).__name__}: {error}"}
            write_json(resolve(output)/("failure_"+digest(task)+".json"), {**row, "traceback": traceback.format_exc()})
        rows.append(row)
        finished = successes + failures
        elapsed = time.monotonic() - started
        # Two completions are the minimum; cache hits are not training-time evidence.
        timed = [r["seconds_this_run"] for r in rows if r["status"] == "SUCCESS" and not r.get("cache_reused")]
        eta = f"{elapsed/finished*(len(tasks)-finished):.1f}s" if len(timed) >= 2 else "unknown"
        print(f"total={len(tasks)} completed={successes} failed={failures} elapsed={elapsed:.1f}s ETA={eta}", flush=True)
    if config.get("workers", 1) == 1:
        for task in tasks:
            consume(task)
    else:
        with ProcessPoolExecutor(max_workers=config["workers"]) as pool:
            futures = {pool.submit(run_task, task, output): task for task in tasks}
            for future in as_completed(futures):
                consume(futures[future], future)
    rows.sort(key=lambda row: encode(row.get("task", row.get("fingerprint"))))
    write_csv(resolve(output)/"summary.csv", rows)
    write_json(resolve(output)/"progress.json", {"total": len(tasks), "completed": successes, "failed": failures,
                                                "elapsed_seconds": time.monotonic()-started})
    return 1 if failures else 0
