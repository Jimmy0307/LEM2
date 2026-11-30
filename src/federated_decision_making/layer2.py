"""Controlled comparison lane. Native adapters and historical artifacts are untouched."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from .api import Capabilities, FitRequest, validate_request
from .runner import Case, _split, write_checkpoint
from .batch import load_manifest
from .evaluation import scores

ALGORITHMS = ("lem2", "prism", "ripper_corrected")
LEGACY_ALGORITHMS = ("ripper_prototype",)
FEATURE_MODES = ("ALL_FEATURES", "REDUCT")
EXPERIMENTAL_FEATURE_MODES = ("GREEDY_POS",)
VARIANTS = ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK")
# No-match fallback. SHARED_MAJORITY is the historical contract for every arm and is
# never written into options (old run_ids stay valid). NATIVE_RIPPER_DEFAULT is an
# explicit, separately identified RIPPER arm: ordered RIPPER learns no rules for its
# default class, so the shared pooled majority can silently replace "everything else".
DEFAULT_CLASS_POLICIES = ("SHARED_MAJORITY", "NATIVE_RIPPER_DEFAULT")
# ripper_prototype is excluded: its native default tie order follows value_counts row order.
RIPPER_ALGORITHMS = ("ripper_corrected",)
SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")
FULL19 = (
    "dataset", "seed", "distribution", "dirichlet_alpha", "split_mode", "system",
    "client_count", "selection_policy", "train_rows", "test_rows", "rule_count",
    "no_match_count", "covered_count", "test_coverage_pct", "true_in_candidate_count",
    "candidate_coverage_pct", "accuracy_pct", "balanced_accuracy_pct", "conflict_rate_pct",
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def engine_identity():
    """Hash executable dependencies, not just the thin adapter or package version."""
    from importlib.resources import files
    h = hashlib.sha256()
    def walk(node, prefix):
        for item in sorted(node.iterdir(), key=lambda x: x.name):
            name = prefix + "/" + item.name
            if item.is_dir() and item.name != "__pycache__":
                walk(item, name)
            elif item.name.endswith(".py"):
                h.update(name.encode() + b"\0" + item.read_bytes() + b"\0")
    for package in ("federated_decision_making", "fedrs", "roughset"):
        walk(files(package), package)
    # One environment/engine identity for all controlled arms. Fail closed if
    # the vendored PRISM dependency differs, even when running only LEM2.
    from fdm_prism import verify_dependency, source_fingerprint
    verify_dependency()
    walk(files("fdm_prism"), "fdm_prism")
    runtime = {p: version(p) for p in ("numpy", "pandas", "scipy", "scikit-learn", "federated-prism")}
    runtime["python"] = platform.python_version()
    return {"code_sha256": h.hexdigest(), "prism_source_sha256": source_fingerprint(),
            "runtime": runtime}


def _settings(case):
    options = dict(case.options)
    allowed = {"feature_mode", "continuous", "categorical", "bins", "min_coverage",
               "max_reduct_features", "max_matrix_mib", "reduct_engine", "default_class"}
    if set(options) - allowed:
        raise ValueError("Unknown controlled options: " + str(sorted(set(options) - allowed)))
    mode = options.get("feature_mode", "REDUCT")
    if case.algorithm not in ALGORITHMS + LEGACY_ALGORITHMS or mode not in FEATURE_MODES + EXPERIMENTAL_FEATURE_MODES:
        raise ValueError("Unsupported controlled algorithm or feature mode")
    if case.scenario not in SCENARIOS or case.split not in ("64_16_20", "60_20_20", "80_20"):
        raise ValueError("Unsupported scenario or split")
    if not case.dataset_id or not case.features or len(set(case.features)) != len(case.features):
        raise ValueError("Explicit unique features and dataset_id required")
    if case.target in case.features or "__row_id__" in (*case.features, case.target):
        raise ValueError("Target/row ID cannot be a feature")
    if type(case.seed) is not int or not 0 <= case.seed <= 2**32-1:
        raise ValueError("Seed must be a nonnegative uint32 integer")
    for key, default, lo in (("bins", 3, 2), ("min_coverage", 1, 1),
                             ("max_reduct_features", 12, 1), ("max_matrix_mib", 256, 1)):
        value = options.get(key, default)
        if type(value) is not int or value < lo:
            raise ValueError(key + " must be an integer >= " + str(lo))
        options[key] = value
    if case.algorithm != "prism" and options["min_coverage"] != 1:
        raise ValueError("min_coverage is PRISM-specific")
    engine = options.get("reduct_engine", "CANONICAL")
    if engine not in ("CANONICAL", "EXACT_CACHE") or (mode != "REDUCT" and engine != "CANONICAL"):
        raise ValueError("Invalid reduct_engine for feature mode")
    options["reduct_engine"] = engine
    options["feature_mode"] = mode
    default_class = options.pop("default_class", "SHARED_MAJORITY")
    if default_class not in DEFAULT_CLASS_POLICIES:
        raise ValueError("default_class must be one of " + str(DEFAULT_CLASS_POLICIES))
    if default_class != "SHARED_MAJORITY":
        if case.algorithm not in RIPPER_ALGORITHMS:
            raise ValueError("NATIVE_RIPPER_DEFAULT is ripper_corrected-specific")
        options["default_class"] = default_class
    return options


def native_default_class(diagnostics, clients, target):
    """Federated RIPPER fallback from each client's native default (never a rule).

    Client defaults are weighted by client training rows. Ties go to pooled class
    frequency, then RIPPER's own class order (lexicographically last). One client
    (CENTRALIZED) therefore reproduces the native RIPPER default exactly.
    """
    votes, pooled = Counter(), Counter()
    for name, frame in clients.items():
        default = diagnostics[name]["native"].get("native_default")
        if default is None:
            raise ValueError("NATIVE_DEFAULT_MISSING: client " + str(name))
        votes[str(default)] += len(frame)
        pooled.update(frame[target].astype(str).value_counts().to_dict())
    return max(votes, key=lambda c: (votes[c], pooled[c], c))


def _partition(train, case):
    # Match the frozen full-scale partition protocol, including its explicit
    # constrained retry, rather than claiming seed alone proves same rows.
    from fedrs.partition import original_partition, constrained_partition
    if case.scenario == "CENTRALIZED":
        return {"central": train.copy()}, "CENTRALIZED", 0
    regime = {"FED_IID": "IID", "FED_A05": "NONIID_05", "FED_A01": "NONIID_01"}[case.scenario]
    try:
        return original_partition(train, case.target, 3, case.seed, regime), "ORIGINAL_OK", 1
    except ValueError as exc:
        clients, attempts, status = constrained_partition(train, case.target, 3, case.seed, regime)
        if clients is None:
            raise RuntimeError("PARTITION_FAILED: " + status) from exc
        return clients, "CONSTRAINED_" + status, attempts + 1


def induce_local(algorithm, frame, attrs, target, source, seed, min_coverage=1):
    """All engines receive the same already-discretized columns; no evaluation here."""
    from roughset.core import Rule
    if algorithm == "lem2":
        from roughset.pipeline import induce_lem2_on_reduct
        return tuple(induce_lem2_on_reduct(frame, attrs, target, source=source)), {}
    if algorithm == "prism":
        from federated_prism.algorithms.custom_core import PRISM
        core = PRISM(min_coverage=min_coverage).fit(frame[list(attrs)], frame[target])
        rules = tuple(Rule(tuple(r.conditions), r.label, source) for r in core.rules)
        return rules, {"native_local_support": [r.support for r in core.rules],
                       "unresolved": core.unresolved, "stop_reasons": core.stop_reasons}
    if algorithm == "ripper_corrected":
        from .layer2_ripper_corrected import fit_corrected
        learned, meta = fit_corrected(frame, attrs, target, seed)
        return tuple(Rule(tuple(conditions), decision, source)
                     for conditions, decision in learned), meta
    if algorithm == "ripper_prototype":
        from .layer2_ripper import fit_prototype
        learned, meta = fit_prototype(frame, attrs, target, seed)
        return tuple(Rule(tuple(conditions), decision, source)
                     for conditions, decision in learned), meta
    raise ValueError("Unsupported controlled induction")


def _union(local):
    rules, seen, provenance = [], set(), {}
    for source, entries in local.items():
        for rule in entries:
            provenance.setdefault(rule.key, [])
            if source not in provenance[rule.key]:
                provenance[rule.key].append(source)
            if rule.key not in seen:
                seen.add(rule.key)
                rules.append(rule)
    return tuple(rules), provenance


def _ids(frame):
    return [int(i) for i in frame["__row_id__"]]


def prepare(case, raw, options):
    from fedrs.discretize import fit_equal_width, apply_cuts, condition_columns
    from roughset.preprocessing import detect_feature_types
    required = list(case.features) + [case.target]
    if not set(required).issubset(raw.columns):
        raise ValueError("Missing required source fields")
    raw = raw[required].copy()
    if raw.isna().any().any():
        raise ValueError("Missing data require a reviewed common cleaning manifest")
    for col in raw.select_dtypes(include="number"):
        if not np.isfinite(raw[col].to_numpy(dtype=float)).all():
            raise ValueError("Non-finite numeric value: " + col)
    train, val, test = _split(raw, case.target, case.seed, case.split)
    clients, status, attempts = _partition(train, case)
    all_ids = [i for c in clients.values() for i in _ids(c)]
    if len(all_ids) != len(set(all_ids)) or set(all_ids) != set(_ids(train)):
        raise AssertionError("Client allocation is not a disjoint training partition")
    validate_request(Capabilities("controlled", federated_modes=SCENARIOS),
                     FitRequest(train, clients, case.features, case.target, case.scenario, case.seed))
    continuous, categorical = detect_feature_types(
        train, case.features, continuous_columns=options.get("continuous"),
        categorical_columns=options.get("categorical"))
    if set(continuous) | set(categorical) != set(case.features):
        raise ValueError("Feature names must be canonical and exhaustively typed")
    attrs = condition_columns(case.features, continuous)
    if len(attrs) != len(set(attrs)) or any(f + "_bin" in required for f in continuous):
        raise ValueError("Generated bin column collides with input schema")
    # Existing matching semantics stringify and strip. Reject ambiguous labels.
    if raw[case.target].nunique() != raw[case.target].astype(str).str.strip().nunique():
        raise ValueError("Target labels collide after canonical string normalization")
    for f in continuous:
        for frame in (train, val, test):
            if not np.isfinite(pd.to_numeric(frame[f], errors="raise").to_numpy(dtype=float)).all():
                raise ValueError("Non-finite continuous input: " + f)
    cut = fit_equal_width(clients, continuous, case.target, options["bins"])
    tables = {k: apply_cuts(v, cut, case.target, categorical)
              for k, v in (("train", train), ("validation", val), ("test", test))}
    local = {k: apply_cuts(v, cut, case.target, categorical) for k, v in clients.items()}
    row_hashes = {k: digest(_ids(v)) for k, v in (("train", train), ("validation", val), ("test", test))}
    partition_hash = digest([(k, _ids(v)) for k, v in clients.items()])
    prep = {"method": cut.method, "cuts": dict(cut.cuts), "labels": dict(cut.labels),
            "continuous": continuous, "categorical": categorical, "condition_columns": attrs,
            "boundary": "right_closed", "fitted_on": "TRAIN_CLIENTS_ONLY"}
    return tables, local, attrs, prep, row_hashes, partition_hash, status, attempts


def _profile(frame, rules, ctx, target, budget, policies=()):
    from fedrs.predict import candidate_profile, match_matrix, variant_matrix, resolve_scalable
    # Bound matching matrices; pooled support is guarded before allocation.
    chunk = max(1, min(4096, budget // max(8 * len(rules), 1)))
    result = {}
    truth = frame[target].astype(str).to_numpy()
    for variant in VARIANTS:
        counts = dict(rows=len(frame), covered_count=0, no_match_count=0,
                      true_in_candidate_count=0, conflict_count=0,
                      nonempty_covered_count=0, true_only_count=0)
        predictions = {p: [] for p in policies}
        for start in range(0, len(frame), chunk):
            stop = min(start + chunk, len(frame))
            M = match_matrix(frame.iloc[start:stop], rules)
            nonempty = M[:, ~ctx.is_empty].any(axis=1)
            true_only = M[:, ctx.is_empty].any(axis=1) & ~nonempty
            active = variant_matrix(M, ctx, variant)
            profile = candidate_profile(active, ctx, truth[start:stop])
            counts["no_match_count"] += int(profile["no_hit"].sum())
            counts["covered_count"] += int((~profile["no_hit"]).sum())
            counts["true_in_candidate_count"] += int(profile["truth_in_candidates"].sum())
            counts["conflict_count"] += int(profile["multi"].sum())
            counts["nonempty_covered_count"] += int(nonempty.sum())
            counts["true_only_count"] += int(true_only.sum())
            for p in policies:
                predictions[p].extend(resolve_scalable(active, ctx, p).tolist())
        n = counts["rows"]
        for name in ("covered", "true_in_candidate", "conflict", "nonempty_covered", "true_only"):
            counts[name + "_pct"] = 100.0 * counts[name + "_count"] / n if n else None
        assert counts["covered_count"] + counts["no_match_count"] == n
        assert counts["true_in_candidate_count"] <= counts["covered_count"]
        result[variant] = (counts, {p: scores(truth, pred) for p, pred in predictions.items()} if n else {})
    return result


def _request_identity(case, source_sha, engine, options):
    # The resolved path is not scientific identity: the bytes and schema are.
    fields = asdict(case)
    fields.pop("csv")
    fields["options"] = options
    request = {"case": fields, "source_sha256": source_sha, "engine": engine,
               "contract": "layer2-controlled-v1"}
    return digest(request)[:24], request


def _integrity(record):
    return digest({k: record[k] for k in ("run_id", "request_contract", "pair_contract",
                   "pair_sha256", "metrics", "model_diagnostics")})


def load_verified(path, request, run_id):
    rec = json.loads(Path(path).read_text(encoding="utf-8"))
    if (rec.get("status") != "SUCCESS" or rec.get("run_id") != run_id
            or rec.get("request_contract") != request
            or rec.get("integrity_sha256") != _integrity(rec)):
        raise RuntimeError("CONTROLLED_CHECKPOINT_CONTRACT_MISMATCH")
    return rec


def run_controlled(case, source_bytes=None, engine=None):
    from fedrs.predict import POLICIES, build_context
    from roughset.reduct import select_minimum_reduct
    from roughset.evaluation import majority_class_from_clients
    started = perf_counter()
    options = _settings(case)
    engine = engine_identity() if engine is None else engine
    source_bytes = Path(case.csv).read_bytes() if source_bytes is None else source_bytes
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    raw = pd.read_csv(io.BytesIO(source_bytes))
    tables, clients, attrs, prep, hashes, partition_hash, status, attempts = prepare(case, raw, options)
    local, diagnostics = {}, {}
    for name, frame in clients.items():
        selected = list(attrs)
        start = perf_counter()
        if options["feature_mode"] == "REDUCT":
            if len(attrs) > options["max_reduct_features"]:
                raise RuntimeError("EXACT_REDUCT_FEATURE_LIMIT: no silent feature cap or approximation")
            if options["reduct_engine"] == "EXACT_CACHE":
                from roughset.reduct_fast import exact_cached
                # Canonical selection sorts each candidate before comparing it.
                # Sort inputs so cached lexicographic tie selection is identical.
                # Bound the cache-based path independently from the user cap.
                if len(attrs) > 16:
                    raise RuntimeError("EXACT_CACHE_HARD_LIMIT_16")
                fast = exact_cached(frame, sorted(attrs), case.target,
                                    max_features=options["max_reduct_features"])
                selected = list(fast.selected)
                sel = asdict(fast)
                sel.pop("selection_seconds")
            else:
                canonical = select_minimum_reduct(frame, attrs, case.target)
                selected = list(canonical.selected_reduct)
                sel = asdict(canonical)
        elif options["feature_mode"] == "GREEDY_POS":
            from roughset.reduct_fast import greedy_pos
            greedy = greedy_pos(frame, attrs, case.target)
            selected = list(greedy.selected)
            sel = asdict(greedy)
            sel.pop("selection_seconds")
        else:
            sel = None
        reduct_seconds = perf_counter() - start
        start = perf_counter()
        local[name], native = induce_local(case.algorithm, frame, selected, case.target,
                                           name, case.seed, options["min_coverage"])
        diagnostics[name] = {"features": selected, "reduct": sel,
                             "rule_count": len(local[name]), "native": native,
                             "reduct_seconds": reduct_seconds,
                             "induction_seconds": perf_counter() - start}
    rules, provenance = _union(local)
    budget = options["max_matrix_mib"] * 1024**2
    if len(rules) * len(tables["train"]) > budget:
        raise MemoryError("SUPPORT_MATRIX_BUDGET: no silent sampling or pruning")
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    if options.get("default_class") == "NATIVE_RIPPER_DEFAULT":
        fallback, fallback_source = native_default_class(diagnostics, clients, case.target), "NATIVE_RIPPER_DEFAULT"
    else:
        fallback, fallback_source = majority_class_from_clients(clients, case.target), "SHARED_POOLED_MAJORITY"
    ctx = build_context(rules, pooled, case.target, fallback)
    profiles = {k: _profile(v, rules, ctx, case.target, budget,
                            POLICIES if k == "test" else ())
                for k, v in tables.items()}
    prep_sha = digest(prep)
    pair = {"dataset": case.dataset_id, "source_sha256": source_sha, "seed": case.seed,
            "scenario": case.scenario, "split": case.split, "target": case.target,
            "features": list(case.features), "split_row_hashes": hashes,
            "client_partition_sha256": partition_hash, "preprocessing_sha256": prep_sha,
            "engine": engine, "partition_status": status, "partition_attempts": attempts}
    run_id, request = _request_identity(case, source_sha, engine, options)
    # Per-arm runtime is NOT scientific identity; keep outside model_diagnostics.
    timing = {name: {k: v.pop(k) for k in ("reduct_seconds", "induction_seconds")}
              for name, v in diagnostics.items()}
    rows = []
    alpha = {"FED_A05": .5, "FED_A01": .1}.get(case.scenario)
    for variant in VARIANTS:
        p, metrics = profiles["test"][variant]
        for policy in POLICIES:
            rows.append(dict(dataset=case.dataset_id, seed=case.seed,
                             distribution="IID" if alpha is None else "DIRICHLET_NONIID",
                             dirichlet_alpha=alpha, split_mode={"64_16_20":"NESTED_64_16_20",
                             "60_20_20":"NESTED_60_20_20","80_20":"80_20"}[case.split],
                             system="CENTRALIZED" if case.scenario == "CENTRALIZED" else "FEDERATED",
                             client_count=0 if case.scenario == "CENTRALIZED" else len(clients),
                             selection_policy=policy, train_rows=len(tables["train"]), test_rows=p["rows"],
                             rule_count=len(rules), no_match_count=p["no_match_count"],
                             covered_count=p["covered_count"], test_coverage_pct=p["covered_pct"],
                             true_in_candidate_count=p["true_in_candidate_count"],
                             candidate_coverage_pct=p["true_in_candidate_pct"],
                             accuracy_pct=100*metrics[policy]["accuracy"],
                             balanced_accuracy_pct=100*metrics[policy]["ba"],
                             conflict_rate_pct=p["conflict_pct"], rule_variant=variant))
        acc = [r["accuracy_pct"] for r in rows if r["rule_variant"] == variant]
        assert max(acc)-min(acc) <= p["conflict_pct"]+1e-8
    coverage = {k: {v: p for v, (p, _) in item.items()} for k, item in profiles.items()}
    rule_records = [{"conditions": list(r.conditions), "decision": str(r.decision),
                     "sources": provenance[r.key], "global_support": int(ctx.weights[i])}
                    for i, r in enumerate(rules)]
    record = {"status": "SUCCESS", "run_id": run_id, "source_sha256": source_sha,
            "software_sha": engine["code_sha256"], "algorithm": case.algorithm,
            "feature_mode": options["feature_mode"], "case": asdict(case),
            "pair_contract": pair, "pair_sha256": digest(pair),
            "metrics": rows, "model_diagnostics": {"preprocessing": prep, "local": diagnostics,
            "rules": rule_records, "coverage": coverage, "default_class": ctx.default_class,
            "default_class_source": fallback_source,
            "support_scope": "POOLED_TRAIN_ANTECEDENT_AND_DECISION",
            "research_mode": "CONTROLLED_NOT_NATIVE", "privacy": "OFFLINE_POOLED_SIMULATION",
            "rule_status": "EXPLICIT_RULES" if rules else "NO_EXPLICIT_RULES"},
            "timings": timing, "wall_seconds": perf_counter()-started,
            "request_contract": request}
    # Normalize tuples before comparing with a JSON-reloaded checkpoint.
    record = json.loads(json.dumps(record, ensure_ascii=False, allow_nan=False))
    record["integrity_sha256"] = _integrity(record)
    return record


def arm_default(rec):
    """No-match fallback arm; records without the option are the historical shared arm."""
    return rec["case"]["options"].get("default_class", "SHARED_MAJORITY")


def paired_rows(records):
    """Exact pairs only; never choose a baseline or policy based on test scores."""
    groups = {}
    for rec in records:
        key = (rec["pair_sha256"], rec["algorithm"], rec["feature_mode"], arm_default(rec))
        if key in groups:
            raise ValueError("AMBIGUOUS_ARM: one configured model per pair/algorithm/feature_mode/default_class")
        groups[key] = rec
    output = []
    for (pair, algorithm, mode, default), rec in groups.items():
        baselines = []
        if algorithm != "lem2":
            baselines.append(("ALGORITHM_EFFECT", groups.get((pair, "lem2", mode, "SHARED_MAJORITY"))))
        if mode in ("REDUCT", "GREEDY_POS"):
            baselines.append(("REDUCT_EFFECT" if mode == "REDUCT" else "GREEDY_POS_EFFECT", groups.get((pair, algorithm, "ALL_FEATURES", default))))
        if default != "SHARED_MAJORITY":
            baselines.append(("NATIVE_DEFAULT_EFFECT", groups.get((pair, algorithm, mode, "SHARED_MAJORITY"))))
        for kind, baseline in baselines:
            if baseline is None:
                continue
            ref = {(r["rule_variant"],r["selection_policy"]):r for r in baseline["metrics"]}
            for row in rec["metrics"]:
                other = ref[(row["rule_variant"],row["selection_policy"])]
                output.append({"comparison": kind, "pair_sha256": pair,
                    "dataset": row["dataset"], "seed": row["seed"],
                    "scenario": rec["case"]["scenario"], "algorithm": algorithm,
                    "feature_mode": mode, "default_class": default,
                    "baseline_default_class": arm_default(baseline),
                    "baseline_algorithm": baseline["algorithm"],
                    "baseline_feature_mode": baseline["feature_mode"],
                    "rule_variant":row["rule_variant"],"selection_policy":row["selection_policy"],
                    "run_id":rec["run_id"],"baseline_run_id":baseline["run_id"],
                    **{metric: row[metric] for metric in ("accuracy_pct","balanced_accuracy_pct","test_coverage_pct","conflict_rate_pct")},
                    **{"baseline_"+metric:other[metric] for metric in ("accuracy_pct","balanced_accuracy_pct","test_coverage_pct","conflict_rate_pct")},
                    **{metric+"_difference_pp":row[metric]-other[metric] for metric in ("accuracy_pct","balanced_accuracy_pct","test_coverage_pct","conflict_rate_pct")}})
    return output


def export_results(records, output):
    """Exact FULL19 per arm/variant; metadata and split coverage in separate tables."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    comparisons = paired_rows(records)
    rows, coverage, index = [], [], []
    for rec in records:
        arm = {"algorithm": rec["algorithm"], "feature_mode": rec["feature_mode"],
               "default_class": arm_default(rec),
               "run_id": rec["run_id"], "pair_sha256": rec["pair_sha256"]}
        rows.extend({**arm, **r} for r in rec["metrics"])
        for split, variants in rec["model_diagnostics"]["coverage"].items():
            for variant, values in variants.items():
                coverage.append({**arm, "dataset": rec["case"]["dataset_id"],
                                 "scenario": rec["case"]["scenario"], "seed": rec["case"]["seed"],
                                 "split": split, "rule_variant": variant, **values})
        index.append({**arm, "case": rec["case"], "pair_contract": rec["pair_contract"]})
    if rows:
        df = pd.DataFrame(rows)
        df.to_csv(output/"CONTROLLED_RESULTS.csv", index=False)
        pd.DataFrame(coverage).to_csv(output/"SPLIT_COVERAGE.csv", index=False)
        for (algorithm, mode, variant, default), group in df.groupby(["algorithm","feature_mode","rule_variant","default_class"]):
            # Historical file names for the shared arm; other fallback arms are suffixed.
            arm = algorithm if default == "SHARED_MAJORITY" else algorithm + "-" + default
            group[list(FULL19)].to_csv(output/f"FULL19_{arm}_{mode}_{variant}.csv", index=False)
    if comparisons:
        pd.DataFrame(comparisons).to_csv(output/"PAIRED_EFFECTS.csv", index=False)
    (output/"RUN_INDEX.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def run_batch(manifest, output, timeout=2700):
    """Sequential, isolated, resumable models; POSIX legacy deadline runner."""
    from experiments.full_scale_20261118.runner import invoke_with_deadline
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    cases = load_manifest(Path(manifest))
    # Prevent old CSV tables from being mistaken for another experiment.
    manifest_sha = digest([asdict(c) for c in cases])
    export = output/"exports"/manifest_sha[:24]
    export.mkdir(parents=True, exist_ok=True)
    records, failures, seen, skipped, success = [], [], set(), 0, 0
    engine = engine_identity()
    for case in cases:
        try:
            options = _settings(case)
            source = Path(case.csv).read_bytes()
            run_id, request = _request_identity(case, hashlib.sha256(source).hexdigest(), engine, options)
            request = json.loads(json.dumps(request))
            if run_id in seen:
                raise ValueError("DUPLICATE_MANIFEST_CASE")
            seen.add(run_id)
            checkpoint = output/(run_id+".json")
            if checkpoint.exists():
                record = load_verified(checkpoint, request, run_id)
                skipped += 1
            else:
                event = invoke_with_deadline(run_controlled, (case, source, engine), timeout)
                if event["status"] != "OK":
                    failures.append({"case": asdict(case), "error": event["status"], "message": event["error"]})
                    continue
                record = event["value"]
                write_checkpoint(record, output)
                success += 1
            records.append(record)
        except Exception as exc:
            failures.append({"case": asdict(case), "error": type(exc).__name__, "message": str(exc)})
    # This directory is owned by a single manifest; remove stale CSVs on retry.
    for path in export.glob("*.csv"):
        path.unlink()
    export_results(records, export)
    summary = {"successful_unique_cases": len(records), "new_success": success,
               "skipped_verified": skipped, "failed": len(failures), "failures": failures,
               "exports": str(export), "manifest_sha256": manifest_sha,
               "note": "Current manifest only; historical checkpoints untouched."}
    (output/"CONTROLLED_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout", type=float, default=2700)
    args = parser.parse_args()
    result = run_batch(args.manifest, args.output, args.timeout)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
