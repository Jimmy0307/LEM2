"""Preflight prepared Parquet input before allocating a local-smoke table."""
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq


def read_local_parquet(path, features, *, max_rows=2000, max_features=24):
    if not isinstance(features, list) or any(not isinstance(x, str) for x in features):
        raise ValueError("features must be an ordered JSON array of names")
    if len(features) > max_features:
        raise ValueError("local smoke feature guard")
    parquet = pq.ParquetFile(Path(path))
    if parquet.metadata.num_rows > max_rows:
        raise ValueError("local smoke row guard")
    return pd.read_parquet(path)
