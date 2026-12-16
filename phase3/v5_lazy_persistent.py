"""Experimental persistent exact search using POS counterexample branches.

Each violated discernibility clause is necessary for any feasible extension.
Branches partition extensions by the first chosen attribute of that clause.
An empty persisted frontier establishes exhaustive optimality and enumeration.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

import numpy as np

from phase3.fast.reduct import CompressedTable, PosOracle, ReductStats
from phase3.fast.wide_exact import indices, violated_clauses
from phase3.v5_persistent_exact import _identity, _json, _minimum_solution, _solution_digest

VERSION = "v5-persistent-lazy-branch-1"
MODULUS = 1 << 256


def _node_token(node_id, chosen, forbidden):
    return int.from_bytes(hashlib.sha256(f"{node_id}:{chosen}:{forbidden}".encode("ascii")).digest(), "big")


def _frontier_summary(conn):
    count, xor, total = 0, 0, 0
    for node_id, chosen, forbidden in conn.execute("SELECT id,chosen,forbidden FROM frontier"):
        value = _node_token(node_id, chosen, forbidden)
        count += 1
        xor ^= value
        total = (total + value) % MODULUS
    return count, hex(xor), hex(total)


def _adjust_frontier(state, node_id, chosen, forbidden, direction):
    value = _node_token(node_id, chosen, forbidden)
    state["frontier_count"] += direction
    state["frontier_xor"] = hex(int(state["frontier_xor"], 16) ^ value)
    state["frontier_sum"] = hex((int(state["frontier_sum"], 16) + direction * value) % MODULUS)


def _setup(path, identity, full_pos, region, resume):
    path = Path(path)
    if not path.exists():
        if resume:
            raise FileNotFoundError(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=path.name + ".init.", suffix=".tmp", dir=path.parent)
        os.close(fd)
        try:
            init = sqlite3.connect(tmp, isolation_level=None)
            try:
                init.execute("PRAGMA synchronous=FULL")
                init.execute("BEGIN IMMEDIATE")
                init.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                init.execute("CREATE TABLE solutions (solution TEXT PRIMARY KEY)")
                init.execute("CREATE TABLE frontier (id INTEGER PRIMARY KEY, chosen TEXT NOT NULL, forbidden TEXT NOT NULL)")
                init.execute("INSERT INTO frontier VALUES (1, '0x0', '0x0')")
                root_token = _node_token(1, "0x0", "0x0")
                state = {"phase": "SEARCH", "best": None, "matches": 0, "selected": None,
                         "nodes_checked": 0, "solution_sha256": None, "frontier_count": 1,
                         "frontier_xor": hex(root_token), "frontier_sum": hex(root_token)}
                init.executemany("INSERT INTO metadata VALUES (?, ?)",
                                 [("identity", _json(identity)), ("full_pos", _json(full_pos)),
                                  ("full_positive_region", _json(region)), ("state", _json(state))])
                init.execute("COMMIT")
            finally:
                init.close()
            os.link(tmp, path)
        finally:
            os.unlink(tmp)
    elif not resume:
        raise FileExistsError(path)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        conn.execute("PRAGMA synchronous=FULL")
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
        metadata = dict(conn.execute("SELECT key,value FROM metadata"))
        if (json.loads(metadata["identity"]) != identity or json.loads(metadata["full_pos"]) != full_pos
                or json.loads(metadata["full_positive_region"]) != region):
            raise ValueError("checkpoint identity mismatch; resume refused")
        state = json.loads(metadata["state"])
        count = conn.execute("SELECT COUNT(*) FROM solutions").fetchone()[0]
        frontier, frontier_xor, frontier_sum = _frontier_summary(conn)
        if (state["phase"] not in {"SEARCH", "COMPLETE"} or count != state["matches"]
                or (count == 0) != (state["best"] is None)
                or (frontier, frontier_xor, frontier_sum) != (state["frontier_count"], state["frontier_xor"], state["frontier_sum"])
                or (state["phase"] == "COMPLETE" and (frontier != 0 or count == 0))):
            raise ValueError("inconsistent checkpoint state")
        if state["phase"] == "COMPLETE":
            if (state["solution_sha256"] != _solution_digest(conn)
                    or tuple(state["selected"]) != _minimum_solution(conn)):
                raise ValueError("completed solution integrity mismatch")
        return conn
    except BaseException:
        conn.close()
        raise


def search(frame, features, target, path, context, *, resume=False, max_seconds=60, max_nodes=None, batch_size=64):
    """Run bounded batches and return a partial state unless the frontier empties."""
    features = list(features)
    if max_seconds <= 0 or batch_size < 1 or (max_nodes is not None and max_nodes < 0):
        raise ValueError("invalid search limits")
    identity = _identity(frame, features, target, context)
    code = hashlib.sha256()
    for p in (Path(__file__), Path(__file__).parent / "v5_persistent_exact.py",
              Path(__file__).parent / "fast/reduct.py", Path(__file__).parent / "fast/wide_exact.py"):
        code.update(p.read_bytes())
    identity.update(version=VERSION, code_sha256=code.hexdigest())
    table = CompressedTable(frame, features, target)
    oracle = PosOracle(table, ReductStats())
    width = len(features)
    full_pos = oracle.pos(tuple(range(width)))
    if features:
        positive = (frame.groupby(features, dropna=False, observed=True, sort=False)[target]
                    .transform("nunique", dropna=False).to_numpy() == 1)
    else:
        positive = np.full(len(frame), frame[target].nunique(dropna=False) == 1, dtype=bool)
    if int(np.count_nonzero(positive)) != full_pos:
        raise RuntimeError("full positive region does not match oracle")
    packed = np.packbits(positive, bitorder="little").tobytes()
    region = {"encoding": "base64-packbits-little-row-position", "data": base64.b64encode(packed).decode("ascii"),
              "sha256": hashlib.sha256(packed).hexdigest(), "n_bits": len(frame)}
    conn = _setup(path, identity, full_pos, region, resume)
    started, evaluated = time.monotonic(), 0
    try:
        while time.monotonic() - started < max_seconds and (max_nodes is None or evaluated < max_nodes):
            conn.execute("BEGIN IMMEDIATE")
            try:
                state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
                if state["phase"] == "COMPLETE":
                    conn.execute("COMMIT")
                    break
                for _ in range(batch_size):
                    if time.monotonic() - started >= max_seconds or (max_nodes is not None and evaluated >= max_nodes):
                        break
                    node = conn.execute("SELECT id, chosen, forbidden FROM frontier ORDER BY id DESC LIMIT 1").fetchone()
                    if node is None:
                        break
                    node_id, chosen_hex, forbidden_hex = node
                    chosen, forbidden = int(chosen_hex, 16), int(forbidden_hex, 16)
                    if chosen & forbidden or (chosen | forbidden) >> width:
                        raise ValueError("invalid search frontier node")
                    conn.execute("DELETE FROM frontier WHERE id=?", (node_id,))
                    _adjust_frontier(state, node_id, chosen_hex, forbidden_hex, -1)
                    state["nodes_checked"] += 1
                    evaluated += 1
                    size = chosen.bit_count()
                    best = state["best"]
                    if best is not None and size > best:
                        continue
                    bad = violated_clauses(table, chosen, limit=1)
                    if not bad:
                        if oracle.pos(tuple(indices(chosen))) != full_pos:
                            raise RuntimeError("candidate failed independent POS oracle")
                        solution = tuple(sorted(features[i] for i in indices(chosen)))
                        if best is None or size < best:
                            conn.execute("DELETE FROM solutions")
                            state.update(best=size, matches=0, selected=None)
                        if size == state["best"]:
                            inserted = conn.execute("INSERT OR IGNORE INTO solutions VALUES (?)", (_json(solution),)).rowcount
                            state["matches"] += inserted
                            if state["selected"] is None or solution < tuple(state["selected"]):
                                state["selected"] = list(solution)
                        continue
                    if best is not None and size >= best:
                        continue
                    available = bad[0] & ~forbidden
                    earlier = forbidden
                    for i in indices(available):
                        bit = 1 << i
                        child_chosen, child_forbidden = hex(chosen | bit), hex(earlier)
                        child = conn.execute("INSERT INTO frontier(chosen, forbidden) VALUES (?, ?)",
                                             (child_chosen, child_forbidden))
                        _adjust_frontier(state, child.lastrowid, child_chosen, child_forbidden, 1)
                        earlier |= bit
                remaining = conn.execute("SELECT COUNT(*) FROM frontier").fetchone()[0]
                if remaining != state["frontier_count"]:
                    raise RuntimeError("frontier count mismatch")
                if not remaining:
                    if state["frontier_xor"] != "0x0" or state["frontier_sum"] != "0x0":
                        raise RuntimeError("empty frontier integrity mismatch")
                    if state["best"] is None or tuple(state["selected"]) != _minimum_solution(conn):
                        raise RuntimeError("exhausted frontier without consistent feasible solution")
                    state["phase"] = "COMPLETE"
                    state["solution_sha256"] = _solution_digest(conn)
                conn.execute("UPDATE metadata SET value=? WHERE key='state'", (_json(state),))
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            if state["phase"] == "COMPLETE":
                break
        state = json.loads(conn.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
        complete = state["phase"] == "COMPLETE"
        return {"state": "REDUCT_COMPLETE" if complete else ("REDUCT_FEASIBLE" if state["best"] is not None else "REDUCT_SEARCHING"),
                "optimality_proven": complete, "enumeration_complete": complete,
                "minimum_size": state["best"] if complete else None, "feasible_upper_bound": state["best"],
                "candidate_count": state["matches"] if complete else None, "known_solutions_at_upper_bound": state["matches"],
                "selected_reduct": state["selected"] if complete else None, "nodes_checked": state["nodes_checked"],
                "remaining_nodes": conn.execute("SELECT COUNT(*) FROM frontier").fetchone()[0],
                "full_positive_region_size": full_pos, "full_positive_region": region,
                "full_dependency": full_pos / table.n if table.n else 0.0,
                "selected_dependency": full_pos / table.n if complete and table.n else (0.0 if complete else None),
                "full_feature_count": width, "original_features": features, "solution_sha256": state["solution_sha256"],
                "solution_storage_manifest": {"format": "sqlite-json-ordered", "version": VERSION}, "storage": str(Path(path))}
    finally:
        conn.close()
