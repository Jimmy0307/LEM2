"""Registry, split, partition, missing-data and algorithm components of the common harness."""
from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path
from typing import Dict, Iterable, Mapping, Sequence

import pandas as pd

from experiments.full_scale_20261118.model import REGIMES
from fedrs.experiment import nested_split
from fedrs.induce import induce_federation
from fedrs.partition import constrained_partition, original_partition
from roughset.preprocessing import detect_feature_types
from roughset.splitting import stratified_train_test_split

from .contracts import PROTOCOLS, DatasetHandle, LocalRules, SplitResult

EXCLUSION_REGISTRY = Path(__file__).resolve().parents[1] / "config" / "DATASET_EXCLUSION_REGISTRY.json"


class DatasetExcluded(RuntimeError):
    """Dataset is permanently EXCLUDED_RESOURCE_LIMIT; never run, retried or counted as missing."""


def load_exclusions(path: Path = EXCLUSION_REGISTRY) -> frozenset:
    reg = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = frozenset(e["dataset"] for e in reg["excluded"] if e.get("status") == "EXCLUDED_RESOURCE_LIMIT")
    if len(ids) != reg["scope"]["excluded_datasets"]:
        raise ValueError("exclusion registry scope count does not match its entries")
    return ids


DEFAULT_SOURCE_DIRS = (Path("/home/user/lem2_runs/expanded_188_42seeds/checkpoints"),
                       Path("/home/user/lem2_runs/protocol_compare_20261128/checkpoints"))


# ----------------------------------------------------------------------------------------- registry
class DatasetRegistry:
    """Read-only access to the prepared sources cached by the 188x42 runs (SHA verified like run.py).

    `csv_cache`: optional directory written by `export_csv_cache` (from the environment that can unpickle the
    sources). Loading from it re-serialises the frame and REQUIRES the original prepared_sha256, so content is
    provably identical; used by environments without pyarrow (e.g. the PRISM_Lung venv)."""

    def __init__(self, source_dirs: Iterable[Path] = DEFAULT_SOURCE_DIRS, csv_cache: Path | None = None):
        self.source_dirs = tuple(Path(p) for p in source_dirs)
        self.csv_cache = Path(csv_cache) if csv_cache else None
        self.excluded = load_exclusions()

    def _load_csv(self, dataset_id: str) -> DatasetHandle:
        base = self.csv_cache / dataset_id.replace(":", "__", 1)
        meta = json.loads(base.with_suffix(".json").read_text())
        num = {c: t for c, t in meta["dtypes"].items() if t[0] in "iuf"}
        frame = pd.read_csv(base.with_suffix(".csv"), keep_default_na=False,
                            dtype={c: (t if c in num else str) for c, t in meta["dtypes"].items()})
        sha = hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()
        if sha != meta["prepared_sha256"]:
            raise ValueError(f"csv cache does not reproduce prepared SHA: {dataset_id}")
        return DatasetHandle(dataset_id, frame, tuple(meta["features"]), meta["target"], meta["dynamic_types"],
                             tuple(meta["continuous"]), tuple(meta["categorical"]), meta["missing_treatments"], sha)

    def export_csv_cache(self, dataset_ids: Iterable[str], out: Path) -> None:
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        for ds in dataset_ids:
            h = self.load(ds)
            base = out / ds.replace(":", "__", 1)
            h.frame.to_csv(base.with_suffix(".csv"), index=False)
            base.with_suffix(".json").write_text(json.dumps({
                "dataset_id": ds, "prepared_sha256": h.prepared_sha256, "features": list(h.features), "target": h.target,
                "dynamic_types": h.dynamic_types, "continuous": list(h.continuous), "categorical": list(h.categorical),
                "missing_treatments": dict(h.missing_treatments),
                "dtypes": {c: str(t) if str(t)[0] in "iuf" else "str" for c, t in h.frame.dtypes.items()}}, indent=1))

    def _dir(self, dataset_id: str) -> Path:
        name = dataset_id.replace(":", "__", 1)
        for root in self.source_dirs:
            if (root / name / "source.pkl").exists() and (root / name / "SOURCE.json").exists():
                return root / name
        raise KeyError(f"no cached source for {dataset_id}")

    def load(self, dataset_id: str) -> DatasetHandle:
        if dataset_id in self.excluded:
            raise DatasetExcluded(f"{dataset_id}: EXCLUDED_RESOURCE_LIMIT (config/DATASET_EXCLUSION_REGISTRY.json)")
        if self.csv_cache is not None:
            return self._load_csv(dataset_id)
        d = self._dir(dataset_id)
        meta = json.loads((d / "SOURCE.json").read_text())
        with (d / "source.pkl").open("rb") as fh:
            src = pickle.load(fh)
        sha = hashlib.sha256(src.frame.to_csv(index=False).encode()).hexdigest()
        if sha != meta["prepared_sha256"]:
            raise ValueError(f"cached source SHA mismatch: {dataset_id}")
        return DatasetHandle(dataset_id, src.frame, tuple(src.features), src.target, bool(src.dynamic_types),
                             tuple(src.continuous or ()), tuple(src.categorical or ()),
                             dict(src.missing_treatments or {}), sha)


# ----------------------------------------------------------------------------------------- splits
class SplitManager:
    """Same outer 20 % test rows for every protocol (outer stratified split with `seed`).

    64_16_20 = fedrs.experiment.nested_split; 60_20_20 = inner 75/25 (seed+1000);
    80_20 = dev64 + val16 concatenated in that order (exactly the #4 HOLDOUT_80_20 rows AND row order).
    """

    def split(self, data: DatasetHandle, seed: int, protocol: str) -> SplitResult:
        if protocol not in PROTOCOLS:
            raise ValueError(f"unknown protocol {protocol}")
        dev, val, test = nested_split(data.frame, data.target, seed)
        if protocol == "64_16_20":
            res = SplitResult(protocol, dev, val, test, "NESTED_SPLIT")
        elif protocol == "80_20":
            res = SplitResult(protocol, pd.concat([dev, val]), val.iloc[0:0], test, "DEV64_THEN_VAL16")
        else:
            raw = data.frame.copy().reset_index(drop=True)
            raw["__row_id__"] = range(len(raw))
            outer, test60 = stratified_train_test_split(raw, data.target, 0.2, seed)
            train, val60 = stratified_train_test_split(outer, data.target, test_ratio=0.25, seed=1000 + seed)
            if sorted(test60["__row_id__"]) != sorted(test["__row_id__"]):
                raise AssertionError("60_20_20 outer test rows differ from nested_split")
            res = SplitResult(protocol, train, val60, test60, "OUTER80_INNER_75_25")
        ids = [set(x["__row_id__"]) for x in (res.train, res.val, res.test)]
        if ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2] or len(ids[0] | ids[1] | ids[2]) != len(data.frame):
            raise AssertionError("split leakage or lost rows")
        return res


# ----------------------------------------------------------------------------------------- partition / types
def partition(train: pd.DataFrame, target: str, seed: int, scenario: str) -> Dict[str, pd.DataFrame]:
    """Identical to experiments/full_scale_20261118/model.run_model (incl. constrained retry)."""
    if scenario == "CENTRALIZED":
        return {"central": train}
    regime, _ = REGIMES[scenario]
    try:
        return original_partition(train, target, 3, seed, regime)
    except ValueError as exc:
        clients, _, status = constrained_partition(train, target, 3, seed, regime)
        if clients is None:
            raise RuntimeError(f"PARTITION_FAILED: {status}") from exc
        return clients


def feature_types(data: DatasetHandle, train: pd.DataFrame):
    if data.dynamic_types:
        return detect_feature_types(train, list(data.features), unique_numeric_threshold=10)
    return list(data.continuous), list(data.categorical)


# ----------------------------------------------------------------------------------------- missing data
class BlockedSourceRequired(RuntimeError):
    pass


class LegacySourceLevelMissing:
    """Current project behaviour: handled at source preparation (numeric-missing rows dropped, categorical
    missing -> '__MISSING__'); the harness only verifies no NaN reaches induction."""
    name, stage = "LEGACY_SOURCE_LEVEL", "SOURCE_PREPARATION"

    def check(self, data: DatasetHandle) -> None:
        if data.frame[list(data.features) + [data.target]].isna().any().any():
            raise ValueError("NaN reached the harness; source preparation contract violated")


class FailClosedMissing(LegacySourceLevelMissing):
    name, stage = "FAIL_CLOSED", "PRE_INDUCTION"


class ZhengYuanMissingPending:
    """Placeholder ONLY. The method's source, definition and integration stage are unknown."""
    name, stage = "ZHENG_YUAN_PENDING", "UNKNOWN"

    def check(self, data: DatasetHandle) -> None:
        raise BlockedSourceRequired("鄭遠 missing-data method: BLOCKED_SOURCE_REQUIRED (no paper/definition/code)")


# ----------------------------------------------------------------------------------------- algorithms
class Lem2Adapter:
    """Frozen LEM2 (classical minimal reduct + LEM2), fedrs.induce.induce_federation."""
    name, representation, semantics, canonical = "lem2", "EQUALITY_RULES", "UNORDERED_RULE_SET", True
    label = "LEM2 (frozen fedrs 56e293c)"

    def induce(self, clients, cond_cols, target, seed):
        models = induce_federation(clients, cond_cols, target, "CLASSICAL", 1.0)
        return {k: LocalRules(k, tuple(m.rules), {"reduct": list(m.reduct)}) for k, m in models.items()}


class _Layer2Adapter:
    """Wraps federated_decision_making.layer2.induce_local (same discretized columns, no evaluation)."""
    layer2_name = ""

    def induce(self, clients, cond_cols, target, seed):
        from federated_decision_making.layer2 import induce_local  # lazy: needs the PRISM environment
        out = {}
        for k, df in clients.items():
            rules, native = induce_local(self.layer2_name, df, list(cond_cols), target, k, seed)
            out[k] = LocalRules(k, tuple(rules), dict(native))
        return out


class PrismAdapter(_Layer2Adapter):
    name, representation, semantics, canonical = "prism", "EQUALITY_RULES", "UNORDERED_RULE_SET", False
    label = "PRISM (vendored PRISM_Lung custom core; WORKING_ASSUMPTION: meeting 'prison' = PRISM)"
    layer2_name = "prism"


class RipperStyleAdapter(_Layer2Adapter):
    name, representation, semantics, canonical = "ripper_style", "ORDERED_DECISION_LIST", "ORDERED_LIST_WITH_DEFAULT", False
    label = ("RIPPER-style v2 (NOT standard RIPPER/JRip; WORKING_ASSUMPTION: meeting 'rapier' = RIPPER); "
             "six-policy results are a FEDERATED EXTENSION with alternative conflict resolution")
    layer2_name = "ripper_corrected"


class DrsaAdapterPending:
    name, representation, semantics, canonical = "drsa", "DOMINANCE_RULES", "AT_LEAST_AT_MOST_RULES", False
    label = "DRSA (DEFINITION_REQUIRED)"

    def induce(self, clients, cond_cols, target, seed):
        raise NotImplementedError("DRSA: criteria directions, class order and DOMLEM variant are not defined")


ADAPTERS = {a.name: a for a in (Lem2Adapter, PrismAdapter, RipperStyleAdapter, DrsaAdapterPending)}
