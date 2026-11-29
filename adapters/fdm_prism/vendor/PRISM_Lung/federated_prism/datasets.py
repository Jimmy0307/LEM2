"""One explicit headered-CSV interface for every experiment name."""
from pathlib import Path
import csv
import hashlib

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[1]


def load_dataset(name: str, data_dir: Path, csv_path=None,
                 target_column="target", drop_columns=()):
    """Return features, string labels and provenance from the specified CSV.

    Relative csv_path values resolve against this project, never the working
    directory. name and data_dir remain accepted for caller compatibility;
    neither selects a source, schema, label mapping or preprocessing branch.
    Only headered CSVs are supported. No target aliases or headers are inferred.

    Preserve the former generic complete-case strategy: recognize pandas'
    default missing markers plus ?, empty strings and NA; strip string values
    and normalize whitespace-only/missing-marker values. After explicitly
    dropping columns, convert each whole column only when every observed value
    is numeric, then drop rows missing any retained feature or target and reset
    the index. There is no imputation. Labels become strings without renaming or
    binary conversion; categorical predictors remain categorical strings.
    The former breast-cancer-only missing-value rejection is no longer used.
    """
    if csv_path is None or not str(csv_path).strip():
        raise ValueError("CSV_PATH must explicitly specify a headered CSV; no dataset fallback is used")
    path = Path(csv_path).expanduser()
    if not path.is_absolute():
        path = PROJECT_DIR / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"CSV not found: {path}")

    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream), [])
    if not header or len(set(header)) != len(header) or any(not c.strip() for c in header):
        raise ValueError(f"CSV needs unique nonempty headers: {path}")
    if target_column not in header:
        raise ValueError(f"Target column {target_column!r} missing. Columns: {header}")
    if isinstance(drop_columns, str):
        raise ValueError('DROP_COLUMNS must be a sequence of column names; use ("id",) or ()')
    excluded = list(drop_columns)
    if target_column in excluded:
        raise ValueError(f"DROP_COLUMNS cannot include TARGET_COLUMN {target_column!r}")
    missing = [c for c in excluded if c not in header]
    if missing:
        raise ValueError(f"DROP_COLUMNS contains missing columns: {missing}. Columns: {header}")
    if not any(c != target_column and c not in excluded for c in header):
        raise ValueError("No feature columns remain after removing TARGET_COLUMN and DROP_COLUMNS")

    df = pd.read_csv(path, encoding="utf-8-sig", na_values=["?", "", "NA"],
                     float_precision="round_trip")
    before = len(df)
    df = df.apply(lambda col: col.map(lambda x: x.strip() if isinstance(x, str) else x))
    df = df.replace({"?": np.nan, "": np.nan})
    df = df.drop(columns=excluded)
    for c in df.columns:
        numeric = pd.to_numeric(df[c], errors="coerce")
        if numeric.notna().sum() == df[c].notna().sum():
            df[c] = numeric
    df = df.dropna().reset_index(drop=True)
    y = df.pop(target_column).astype(str).rename("target")
    if df.empty or y.nunique() < 2:
        raise ValueError("Need complete rows with at least two classes after complete-case dropna")
    return df, y, {
        "source": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "target_column": target_column, "feature_names": list(df.columns),
        "excluded_columns": excluded, "rows": len(df), "features": df.shape[1],
        "dropped_missing": before - len(df),
    }
