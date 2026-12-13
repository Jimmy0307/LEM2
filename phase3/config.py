"""Frozen Phase 3 analysis parameters (FEATURE_SCALING_PREREGISTRATION.md mirrors these values).

Changing any value after the preregistration hash is recorded requires a new preregistration version; the
runner writes PARAMS_SHA256 into every checkpoint and refuses to resume a directory frozen with another value.
"""
from __future__ import annotations

import hashlib
import json

PREREG_VERSION = "phase3-wide-diagnostic-20261213"
SELECTION_SEED = 20261203                 # DATASET50 selection (select_dataset50.py)
ORDERING_SEED = 20261203                  # RANDOM ordering / NOISE values: default_rng([ORDERING_SEED, seed, stream])
SEEDS_PILOT = tuple(range(1, 11))         # 10-seed pilot
SEEDS_FULL = tuple(range(1, 43))          # existing 42 seeds
PROTOCOLS_MAIN = ("80_20", "60_20_20")
PROTOCOLS_SENSITIVITY = ("64_16_20",)
BUDGETS = (2, 4, 6, 8, 12, 16)            # plus "FULL"
ORDERINGS = ("SOURCE", "MI_TRAIN", "RANDOM", "NOISE")
NOISE_SHARE = 0.25                        # NOISE: max(1, round(0.25 k)) uniform 3-level label-free columns
NOISE_LEVELS = 3
DISCRETIZER = "EQUAL_WIDTH_3"
N_CLIENTS = 3
VARIANTS = ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK")
PRIMARY_POLICY = "STANDARD_VOTING"
# Exact minimum-cardinality reduct: attempted only up to this many condition attributes; larger -> RESOURCE_BLOCKED
MAX_EXACT_FEATURES = 54
MODEL_TIMEOUT_SECONDS_LOCAL = 600
MODEL_TIMEOUT_SECONDS_REMOTE = 3600
MODEL_MEMORY_GIB_LOCAL = 2
LOCAL_SMOKE_MAX_ROWS = 2000               # local runs refuse larger datasets ("所有大型資料禁止本機執行")
LOCAL_SMOKE_MAX_FEATURES = 24
LOCAL_SMOKE_MAX_MODELS = 400
PERMANENTLY_EXCLUDED = ("OML51:openml_1169", "OML51:openml_42732")

# Controls. reduct: NONE (all budget attributes), EXACT_GLOBAL (exact minimum on pooled train),
# EXACT_LOCAL (exact minimum per client, = frozen V1), GREEDY_* (roughset.reduct_fast.greedy_pos, labelled).
CONTROLS = {
    "C0": dict(system="CENTRALIZED", reduct="NONE", label="Centralized, all budget features, no reduct"),
    "C1": dict(system="CENTRALIZED", reduct="EXACT_LOCAL", label="Centralized, exact minimum reduct (= V1 CENTRALIZED)"),
    "F0": dict(system="FED_IID", reduct="NONE", label="IID local LEM2 without reduct"),
    "F1": dict(system="FED_IID", reduct="EXACT_GLOBAL", label="IID, shared global exact reduct (mechanism control)"),
    "F2": dict(system="FED_IID", reduct="EXACT_LOCAL", label="IID, local exact reducts (= V1 FED_IID)"),
    "F3": dict(system="RECOMBINE", reduct="EXACT_LOCAL", label="IID partition then recombine to central order"),
    "F4": dict(system="ONE_CLIENT", reduct="EXACT_LOCAL", label="One-client federation path"),
    "C1G": dict(system="CENTRALIZED", reduct="GREEDY_LOCAL", label="Centralized, GREEDY reduct (not exact)"),
    "F2G": dict(system="FED_IID", reduct="GREEDY_LOCAL", label="IID, local GREEDY reducts (not exact)"),
}
# All controls for SOURCE and MI_TRAIN; RANDOM and NOISE run the two main arms plus their greedy versions.
CONTROLS_BY_ORDERING = {"SOURCE": tuple(CONTROLS), "MI_TRAIN": tuple(CONTROLS),
                        "RANDOM": ("C1", "F2", "C1G", "F2G"), "NOISE": ("C1", "F2", "C1G", "F2G")}
# Row-level evidence: "all" = every arm (10-seed pilot); "core" = C0/C1/F0/F1/F2 under SOURCE and MI_TRAIN only
EVIDENCE_CORE = {"controls": ("C0", "C1", "F0", "F1", "F2"), "orderings": ("SOURCE", "MI_TRAIN")}
# Amendment A4 (2026-12-04): formal stages write NO per-row evidence (storage ~0.7 TB otherwise). The exact
# gap decomposition is computed from per-state counts in every aggregate row; acceptance keeps per-row evidence
# on its 3 small datasets to prove aggregate == row-level. Paired row transitions are NOT available formally.
ROW_EVIDENCE_BY_STAGE = {"acceptance": "all", "pilot": "none", "full": "none"}
EXACT_PARITY_PAIRS = (("F3", "C1"), ("F4", "C1"))     # must be identical; failure stops the line


def params() -> dict:
    return {k: v for k, v in globals().items() if k.isupper() and not k.startswith("_")}


def params_sha256() -> str:
    return hashlib.sha256(json.dumps(params(), sort_keys=True, default=str).encode()).hexdigest()
