"""Read-only inventory of V3 arm evidence; no inference of missing solutions."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

EXACT = {"C1", "F1", "F2", "F3", "F4"}


def inspect(path: Path) -> list[dict]:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    try:
        record = json.loads(data)
        arm, entry = record["arm"], record["entry"]
        if arm not in EXACT:
            return []
        status = entry.get("status", "MISSING")
        result = []
        if status == "OK" and arm != "F1":
            reducts = entry.get("reducts") or {}
            for scope, red in reducts.items():
                result.append({"scope": scope, "selected_reduct": json.dumps(red.get("reduct"), ensure_ascii=False),
                               "reported_candidate_count": red.get("candidates"),
                               "classification": "SELECTED_ONLY_UNVERIFIED"})
        elif status == "OK" and arm == "F1" and isinstance(entry.get("global_reduct"), list):
            result.append({"scope": "GLOBAL", "selected_reduct": json.dumps(entry["global_reduct"], ensure_ascii=False),
                           "reported_candidate_count": None, "classification": "SELECTED_ONLY_UNVERIFIED"})
        if not result:
            result.append({"scope": "", "selected_reduct": "", "reported_candidate_count": None,
                           "classification": "NO_RECOVERABLE_REDUCT"})
        for row in result:
            row.update(source=str(path), source_sha256=digest, arm=arm, arm_status=status,
                       candidate_set_complete=False, identity=json.dumps(record.get("ident"), sort_keys=True))
        return result
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return [{"source": str(path), "source_sha256": digest, "classification": "UNREADABLE_OR_UNRECOGNIZED",
                 "arm_status": type(exc).__name__, "candidate_set_complete": False}]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path, help="read-only source root")
    ap.add_argument("--out", type=Path, required=True, help="new CSV outside the source root")
    args = ap.parse_args()
    root, out = args.source.resolve(strict=True), args.out.resolve()
    if out == root or root in out.parents:
        ap.error("output must be outside the source root")
    if out.exists():
        ap.error("output already exists")
    fields = ["source", "source_sha256", "arm", "arm_status", "scope", "selected_reduct",
              "reported_candidate_count", "candidate_set_complete", "classification", "identity"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for path in sorted(root.rglob("*.json")):
            if path.parent.name == "arms" and not path.name.endswith(".attempts.json"):
                writer.writerows(inspect(path))


if __name__ == "__main__":
    main()
