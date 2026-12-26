"""Dataset panel for the closure study: public UCI files, all predictors, no label used in any preprocessing.

Raw files are NOT stored in Git. `python -m experiments.closure_20261223.data --fetch` downloads them; every raw file
is SHA-256 fingerprinted and compared with SOURCES.json, so a changed upstream file stops the run.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import urllib.request
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW_ROOT = Path(os.environ.get("LEM2_CLOSURE_RAW", HERE.parents[2] / "data_cache" / "closure_raw"))
SOURCES = HERE / "SOURCES.json"
UCI = "https://archive.ics.uci.edu/static/public/"


@dataclass(frozen=True)
class Spec:
    slug: str            # UCI static path
    member: str          # file inside the zip ("a|b" = concatenate)
    target: str
    columns: tuple       # () = header in file
    continuous: tuple = ()
    sep: str = ","
    drop: tuple = ()
    group: str = ""      # subject identifier (never a predictor)


def _c(prefix, n):
    return tuple(f"{prefix}{i}" for i in range(1, n + 1))


SPECS = {
    "nursery": Spec("76/nursery", "nursery.data", "class",
                    ("parents", "has_nurs", "form", "children", "housing", "finance", "social", "health", "class")),
    "car": Spec("19/car+evaluation", "car.data", "class",
                ("buying", "maint", "doors", "persons", "lug_boot", "safety", "class")),
    "tictactoe": Spec("101/tic+tac+toe+endgame", "tic-tac-toe.data", "class", (*_c("s", 9), "class")),
    "balance": Spec("12/balance+scale", "balance-scale.data", "class", ("class", "lw", "ld", "rw", "rd")),
    "krkp": Spec("22/chess+king+rook+vs+king+pawn", "kr-vs-kp.data", "class", (*_c("f", 36), "class")),
    "mushroom": Spec("73/mushroom", "agaricus-lepiota.data", "class", ("class", *_c("m", 22))),
    "voting": Spec("105/congressional+voting+records", "house-votes-84.data", "class", ("class", *_c("v", 16))),
    "cmc": Spec("30/contraceptive+method+choice", "cmc.data", "class",
                ("wife_age", "wife_edu", "husb_edu", "children", "religion", "working", "husb_occ", "living",
                 "media", "class"), ("wife_age", "children")),
    "german": Spec("144/statlog+german+credit+data", "german.data", "class", (*_c("a", 20), "class"),
                   ("a2", "a5", "a13"), sep=" "),
    "heart": Spec("45/heart+disease", "processed.cleveland.data", "class",
                  ("age", "sex", "cp", "trestbps", "chol", "fbs", "restecg", "thalach", "exang", "oldpeak", "slope",
                   "ca", "thal", "class"), ("age", "trestbps", "chol", "thalach", "oldpeak")),
    "wdbc": Spec("17/breast+cancer+wisconsin+diagnostic", "wdbc.data", "class", ("id", "class", *_c("w", 30)),
                 _c("w", 30), drop=("id",)),
    "glass": Spec("42/glass+identification", "glass.data", "class", ("id", *_c("g", 9), "class"), _c("g", 9),
                  drop=("id",)),
    "yeast": Spec("110/yeast", "yeast.data", "class", ("name", *_c("y", 8), "class"), _c("y", 8), sep=r"\s+",
                  drop=("name",)),
    "vehicle": Spec("149/statlog+vehicle+silhouettes", "|".join(f"xa{c}.dat" for c in "abcdefghi"), "class",
                    (*_c("x", 18), "class"), _c("x", 18), sep=r"\s+"),
    # subject-identified datasets (E5 only)
    "parkinsons": Spec("174/parkinsons", "parkinsons.data", "status", (), ("*",), drop=("name",), group="__subject__"),
    "diabetes130": Spec("296/diabetes+130-us+hospitals+for+years+1999-2008", "diabetic_data.csv", "readmitted", (),
                        ("time_in_hospital", "num_lab_procedures", "num_procedures", "num_medications",
                         "number_outpatient", "number_emergency", "number_inpatient", "number_diagnoses"),
                        drop=("encounter_id", "patient_nbr", "weight", "payer_code", "medical_specialty", "diag_1",
                              "diag_2", "diag_3"), group="__subject__"),
}
MAIN_PANEL = tuple(k for k, s in SPECS.items() if not s.group)
GROUP_PANEL = tuple(k for k, s in SPECS.items() if s.group)
DIABETES_PATIENTS, DIABETES_SEED = 1000, 20261223


@dataclass
class Table:
    name: str
    frame: pd.DataFrame       # predictors + target + __row_id__ [+ __subject__]
    features: tuple
    continuous: tuple
    target: str
    raw_sha256: str
    prepared_sha256: str
    has_group: bool


def fetch(name: str) -> Path:
    out = RAW_ROOT / name
    spec = SPECS[name]
    if all((out / m).exists() for m in spec.member.split("|")):
        return out
    out.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(UCI + spec.slug + ".zip", timeout=120) as r:
        blob = r.read()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for m in spec.member.split("|"):
            (out / m).write_bytes(z.read(m))
    return out


def _read(name: str) -> tuple:
    spec, folder = SPECS[name], fetch(name)
    h, parts = hashlib.sha256(), []
    for m in spec.member.split("|"):
        blob = (folder / m).read_bytes()
        h.update(blob)
        kw = {"engine": "python"} if len(spec.sep) > 1 else {}
        parts.append(pd.read_csv(io.BytesIO(blob), sep=spec.sep, header=0 if not spec.columns else None,
                                 names=list(spec.columns) or None, dtype=str, keep_default_na=False,
                                 skipinitialspace=True, **kw))
    return pd.concat(parts, ignore_index=True), h.hexdigest()


def _subject(name: str, df: pd.DataFrame) -> pd.DataFrame:
    if name == "parkinsons":                      # phon_R01_S01_1 -> S01 (32 subjects per the data description)
        return df.assign(__subject__=df["name"].str.extract(r"_(S\d+)_")[0])
    visits = df["patient_nbr"].value_counts()
    repeat = np.array(sorted(visits.index[visits >= 2]))
    keep = np.random.default_rng(DIABETES_SEED).choice(repeat, DIABETES_PATIENTS, replace=False)
    df = df[df["patient_nbr"].isin(set(keep))].reset_index(drop=True)
    return df.assign(__subject__=pd.factorize(df["patient_nbr"])[0].astype(str))   # raw patient number is dropped


@lru_cache(maxsize=None)
def load(name: str, check: bool = True) -> Table:
    spec = SPECS[name]
    df, raw_sha = _read(name)
    if check:
        expected = json.loads(SOURCES.read_text(encoding="utf-8"))[name]["raw_sha256"]
        if expected != raw_sha:
            raise RuntimeError(f"{name}: raw SHA-256 {raw_sha} differs from SOURCES.json {expected}")
    if spec.group:
        df = _subject(name, df)
    df = df.drop(columns=list(spec.drop))
    df = df[df[spec.target].str.strip() != ""].reset_index(drop=True)
    features = tuple(c for c in df.columns if c not in (spec.target, "__subject__"))
    continuous = features if spec.continuous == ("*",) else spec.continuous
    for c in continuous:
        df[c] = pd.to_numeric(df[c])              # raises on a non-numeric value: nothing is silently coerced
    for c in df.columns:
        if c not in continuous:
            df[c] = df[c].astype(str).str.strip()
    digest = hashlib.sha256(df.to_csv(index=False, lineterminator="\n").encode()).hexdigest()
    df["__row_id__"] = np.arange(len(df))
    return Table(name, df, features, tuple(continuous), spec.target, raw_sha, digest, bool(spec.group))


def write_sources() -> None:
    out = {}
    for name, spec in SPECS.items():
        t = load(name, check=False)
        out[name] = {"url": UCI + spec.slug + ".zip", "member": spec.member, "raw_sha256": t.raw_sha256,
                     "prepared_sha256": t.prepared_sha256, "rows": len(t.frame), "features": len(t.features),
                     "continuous": len(t.continuous), "classes": int(t.frame[t.target].nunique()),
                     "subjects": int(t.frame["__subject__"].nunique()) if t.has_group else None,
                     "exact_duplicate_rows": int(t.frame.duplicated([*t.features, t.target]).sum())}
    SOURCES.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--write-sources", action="store_true")
    a = ap.parse_args()
    if a.write_sources:
        write_sources()
    for n in SPECS:
        t = load(n)
        print(n, len(t.frame), len(t.features), "ok")
