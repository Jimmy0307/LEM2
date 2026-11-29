"""Equal-width bins formed solely from federated training extrema."""
import numpy as np
import pandas as pd

class GlobalDiscretizer:
    """Shared boundaries; nominal attributes retain their original values."""
    def __init__(self, bins=4):
        """Set k; bin labels are 1..k."""
        if bins < 2:
            raise ValueError("bins must be >= 2")
        self.bins = bins
        self.boundaries = {}
        self.columns = None

    def fit_statistics(self, statistics):
        """Aggregate local extrema, without accepting patient-level rows."""
        if not statistics:
            raise ValueError("No clients")
        self.columns = statistics[0]["columns"]
        numeric = list(statistics[0]["minimum"])
        for stat in statistics:
            if stat["columns"] != self.columns or list(stat["minimum"]) != numeric:
                raise ValueError("Clients must share feature schema")
        for c in numeric:
            lo = min(s["minimum"][c] for s in statistics)
            hi = max(s["maximum"][c] for s in statistics)
            if not np.isfinite([lo, hi]).all():
                raise ValueError("Nonfinite extrema")
            self.boundaries[c] = np.linspace(lo, hi, self.bins + 1)
        return self

    def transform(self, X):
        """Use [left,right) bins, including max in last; clip test outliers.

        Interior-boundary equality belongs to the upper bin. Constant training
        columns always map to bin 1. Missing or infinite input is rejected.
        """
        if self.columns is None or list(X.columns) != self.columns:
            raise ValueError("Unfitted discretizer or mismatched schema")
        if X.isna().any().any():
            raise ValueError("Missing values must be handled before splitting")
        out = pd.DataFrame(index=X.index)
        for c in self.columns:
            if c in self.boundaries:
                values = X[c].to_numpy(dtype=float)
                if not np.isfinite(values).all():
                    raise ValueError("Nonfinite input")
                edges = self.boundaries[c]
                out[c] = np.ones(len(X), dtype=int) if edges[0] == edges[-1] else np.searchsorted(edges[1:-1], values, side="right") + 1
            else:
                out[c] = X[c].astype(str)
        return out
