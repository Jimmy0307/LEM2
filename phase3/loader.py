"""Full-original-feature loader (new module; the frozen loaders are imported read-only, never edited).

Rule PHASE3_FULL_V1 (label-free; applied once per dataset, before any split):
  * predictors = every usable source predictor in source order, with the SAME identifier / ignore rules as the
    frozen cohort loader (PMLB identifier names; OpenML row_id/ignore/is_ignore/id-like; UCI cleaned names);
  * continuous = the frozen loader's type rule for that cohort (PMLB/OpenML: numeric with > 10 distinct observed
    values; UCI: the registry feature_mode for the frozen columns, the observed rule for added columns
    unless the mode is ALL_CATEGORICAL);
  * ONE FIXED ROW COHORT for every budget: rows with a missing target or a missing value in ANY continuous
    predictor of the full set are dropped; categorical missing -> the cohort's missing token; classes with
    < 10 rows are dropped; source order is preserved; __row_id__ = position in the fixed cohort.
  * the raw download must reproduce the frozen SOURCE.json raw_sha256, otherwise SOURCE_MISMATCH (stop).
F6 check: the frozen feature list on the fixed cohort is compared, row by row, with the frozen prepared frame
(rebuilt by the frozen loader, whose prepared_sha256 must match SOURCE.json). Result EQUIVALENT_SEQUENCE,
COHORT_DIFFERENCE (row sets differ) or VALUE_DIFFERENCE; only EQUIVALENT_SEQUENCE may claim V1 equivalence.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .config import PERMANENTLY_EXCLUDED

FROZEN_SOURCES = Path(__file__).resolve().parent / "data" / "FROZEN_SOURCES_186.json"


class SourceMismatch(RuntimeError):
    """Raw bytes differ from the frozen raw_sha256: the dataset line stops (replacement per selection rule R8)."""


class Excluded(RuntimeError):
    pass


@dataclass
class FullSource:
    dataset: str
    frame: pd.DataFrame                  # fixed cohort, all predictors + target, source order, no __row_id__
    features: list                       # full predictor list, source order
    continuous: list
    categorical: list
    target: str
    raw_sha256: str
    full_prepared_sha256: str
    frozen_features: list                # frozen 6-or-fewer feature names in THIS frame's naming
    dropped: dict = field(default_factory=dict)
    notes: dict = field(default_factory=dict)


def frozen_meta(dataset: str) -> dict:
    meta = json.loads(FROZEN_SOURCES.read_text(encoding="utf-8"))
    if dataset not in meta:
        raise KeyError(f"{dataset} is not one of the 186 Protocol-Scope datasets")
    return meta[dataset]


def _sha(frame: pd.DataFrame) -> str:
    return hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()


def _numeric_many(values: pd.Series) -> bool:
    present = values.dropna()
    return len(present) > 0 and pd.to_numeric(present, errors="coerce").notna().all() and present.nunique() > 10


def fixed_cohort(frame, features, continuous, target, missing_token, cast_float=False):
    """Label-free row filter shared by every budget (target-missing rows are not usable by any model)."""
    out = frame[frame[target].notna()].copy()
    n_target = len(frame) - len(out)
    if continuous:
        keep = out[continuous].notna().all(axis=1)
        n_cont = int((~keep).sum())
        out = out[keep]
    else:
        n_cont = 0
    for c in features:
        if c in continuous:
            out[c] = pd.to_numeric(out[c]).astype(float) if cast_float else pd.to_numeric(out[c])
        elif out[c].isna().any():
            out[c] = out[c].astype("string").fillna(missing_token).astype(str)
    out[target] = out[target].astype(str)
    counts = out[target].value_counts()
    rare = {str(k): int(v) for k, v in counts.items() if v < 10}
    out = out[~out[target].isin(rare)].reset_index(drop=True)
    if out[target].nunique() < 2:
        raise Excluded("FEWER_THAN_2_CLASSES_IN_FIXED_COHORT")
    return out, {"target_missing_rows": n_target, "continuous_missing_rows": n_cont, "rare_classes": rare}


# ----------------------------------------------------------------------------------------------- PMLB
def _pmlb_raw(name):
    from teacher_demo import pmlb_117_runner as pmlb
    spec = pmlb.specs()[name]
    previous = pmlb.MAX_COMPRESSED_BYTES
    try:
        pmlb.MAX_COMPRESSED_BYTES = float("inf")      # same override as the frozen full-row loader
        blob, _ = pmlb.download(spec)
    finally:
        pmlb.MAX_COMPRESSED_BYTES = previous
    return blob


def load_pmlb_full(name, blob=None):
    blob = blob if blob is not None else _pmlb_raw(name)
    raw = pd.read_csv(io.BytesIO(blob), sep="\t", compression="gzip")
    predictors = [c for c in raw.columns if c != "target"]

    def is_identifier(column):                     # verbatim rule of experiments/full_scale_20261118/sources.py
        text = str(column).lower()
        normalized = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
        return (text.startswith(("unnamed:", "__row_id__")) or normalized in {"id", "index", "identifier", "row_number", "record_number"}
                or normalized.endswith(("_id", "_identifier")))
    feats = [c for c in predictors if not is_identifier(c)]
    frame = raw[feats + ["target"]].copy()
    present = frame[frame["target"].notna()]
    continuous = [c for c in feats if _numeric_many(present[c])]
    names = {c: f"f{i}" for i, c in enumerate(feats)}       # frozen naming: f0..f(n-1) in source order
    frame = frame.rename(columns={**names, "target": "class"})
    feats_n = list(names.values())
    cont_n = [names[c] for c in continuous]
    out, dropped = fixed_cohort(frame, feats_n, cont_n, "class", "__MISSING__")
    return out, feats_n, cont_n, [c for c in feats_n if c not in cont_n], "class", blob, dropped, feats_n[:6]


# --------------------------------------------------------------------------------------------- OpenML
def load_openml_full(did, cache_dir):
    from experiments.redesign_20261116 import confirmatory_registry as oml
    old = oml.CACHE
    try:
        oml.CACHE = Path(cache_dir)
        desc, feats, path = oml._download(int(did))          # frozen downloader (read-only use)
    finally:
        oml.CACHE = old
    blob = Path(path).read_bytes()
    raw = pd.read_parquet(path)
    target = str(desc["default_target_attribute"]).split(",")[0]
    drop = set()
    for key in ("row_id_attribute", "ignore_attribute"):
        v = desc.get(key)
        if v:
            drop |= set(v if isinstance(v, list) else [v])
    ordered = sorted(feats, key=lambda f: int(f["index"]))
    usable = [f for f in ordered if f["name"] != target and f["name"] not in drop
              and str(f.get("is_ignore", "false")) != "true" and str(f.get("is_row_identifier", "false")) != "true"]
    id_like = []
    for f in usable:                                         # verbatim id-like rule of confirmatory_registry.prepare
        if f["data_type"] == "numeric" and f["name"] in raw:
            v = pd.to_numeric(raw[f["name"]], errors="coerce").dropna()
            if len(v) and (v == np.round(v)).all() and v.nunique() >= 0.95 * len(raw):
                id_like.append(f["name"])
    usable = [f for f in usable if f["name"] not in id_like]
    names = [f["name"] for f in usable]
    frame = raw[names + [target]].copy()
    present = frame[frame[target].notna()]
    continuous = [f["name"] for f in usable
                  if f["data_type"] == "numeric" and pd.to_numeric(present[f["name"]], errors="coerce").nunique() > 10]
    categorical = [n for n in names if n not in continuous]
    for c in categorical:
        frame[c] = frame[c].astype("string").str.strip()
    frame[target] = frame[target].astype("string").str.strip()
    frame = frame.rename(columns={target: "class"})
    out, dropped = fixed_cohort(frame, names, continuous, "class", "__MISSING__", cast_float=True)
    for c in categorical:
        out[c] = out[c].astype(str).str.strip()
    return out, names, continuous, categorical, "class", blob, dropped, names[:6]


# ------------------------------------------------------------------------------------------------ UCI
def _uci_cfg(name):
    from teacher_demo import extreme_dataset_runner as uci
    from teacher_demo.public_next12_registry import REGISTRY as next12
    if name in uci.REGISTRY:
        return deepcopy(uci.REGISTRY[name])
    if name in next12:
        return deepcopy(next12[name])
    base = {"balance_scale": 12, "car_evaluation": 19, "hayes_roth": 44}
    return {"id": base[name], "name": name, "max_features": 6, "feature_mode": "ALL_CATEGORICAL"}


def _label_transform(labels, how):
    if how == "adult_income_strip_period":
        return labels.str.strip().str.removesuffix(".")
    thresholds = {"wine_quality_binary_ge6": (6, ">=", "HIGH_QUALITY_GE6", "LOW_QUALITY_LT6"),
                  "heart_disease_binary_gt0": (0, ">", "PRESENT_GT0", "ABSENT_0"),
                  "student_final_grade_ge10": (10, ">=", "PASS_GE10", "FAIL_LT10")}
    if how in thresholds:
        t, op, hi, lo = thresholds[how]
        v = pd.to_numeric(labels, errors="raise").astype(float).fillna(float("-inf"))
        return pd.Series(np.where(v >= t if op == ">=" else v > t, hi, lo), dtype="string")
    if how:
        raise ValueError(f"unknown label transform {how}")
    return labels


def load_uci_full(name):
    from roughset.schema import clean_column_name
    from experiments.full_scale_20261118.sources import fetch_uci_with_raw
    cfg = _uci_cfg(name)
    dataset, blob = fetch_uci_with_raw(cfg["id"])
    x = dataset.data.features.copy().reset_index(drop=True)
    y = dataset.data.targets.copy().reset_index(drop=True)
    if isinstance(y, pd.Series):
        y = y.to_frame("class")
    x.columns = [clean_column_name(c) for c in x.columns]
    tnames = [clean_column_name(c) for c in y.columns]
    idx = tnames.index(cfg["target_column"]) if cfg.get("target_column") else 0
    if not cfg.get("target_column") and len(tnames) != 1:
        raise ValueError(f"{name}: expected one target, found {tnames}")
    labels = _label_transform(y.iloc[:, idx].astype("string"), cfg.get("label_transform"))
    feats = list(x.columns)
    frozen_cols = list(cfg.get("feature_columns") or feats[:cfg["max_features"]])[:6]
    mode = cfg["feature_mode"]
    if mode == "ALL_CATEGORICAL":
        continuous = []
    elif mode == "ALL_CONTINUOUS":
        continuous = [c for c in feats if c in frozen_cols or _numeric_many(x[c])]
    else:
        declared = (list(cfg.get("continuous_columns", [])) if mode == "EXPLICIT_MIXED"
                    else [c for c in frozen_cols if c in ("wife_age", "num_children")])
        continuous = [c for c in feats if c in declared or (c not in frozen_cols and _numeric_many(x[c]))]
    frame = x.copy()
    frame["class"] = labels.astype("string")
    if cfg.get("drop_incomplete_source_rows"):
        frame = frame[frame[feats].notna().all(axis=1)]
    out, dropped = fixed_cohort(frame, feats, continuous, "class", "__MISSING_FEATURE__")
    return out, feats, continuous, [c for c in feats if c not in continuous], "class", blob, dropped, frozen_cols


# ------------------------------------------------------------------------------------------- dispatch
def load_full(dataset: str, cache_dir: str = "data_cache/phase3") -> FullSource:
    if dataset in PERMANENTLY_EXCLUDED:
        raise Excluded(f"{dataset}: EXCLUDED_RESOURCE_LIMIT (permanent; separate remote contract required)")
    meta = frozen_meta(dataset)
    cohort, key = dataset.split(":", 1)
    if cohort == "PMLB":
        res = load_pmlb_full(meta["loader_name"])
    elif cohort == "OML51":
        res = load_openml_full(int(key.split("_")[1]), cache_dir)
    else:
        res = load_uci_full(meta["loader_name"])
    frame, feats, cont, cat, target, blob, dropped, frozen_cols = res
    raw_sha = hashlib.sha256(blob).hexdigest()
    if raw_sha != meta["raw_sha256"]:
        raise SourceMismatch(f"{dataset}: raw sha {raw_sha[:12]} != frozen {meta['raw_sha256'][:12]}")
    frame = frame[feats + [target]]
    return FullSource(dataset, frame, feats, cont, cat, target, raw_sha, _sha(frame), frozen_cols, dropped,
                      {"rule": "PHASE3_FULL_V1", "full_features": len(feats), "fixed_cohort_rows": len(frame)})


def load_cached(dataset: str, cache_dir: str) -> FullSource:
    """COMPUTE-stage loader: only a FETCH-stage cache entry whose content reproduces its recorded SHA."""
    import pickle
    if dataset in PERMANENTLY_EXCLUDED:
        raise Excluded(f"{dataset}: EXCLUDED_RESOURCE_LIMIT")
    stem = Path(cache_dir) / "prepared" / dataset.replace(":", "__", 1)
    rec = json.loads(stem.with_name(stem.name + ".json").read_text())   # DEFECT-V31-01: dotted names
    blob = stem.with_name(stem.name + ".pkl").read_bytes()
    if hashlib.sha256(blob).hexdigest() != rec.get("pickle_sha256"):
        raise SourceMismatch(f"{dataset}: cache pickle bytes do not match the FETCH record (not unpickled)")
    full = pickle.loads(blob)
    if full.dataset != dataset or _sha(full.frame) != rec["full_prepared_sha256"] or full.raw_sha256 != frozen_meta(dataset)["raw_sha256"]:
        raise SourceMismatch(f"{dataset}: cached frame does not reproduce its recorded SHA")
    return full


def _row_strings(frame, cols, target):
    parts = []
    for c in list(cols) + [target]:
        s = frame[c]
        as_num = pd.to_numeric(s.astype(str), errors="coerce")     # value comparison, independent of dtype
        parts.append(as_num.map(repr) if as_num.notna().all() else s.astype(str))
    return pd.concat(parts, axis=1).agg("\x1f".join, axis=1).tolist()


def compare_f6(full: FullSource, frozen_frame: pd.DataFrame, frozen_features, frozen_target) -> dict:
    """Row-by-row comparison of the frozen feature list on the fixed cohort vs the frozen prepared frame."""
    mine = _row_strings(full.frame, full.frozen_features, full.target)
    ref = _row_strings(frozen_frame, frozen_features, frozen_target)
    if mine == ref:
        status = "EQUIVALENT_SEQUENCE"
    elif len(mine) != len(ref) or sorted(mine) != sorted(ref):
        status = "COHORT_DIFFERENCE"
    else:
        status = "VALUE_DIFFERENCE"          # same multiset, different order -> splits would differ
    return {"dataset": full.dataset, "f6_status": status, "fixed_cohort_rows": len(mine), "frozen_rows": len(ref),
            "rows_only_in_frozen": max(0, len(ref) - len(set(mine) & set(ref))),
            "rows_only_in_fixed": max(0, len(mine) - len(set(mine) & set(ref))),
            "frozen_feature_map": json.dumps(dict(zip(full.frozen_features, frozen_features)))}
