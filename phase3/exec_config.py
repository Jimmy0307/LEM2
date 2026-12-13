"""Phase 3 V3 execution configuration (Amendment A5). NOT part of the scientific parameters.

``phase3/config.py`` is byte-identical to V2 (tag phase3-remote-v2-20261204): ``config.params_sha256()`` hashes every
upper-case name in that module, so nothing may be added there. This module holds what A5 changes: the computation
path (proven-identical exact accelerations) and execution / resource settings. It also classifies the frozen V2
parameter set into scientific parameters, resource limits and local execution guards, and hashes each class.

Ablation switches (``Opts``) select between the frozen call and its V3 replacement. Every combination must produce
identical scientific output (tests/test_phase3_v3_equivalence.py); they exist only to measure each optimisation.
Set via LEM2_V3_OPTS="fast_reduct=0,bitset_support=0" (recorded in RUN_MANIFEST.json, volatile in checkpoints).
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, fields, replace

from . import config as C

EXECUTION_VERSION = "phase3-v4-wide-diagnostic-20261213"
AMENDMENT = "EXPERIMENTAL_WIDE_NOT_APPROVED_PREREGISTRATION"
V2_PARAMS_SHA256 = "a55bfdfb58914525ddaa530af28f16009111c4ade69e82df8b02b711d363157c"

# Classification of the frozen config.params() keys (A5 §2). Every key must be in exactly one class.
RESOURCE_LIMIT_KEYS = ("MODEL_TIMEOUT_SECONDS_LOCAL", "MODEL_TIMEOUT_SECONDS_REMOTE", "MODEL_MEMORY_GIB_LOCAL")
LOCAL_GUARD_KEYS = ("LOCAL_SMOKE_MAX_ROWS", "LOCAL_SMOKE_MAX_FEATURES", "LOCAL_SMOKE_MAX_MODELS")


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def classified_params() -> dict:
    p = C.params()
    res = {k: p[k] for k in RESOURCE_LIMIT_KEYS}
    loc = {k: p[k] for k in LOCAL_GUARD_KEYS}
    sci = {k: v for k, v in p.items() if k not in res and k not in loc}
    return {"scientific": sci, "resource_limits": res, "local_execution_guards": loc}


def param_hashes() -> dict:
    cp = classified_params()
    return {"params_sha256": C.params_sha256(),            # legacy V2 hash over all keys (must stay a55bfdfb...)
            "scientific_params_sha256": _sha(cp["scientific"]),
            "resource_limits_sha256": _sha(cp["resource_limits"]),
            "local_execution_guards_sha256": _sha(cp["local_execution_guards"])}


@dataclass(frozen=True)
class Opts:
    fast_reduct: bool = True             # compressed-table exact search (else frozen select_minimum_reduct)
    core_pruning: bool = True            # core pruning inside the fast search
    slim_lem2: bool = True               # LEM2 receives reduct columns + decision only
    greedy_iter: bool = True             # iterative partition cache (else frozen greedy_pos; RecursionError >= ~1000 attrs)
    greedy_cache_bytes: int = 1 << 30    # partition-cache byte budget for greedy (frozen default 4096 x n x 8 B)
    disc_reuse: bool = True              # one EW3 fit + apply per budget for the shared-layout arms (not F3/F4)
    f1_compatible_reduct: bool = True    # F1 global reduct = C1 result when the reduct input keys are equal
    rule_table_cache: bool = True        # per-frame string columns cached in rule_table
    b2_reuse: bool = True                # B2 outputs copied from A when variant_matrix returns M itself
    single_dedup: bool = True            # one packbits/unique per matrix for all six policies
    bitset_support: bool = True          # bitset unions for the three support policies
    bitset_memo_limit: int = 2_000_000
    lean_evidence: bool = True           # candidate strings only where stored / parity arms; drop arrays after use

    def as_dict(self) -> dict:
        return asdict(self)


def opts_from_env(env=None) -> Opts:
    raw = (env if env is not None else os.environ).get("LEM2_V3_OPTS", "").strip()
    if not raw:
        return Opts()
    kinds = {f.name: f.type for f in fields(Opts)}
    upd = {}
    for item in raw.split(","):
        k, _, v = item.partition("=")
        k = k.strip()
        if k not in kinds:
            raise ValueError(f"unknown V3 option {k!r}")
        upd[k] = int(v) if kinds[k] in (int, "int") else v.strip() not in ("0", "false", "False", "")
    return replace(Opts(), **upd)


OPTS = opts_from_env()
