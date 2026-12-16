"""Transactional exhaustive all-minimum POS reduct search for prepared tables.

This conservative experimental backend checkpoints between bounded batches;
it does not approximate or infer missing solutions. Worst case is exponential.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
from pathlib import Path
import pickle
import platform
import sqlite3
import tempfile
import time

import numpy as np
import pandas as pd

from phase3.fast.reduct import CompressedTable, PosOracle, ReductStats

VERSION = "v5-persistent-exhaustive-1"
CONTEXT_FIELDS = ("dataset_fingerprint", "training_scope", "row_identity", "discretization", "scientific_parameters")


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _identity(frame, features, target, context):
    if not isinstance(context, dict) or any(not context.get(k) for k in CONTEXT_FIELDS):
        raise ValueError("complete training-scope context required")
    if (not isinstance(target, str) or any(not isinstance(f, str) for f in features)
            or len(set(features)) != len(features) or len(set(frame.columns)) != len(frame.columns)
            or target in features or target not in frame or any(f not in frame for f in features)):
        raise ValueError("invalid condition or decision columns")
    code = hashlib.sha256()
    for p in (Path(__file__), Path(__file__).parent / "fast/reduct.py"):
        code.update(p.read_bytes())
    return {"version": VERSION, "input_sha256": hashlib.sha256(
                pickle.dumps(frame[features + [target]], protocol=5)).hexdigest(),
            "code_sha256": code.hexdigest(), "features": features, "target": target, "context": context,
            "python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__}


def _next_combination(combo, width):
    values = list(combo)
    for i in range(len(values) - 1, -1, -1):
        if values[i] < width - len(values) + i:
            values[i] += 1
            for j in range(i + 1, len(values)):
                values[j] = values[j - 1] + 1
            return values
    return None


def _solution_digest(conn):
    h = hashlib.sha256()
    for (item,) in conn.execute("SELECT solution FROM solutions ORDER BY solution COLLATE BINARY"):
        encoded = item.encode("utf-8")
        h.update(len(encoded).to_bytes(8, "big"))
        h.update(encoded)
    return h.hexdigest()


def _minimum_solution(conn):
    selected = None
    for (item,) in conn.execute("SELECT solution FROM solutions"):
        candidate = tuple(json.loads(item))
        if selected is None or candidate < selected:
            selected = candidate
    return selected


def _validate_state(state, width):
    k, phase, combo = state["k"], state["phase"], state["next"]
    if type(k) is not int or not 0 <= k <= width or phase not in {"SEARCH", "COMPLETE"}:
        raise ValueError("invalid checkpoint state")
    if type(state["matches"]) is not int or not 0 <= state["matches"] <= math.comb(width, k):
        raise ValueError("invalid checkpoint solution count")
    selected = state.get("selected")
    if ((state["matches"] == 0 and selected is not None) or
            (state["matches"] > 0 and (not isinstance(selected, list) or len(selected) != k
                                      or any(not isinstance(x, str) for x in selected)
                                      or selected != sorted(set(selected))))):
        raise ValueError("invalid checkpoint selected reduct")
    if type(state["subsets_checked"]) is not int or state["subsets_checked"] < 0:
        raise ValueError("invalid checkpoint subset count")
    before = sum(math.comb(width, size) for size in range(k))
    if phase == "COMPLETE":
        if combo is not None or state["matches"] == 0 or state["subsets_checked"] != before + math.comb(width, k):
            raise ValueError("incomplete enumeration frontier")
        return
    if (not isinstance(combo, list) or len(combo) != k or
            any(not isinstance(v, int) for v in combo) or
            any(v < 0 or v >= width for v in combo) or
            any(combo[i] >= combo[i + 1] for i in range(len(combo) - 1))):
        raise ValueError("invalid checkpoint frontier")
    rank, previous = 0, -1
    for i, value in enumerate(combo):
        for skipped in range(previous + 1, value):
            rank += math.comb(width - skipped - 1, k - i - 1)
        previous = value
    if state["subsets_checked"] != before + rank:
        raise ValueError("checkpoint frontier count mismatch")


def _open(path, identity, full_pos, positive_region, resume):
    path = Path(path)
    if not path.exists():
        if resume:
            raise FileNotFoundError(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=path.name + ".init.", suffix=".tmp", dir=path.parent)
        os.close(fd)
        try:
            initial = sqlite3.connect(temporary, timeout=10, isolation_level=None)
            try:
                initial.execute("PRAGMA synchronous=FULL")
                initial.execute("BEGIN IMMEDIATE")
                initial.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                initial.execute("CREATE TABLE solutions (solution TEXT PRIMARY KEY)")
                state = {"phase": "SEARCH", "k": 0, "next": [], "matches": 0, "selected": None,
                         "subsets_checked": 0, "solution_sha256": None}
                initial.executemany("INSERT INTO metadata VALUES (?, ?)",
                                    [("identity", _json(identity)), ("full_pos", _json(full_pos)),
                                     ("full_positive_region", _json(positive_region)), ("state", _json(state))])
                initial.execute("COMMIT")
            finally:
                initial.close()
            # An interrupted initialization never publishes an incomplete database.
            os.link(temporary, path)
        finally:
            os.unlink(temporary)
    else:
        if not resume:
            raise FileExistsError(path)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        conn.execute("PRAGMA synchronous=FULL")
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
        data = dict(conn.execute("SELECT key, value FROM metadata"))
        if (json.loads(data["identity"]) != identity or json.loads(data["full_pos"]) != full_pos
                or json.loads(data["full_positive_region"]) != positive_region):
            raise ValueError("checkpoint identity mismatch; resume refused")
        state = json.loads(data["state"])
        _validate_state(state, len(identity["features"]))
        actual = conn.execute("SELECT COUNT(*) FROM solutions").fetchone()[0]
        if actual != state["matches"]:
            raise ValueError("checkpoint solution count mismatch; resume refused")
        if state["phase"] == "COMPLETE":
            if state["solution_sha256"] != _solution_digest(conn):
                raise ValueError("checkpoint solution digest mismatch; resume refused")
            if tuple(state["selected"]) != _minimum_solution(conn):
                raise ValueError("checkpoint selected reduct is not lexicographically first")
        if state["matches"] and not conn.execute("SELECT 1 FROM solutions WHERE solution=?", (_json(state["selected"]),)).fetchone():
            raise ValueError("checkpoint selected reduct not in solutions")
        return conn
    except BaseException:
        conn.close()
        raise


def search(frame, features, target, path, context, *, resume=False, max_seconds=60,
           max_evaluations=None, batch_size=128):
    """Search or resume; persisted frontier is the next unexamined subset.

    A transaction commits each batch of POS checks, cursor and solutions
    together. A killed process replays at most the uncommitted batch.
    """
    features = list(features)
    if max_seconds <= 0 or batch_size < 1 or (max_evaluations is not None and max_evaluations < 0):
        raise ValueError("invalid search limit")
    identity = _identity(frame, features, target, context)
    table = CompressedTable(frame, features, target)
    oracle = PosOracle(table, ReductStats())
    full_pos = oracle.pos(tuple(range(len(features))))
    if features:
        positive = (frame.groupby(features, dropna=False, observed=True, sort=False)[target]
                    .transform("nunique", dropna=False).to_numpy() == 1)
    else:
        positive = np.full(len(frame), frame[target].nunique(dropna=False) == 1, dtype=bool)
    if int(np.count_nonzero(positive)) != full_pos:
        raise RuntimeError("full positive-region membership disagrees with POS oracle")
    packed = np.packbits(positive, bitorder="little").tobytes()
    positive_region = {"encoding": "base64-packbits-little-row-position", "data": base64.b64encode(packed).decode("ascii"),
                       "sha256": hashlib.sha256(packed).hexdigest(), "n_bits": len(frame)}
    conn = _open(path, identity, full_pos, positive_region, resume)
    started, evaluated = time.monotonic(), 0
    reason = "LIMIT"
    try:
        while time.monotonic() - started < max_seconds and (max_evaluations is None or evaluated < max_evaluations):
            conn.execute("BEGIN IMMEDIATE")
            try:
                state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
                if state["phase"] == "COMPLETE":
                    conn.execute("COMMIT")
                    break
                for _ in range(batch_size):
                    if (time.monotonic() - started >= max_seconds or
                            (max_evaluations is not None and evaluated >= max_evaluations)):
                        break
                    combo = state["next"]
                    if combo is None or len(combo) != state["k"]:
                        raise RuntimeError("invalid persisted frontier")
                    if oracle.pos(tuple(combo)) == full_pos:
                        solution = tuple(sorted(features[i] for i in combo))
                        conn.execute("INSERT INTO solutions(solution) VALUES (?)", (_json(solution),))
                        state["matches"] += 1
                        if state["selected"] is None or solution < tuple(state["selected"]):
                            state["selected"] = list(solution)
                    state["subsets_checked"] += 1
                    evaluated += 1
                    nxt = _next_combination(combo, len(features))
                    if nxt is not None:
                        state["next"] = nxt
                    elif state["matches"]:
                        state["phase"] = "COMPLETE"
                        state["next"] = None
                        _validate_state(state, len(features))
                        if tuple(state["selected"]) != _minimum_solution(conn):
                            raise RuntimeError("selected reduct does not match enumerated solutions")
                        state["solution_sha256"] = _solution_digest(conn)
                        break
                    elif state["k"] < len(features):
                        state["k"] += 1
                        state["next"] = list(range(state["k"]))
                    else:
                        raise RuntimeError("full feature set did not preserve full POS")
                conn.execute("UPDATE metadata SET value=? WHERE key='state'", (_json(state),))
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            if state["phase"] == "COMPLETE":
                break
        state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
        complete = state["phase"] == "COMPLETE"
        return {"state": "REDUCT_COMPLETE" if complete else
                ("REDUCT_ENUMERATION_PARTIAL" if state["matches"] else "REDUCT_SEARCHING"),
                "reason": None if complete else reason, "optimality_proven": bool(state["matches"]),
                "enumeration_complete": complete, "minimum_size": state["k"] if state["matches"] else None,
                "candidate_count": state["matches"] if complete else None, "known_solutions": state["matches"],
                "selected_reduct": state["selected"] if complete else None, "full_positive_region_size": full_pos,
                "full_positive_region": positive_region, "full_feature_count": len(features),
                "original_features": features, "selected_dependency": full_pos / table.n if complete and table.n else (0.0 if complete else None),
                "full_dependency": full_pos / table.n if table.n else 0.0, "subsets_checked": state["subsets_checked"],
                "solution_sha256": state["solution_sha256"], "storage": str(Path(path)),
                "solution_storage_manifest": {"format": "sqlite-json-ordered", "version": VERSION}}
    finally:
        conn.close()


def iter_solutions(path):
    """Stream complete solutions without materializing the candidate set."""
    conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
        if state["phase"] != "COMPLETE" or state["solution_sha256"] != _solution_digest(conn):
            raise ValueError("enumeration incomplete or solution integrity mismatch")
        for (value,) in conn.execute("SELECT solution FROM solutions ORDER BY solution COLLATE BINARY"):
            yield tuple(json.loads(value))
    finally:
        conn.close()
