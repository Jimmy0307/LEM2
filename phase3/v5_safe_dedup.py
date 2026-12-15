"""Conservative in-memory grouping of reconstructed prepared reduct inputs.

Hashes are indexes only; byte-for-byte serialization and complete context must
match. This does not deduplicate historical selected-only evidence.
"""
from __future__ import annotations

import pickle

from phase3.v5_persistent_exact import _identity, _json


def group_inputs(records, *, max_retained_bytes=64 * 1024 * 1024):
    """Return groups of job IDs with safely identical prepared exact inputs.

    Distinct controls/clients and F3/F4 parity arms remain independent. If the
    retention budget is exhausted, further candidates become singletons.
    """
    if max_retained_bytes < 0:
        raise ValueError("negative retention budget")
    buckets, groups, seen, retained = {}, [], set(), 0
    for record in records:
        job_id, frame = record["job_id"], record["frame"]
        features, target, context = list(record["features"]), record["target"], record["context"]
        if not isinstance(job_id, str) or not job_id or job_id in seen:
            raise ValueError("job IDs must be nonempty and unique")
        seen.add(job_id)
        scope = context.get("training_scope") if isinstance(context, dict) else None
        if not isinstance(scope, dict) or scope.get("control") not in {"C1", "F1", "F2", "F3", "F4"} or not scope.get("scope"):
            raise ValueError("explicit exact control and client scope required")
        identity = _identity(frame, features, target, context)
        data = pickle.dumps(frame[features + [target]], protocol=5)
        key = _json({"identity": identity, "scope": scope, "target": target, "features": features, "context": context})
        match = None
        if scope["control"] not in {"F3", "F4"}:
            for index, original in buckets.get(key, ()):
                if original == data:
                    match = index
                    break
        if match is not None:
            groups[match].append(job_id)
        else:
            groups.append([job_id])
            if scope["control"] not in {"F3", "F4"} and retained + len(data) <= max_retained_bytes:
                buckets.setdefault(key, []).append((len(groups) - 1, data))
                retained += len(data)
    return groups
