"""Experimental SciPy/HiGHS lazy POS-preserving minimum-reduct portfolio backend.

Not wired into research execution. Solver optimal/infeasible status is numerical
solver evidence, not an independently checkable exact-arithmetic certificate.
"""
from __future__ import annotations

import time

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from phase3.fast.reduct import CompressedTable, PosOracle, ReductStats
from phase3.fast.wide_exact import indices, minimize_clauses, violated_clauses


def solve(frame, features, target, *, timeout_seconds=30, max_solutions=10000):
    """Two stages: optimize cardinality, then enumerate with blocking rows.

    Limits report partial state, never REDUCT_COMPLETE. Call only on a prepared
    table in an externally resource-guarded process.
    """
    features = list(features)
    if timeout_seconds <= 0 or max_solutions <= 0:
        raise ValueError("positive limits required")
    table = CompressedTable(frame, features, target)
    stats = ReductStats()
    oracle = PosOracle(table, stats)
    width = len(features)
    full = oracle.pos(tuple(range(width)))
    deadline = time.monotonic() + timeout_seconds
    clauses, blocked, solutions = (), [], []
    counters = {"milp_calls": 0, "witness_queries": 0, "constraint_count": 0}
    k_star = None
    metadata = {"solver": "scipy_highs_experimental", "full_feature_count": width,
                "full_positive_region_size": full, "full_dependency": full / table.n if table.n else 0.0,
                "original_features": features}

    def partial(reason):
        return {**metadata, "state": "REDUCT_ENUMERATION_PARTIAL" if k_star is not None else "REDUCT_RESOURCE_BLOCKED",
                "reason": reason, "minimum_size": k_star, "optimality_solver_reported": k_star is not None,
                "enumeration_complete": False, "solutions": sorted(solutions), "known_candidate_count": len(solutions),
                "exact_candidate_count": None, "counters": counters}

    if width == 0:
        return {**metadata, "state": "REDUCT_COMPLETE_EXPERIMENTAL", "minimum_size": 0, "solutions": [()], "candidate_count": 1,
                "selected_reduct": (), "selected_dependency": metadata["full_dependency"],
                "optimality_solver_reported": True, "enumeration_complete": True, "counters": counters,
                "certificate": "trivial_empty_universe"}
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return partial("TIME_LIMIT")
        rows, lower, upper = [], [], []
        for clause in clauses:
            rows.append([int(bool(clause & (1 << i))) for i in range(width)])
            lower.append(1); upper.append(np.inf)
        if k_star is not None:
            rows.append([1] * width); lower.append(k_star); upper.append(k_star)
            for mask in blocked:
                rows.append([int(bool(mask & (1 << i))) for i in range(width)])
                lower.append(-np.inf); upper.append(k_star - 1)
        constraints = LinearConstraint(np.asarray(rows, dtype=float), np.asarray(lower), np.asarray(upper)) if rows else None
        result = milp(np.ones(width), integrality=np.ones(width), bounds=Bounds(np.zeros(width), np.ones(width)),
                      constraints=constraints, options={"time_limit": remaining, "mip_rel_gap": 0.0})
        counters["milp_calls"] += 1
        counters["constraint_count"] = len(clauses)
        if result.status == 2 and k_star is not None:
            ordered = sorted(solutions)
            return {**metadata, "state": "REDUCT_COMPLETE_EXPERIMENTAL", "minimum_size": k_star, "solutions": ordered,
                    "candidate_count": len(ordered), "optimality_solver_reported": True,
                    "selected_reduct": ordered[0], "selected_dependency": metadata["full_dependency"],
                    "enumeration_complete": True, "counters": counters,
                    "certificate": "highs_optimal_then_infeasible_no_independent_proof"}
        if result.status != 0 or result.x is None:
            return partial(f"HIGHS_STATUS_{result.status}")
        rounded = np.rint(result.x)
        if np.any(np.abs(result.x - rounded) > 1e-7) or np.any((rounded < 0) | (rounded > 1)):
            return partial("NONINTEGRAL_SOLVER_RESULT")
        mask = sum(1 << i for i, value in enumerate(rounded) if value)
        if any(not mask & clause for clause in clauses) or (k_star is not None and mask.bit_count() != k_star):
            raise RuntimeError("solver returned a candidate violating integer constraints")
        if mask in blocked:
            raise RuntimeError("solver returned a blocked candidate")
        bad = violated_clauses(table, mask)
        counters["witness_queries"] += 1
        if bad:
            newer = minimize_clauses((*clauses, *bad))
            if newer == clauses:
                raise RuntimeError("non-progressing lazy constraints")
            clauses = newer
            continue
        if oracle.pos(tuple(indices(mask))) != full:
            raise RuntimeError("POS verification failed")
        if k_star is None:
            k_star = mask.bit_count()
            dual = getattr(result, "mip_dual_bound", None)
            if dual is not None and float(dual) <= k_star - 1 + 1e-7:
                k_star = None
                return partial("INSUFFICIENT_INTEGER_LOWER_BOUND")
        candidate = tuple(sorted(features[i] for i in indices(mask)))
        solutions.append(candidate)
        blocked.append(mask)
        if k_star == 0:
            return {**metadata, "state": "REDUCT_COMPLETE_EXPERIMENTAL", "minimum_size": 0, "solutions": [()], "candidate_count": 1,
                    "selected_reduct": (), "selected_dependency": metadata["full_dependency"],
                    "optimality_solver_reported": True, "enumeration_complete": True, "counters": counters,
                    "certificate": "trivial_empty_solution"}
        if len(solutions) >= max_solutions:
            return partial("SOLUTION_LIMIT")
