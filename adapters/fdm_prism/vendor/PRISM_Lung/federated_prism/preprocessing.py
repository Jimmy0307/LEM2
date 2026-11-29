"""Shared training-only equal-width or empirical-CDF HE transformations."""
import numpy as np
import pandas as pd
from .equal_width import GlobalDiscretizer
from .io import digest

def cdf_fit(values):
 unique,counts=np.unique(np.asarray(values,float),return_counts=True)
 return dict(unique=unique.tolist(),cumulative_counts=np.cumsum(counts).tolist(),n=int(sum(counts)),constant=len(unique)==1)

def cdf_transform(values,mapping):
 positions=np.searchsorted(np.asarray(mapping['unique']),np.asarray(values,float),side='right')
 cumulative=np.r_[0,np.asarray(mapping['cumulative_counts'],dtype=np.int64)]
 return cumulative[positions]/mapping['n']

def he_codes(values,mapping,k):
 u=cdf_transform(values,mapping)
 return np.ones(len(u),dtype=np.int16) if mapping['constant'] else np.searchsorted(np.linspace(0,1,k+1)[1:-1],u,side='right').astype(np.int16)+1


class SharedPreprocessor:
    def __init__(self, bins=4, method="equal_width"):
        if isinstance(bins, bool) or not isinstance(bins, int) or bins < 2:
            raise ValueError("bins must be an integer >= 2")
        if method not in ("equal_width", "histogram_equalization"):
            raise ValueError("Unsupported preprocessing method")
        self.bins, self.method = bins, method

    def fit(self, local_frames):
        if not local_frames or any(len(x) == 0 for x in local_frames):
            raise ValueError("Need nonempty training clients")
        self.width = GlobalDiscretizer(self.bins)
        stats = []
        for frame in local_frames:
            numeric = frame.select_dtypes(include="number")
            stats.append(dict(columns=list(frame), minimum=numeric.min().to_dict(),
                              maximum=numeric.max().to_dict()))
        self.width.fit_statistics(stats)
        self.cdf = {}
        if self.method == "histogram_equalization":
            # This batch HE requires pooled numeric training values; it does
            # not claim a privacy-preserving distributed CDF protocol.
            for name in self.width.boundaries:
                self.cdf[name] = cdf_fit(np.concatenate([x[name].to_numpy() for x in local_frames]))
        state = {"version": "workstation-v1", "method": self.method, "bins": self.bins,
                 "columns": self.width.columns,
                 "boundaries": {k: v.tolist() for k, v in self.width.boundaries.items()},
                 "cdf": self.cdf}
        self.metadata = dict(state, fingerprint=digest(state))
        return self

    def transform(self, X):
        out = self.width.transform(X)
        if self.method == "histogram_equalization":
            for name, mapping in self.cdf.items():
                out[name] = he_codes(X[name].to_numpy(), mapping, self.bins).astype(np.int64)
        return out
