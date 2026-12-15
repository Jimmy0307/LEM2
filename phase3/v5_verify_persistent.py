"""Independent small-table verification of persisted complete candidate sets."""
from __future__ import annotations

from roughset.reduct import _positive_region_size, find_exact_minimum_cardinality_reducts
from phase3.v5_persistent_exact import iter_solutions, search


def verify(frame, features, target, path, context, *, exhaustive_width=10, max_candidates=10000):
    features = list(features)
    if not 0 <= exhaustive_width <= 10 or max_candidates < 1:
        raise ValueError("verification limits invalid")
    # Validates checkpoint identity and finished-store checksum without advancing it.
    state = search(frame, features, target, path, context, resume=True, max_evaluations=0)
    if not state["enumeration_complete"]:
        return {"status": "INCOMPLETE", "complete_set_independently_verified": False}
    frozen_full = _positive_region_size(frame, features, target)
    if frozen_full != state["full_positive_region_size"]:
        return {"status": "FAIL_FULL_POS", "complete_set_independently_verified": False}
    expected = None
    if len(features) <= exhaustive_width:
        expected = {tuple(sorted(c)) for c in find_exact_minimum_cardinality_reducts(frame, features, target)}
    observed, selected, count = set(), None, 0
    for candidate in iter_solutions(path):
        count += 1
        if count > max_candidates:
            return {"status": "VERIFY_LIMIT", "checked_candidates": count - 1,
                    "complete_set_independently_verified": False}
        if (len(candidate) != state["minimum_size"] or len(set(candidate)) != len(candidate)
                or not set(candidate).issubset(features) or _positive_region_size(frame, candidate, target) != frozen_full):
            return {"status": "FAIL_CANDIDATE", "checked_candidates": count,
                    "complete_set_independently_verified": False}
        if expected is not None:
            observed.add(candidate)
        if selected is None or candidate < selected:
            selected = candidate
    if count != state["candidate_count"] or selected != tuple(state["selected_reduct"]):
        return {"status": "FAIL_COUNT_OR_SELECTION", "complete_set_independently_verified": False}
    if expected is None:
        return {"status": "CANDIDATES_VALID_COMPLETENESS_NOT_INDEPENDENTLY_REPROVEN", "checked_candidates": count,
                "complete_set_independently_verified": False}
    if expected != observed:
        return {"status": "FAIL_COMPLETE_SET", "checked_candidates": count,
                "complete_set_independently_verified": False}
    return {"status": "PASS_COMPLETE_SET", "checked_candidates": count,
            "full_positive_region_size": frozen_full, "minimum_size": state["minimum_size"],
            "selected_reduct": list(selected), "complete_set_independently_verified": True}
