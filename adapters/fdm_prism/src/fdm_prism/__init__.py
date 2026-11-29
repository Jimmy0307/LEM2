"""FDM boundary only; learning, transforms, Union and inference remain in PRISM_Lung."""
from __future__ import annotations
import hashlib
from importlib.metadata import version
from importlib.resources import files
import json
import numpy as np
import pandas as pd
from federated_decision_making.api import Capabilities, FitRequest, Predictions, validate_request
from federated_prism.algorithms.custom import CustomPRISM
from federated_prism.aggregation import aggregate, conflict_metrics
from federated_prism.inference import predict
from federated_prism.preprocessing import SharedPreprocessor

PRISM_REVISION = "1bc47e0f0849afba1217cac49b87f73b9d3fa887"
EXPECTED_SOURCE_SHA256 = "c216a17cf21926b73771fb205ed1d217cf9c0790295f01097caf0de1466d1d73"
RUNTIME = {"numpy": "1.26.4", "pandas": "2.2.3", "scikit-learn": "1.5.2", "scipy": "1.17.1", "federated-prism": "0.1.0"}

def source_fingerprint():
    """Hash wheel contents, not workstation paths or an editable-install Git label."""
    def walk(node, prefix=""):
        for child in sorted(node.iterdir(), key=lambda p: p.name):
            name = prefix + child.name
            if child.is_dir():
                yield from walk(child, name + "/")
            elif name.endswith(".py"):
                yield name, hashlib.sha256(child.read_bytes()).hexdigest()
    payload = dict(walk(files("federated_prism")))
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def verify_dependency():
    # FDM fingerprints the adapter module. A dependency change must fail closed
    # even when its distribution version was not bumped in an editable install.
    if source_fingerprint() != EXPECTED_SOURCE_SHA256:
        raise RuntimeError("PRISM source fingerprint changed; validate and version a new adapter before reusing checkpoints")
    changed = {k: version(k) for k, v in RUNTIME.items() if version(k) != v}
    if changed:
        raise RuntimeError(f"Unvalidated PRISM runtime: {changed}; use the pinned adapter dependencies")

def _frame(X, features, categorical):
    if X.columns.duplicated().any() or set(X.columns) != set(features):
        raise ValueError("predict/transform requires exactly the declared feature columns")
    out = X[list(features)].copy().reset_index(drop=True)
    if out.isna().any().any():
        raise ValueError("missing values require an explicit preprocessing policy")
    for name in categorical:
        out[name] = out[name].astype(str)
    numeric = out.select_dtypes(include="number")
    if numeric.size and not np.isfinite(numeric.to_numpy()).all():
        raise ValueError("non-finite numeric features are not supported")
    return out

class PrismModel:
    def __init__(self, prep, rules, records, exports, fallback, features, categorical, client_names, mode):
        self.prep, self.rules, self.records, self.exports = prep, rules, records, exports
        self.fallback, self.features, self.categorical = fallback, features, categorical
        self.client_names, self.mode = client_names, mode

    def predict(self, X):
        transformed = self.prep.transform(_frame(X, self.features, self.categorical))
        labels, covered, _ = predict(transformed, self.rules, self.fallback)
        candidates = [set() for _ in range(len(transformed))]
        for rule in self.rules:
            for i in np.flatnonzero(rule.matches(transformed)):
                candidates[i].add(str(rule.label))
        result = Predictions(labels=labels.tolist(), covered=covered.tolist(),
                             candidates=[sorted(c) for c in candidates])
        result.validate(len(X))
        return result

    def diagnostics(self):
        conflicts, evidence = conflict_metrics(self.rules, self.records, self.prep.metadata["fingerprint"])
        # Normalize NumPy scalars identically before/after JSON checkpoint reload.
        from federated_prism.io import encode
        return json.loads(encode({
            "adapter_version": "0.1.1", "prism_revision": PRISM_REVISION,
            "prism_source_sha256": EXPECTED_SOURCE_SHA256, "runtime": RUNTIME,
            "backend": "custom", "n_rules": len(self.rules), "rules": self.records,
            "local_exports": [{"client_name": name, "native": e.native, "metadata": e.metadata}
                              for name, e in zip(self.client_names, self.exports)],
            "preprocessing": self.prep.metadata, "fallback_class": self.fallback,
            "selection_policy": "FIRST_MATCH", "aggregation": "STABLE_UNION",
            "partition_contract": "FDM-provided clients; no adapter repartitioning",
            "simulation": "OFFLINE_HORIZONTAL_FEDERATION", "mode": self.mode,
            "if_conflicts": conflicts, "if_conflict_evidence": evidence,
        }))

class PrismPlugin:
    def __init__(self):
        verify_dependency()

    @property
    def capabilities(self):
        return Capabilities(algorithm="prism", federated_modes=("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01"),
                            supports_rules=True, rule_semantics="PRISM_ORDERED_EQUALITY_CONJUNCTION_FIRST_MATCH")

    def fit(self, request: FitRequest):
        validate_request(self.capabilities, request)
        allowed = {"bins", "method", "min_coverage", "categorical_columns"}
        unknown = set(request.options) - allowed
        if unknown:
            raise ValueError(f"Unsupported PRISM options: {sorted(unknown)}")
        raw_categorical = request.options.get("categorical_columns", [])
        if not isinstance(raw_categorical, (list, tuple)) or any(not isinstance(c, str) for c in raw_categorical):
            raise ValueError("categorical_columns must be a list of feature names")
        categorical = tuple(raw_categorical)
        if len(set(categorical)) != len(categorical) or not set(categorical).issubset(request.features):
            raise ValueError("categorical_columns must contain distinct declared features")
        if request.mode == "CENTRALIZED" and len(request.clients) != 1:
            raise ValueError("CENTRALIZED requires exactly one client")
        if request.mode != "CENTRALIZED" and len(request.clients) < 2:
            raise ValueError("federated PRISM requires at least two actual clients")
        columns = [*request.features, request.target]
        combined = pd.concat([df[columns] for df in request.clients.values()], ignore_index=True)
        expected = pd.util.hash_pandas_object(request.train[columns], index=False).value_counts().sort_index()
        actual = pd.util.hash_pandas_object(combined, index=False).value_counts().sort_index()
        if not expected.equals(actual):
            raise ValueError("clients must partition the training rows, including multiplicities")
        names = tuple(request.clients)
        frames = [_frame(df[list(request.features)], request.features, categorical) for df in request.clients.values()]
        targets = [df[request.target].astype(str).reset_index(drop=True) for df in request.clients.values()]
        prep = SharedPreprocessor(request.options.get("bins", 4), request.options.get("method", "equal_width")).fit(frames)
        exports = []
        for frame, target in zip(frames, targets):
            local = CustomPRISM(min_coverage=request.options.get("min_coverage", 1))
            local.fit_local(prep.transform(frame), target, preprocessing=prep.metadata)
            exports.append(local.export_rules())
        rules, records = aggregate(exports, prep.metadata["fingerprint"])
        counts = request.train[request.target].astype(str).value_counts().to_dict()
        fallback = min(counts, key=lambda label: (-counts[label], label))
        return PrismModel(prep, rules, records, exports, fallback, request.features, categorical, names, request.mode)
