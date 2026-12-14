"""Prepare exactly the training scopes used by the V4 Phase 3 controls."""
from __future__ import annotations

import pandas as pd

from fedrs import discretize as dz
from phase3 import config as C
from phase3.controls import BudgetDisc, raw_clients_for


def prepare_control(layout, features, continuous, categorical, target, control):
    """Return (condition names, cut model, {scope: discretized training frame})."""
    if control not in C.CONTROLS:
        raise ValueError(f"unknown control {control}")
    spec = C.CONTROLS[control]
    cond = dz.condition_columns(features, continuous)
    if spec["reduct"] == "NONE":
        return cond, None, {}
    system = spec["system"]
    if system in ("CENTRALIZED", "FED_IID"):
        disc = BudgetDisc(layout, continuous, categorical, target)
        cut, clients = disc.cut, disc.clients(system)
    else:
        raw = raw_clients_for(layout, system)
        cut = dz.fit_method(C.DISCRETIZER, raw, list(continuous), target, list(categorical))
        clients = {name: dz.apply_cuts(df, cut, target, categorical) for name, df in raw.items()}
    if spec["reduct"] == "EXACT_GLOBAL":
        return cond, cut, {"GLOBAL": pd.concat(list(clients.values()), ignore_index=True)}
    return cond, cut, clients
