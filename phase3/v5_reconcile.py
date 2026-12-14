"""Reconcile planned V5 arms against a read-only V3/V4 arm inventory."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
from pathlib import Path, PurePosixPath
import re

PATTERN = re.compile(r"^seed(\d+)__(80_20|60_20_20|64_16_20)__(SOURCE|MI_TRAIN|RANDOM|NOISE)__(F\d+|FULL)__(C1|F1|F2|F3|F4)\.json$")


def reconcile(plan, records):
    jobs = plan["jobs"]
    dataset_dirs = {j["dataset"].replace(":", "__", 1): j["dataset"] for j in jobs}
    if len(dataset_dirs) != len({j["dataset"] for j in jobs}):
        raise ValueError("ambiguous dataset directory encoding")
    indexed = {}
    for row in records:
        path = PurePosixPath(row["source"].replace("\\", "/"))
        if len(path.parts) < 3 or path.parent.name != "arms":
            continue
        match = PATTERN.fullmatch(path.name)
        dataset = dataset_dirs.get(path.parent.parent.name)
        if not match or dataset is None:
            continue
        seed, protocol, ordering, budget, arm = match.groups()
        if row.get("arm") != arm:
            continue
        key = (dataset, int(seed), protocol, ordering, budget, arm)
        indexed.setdefault(key, []).append(row)
    output = []
    for job in jobs:
        key = tuple(job[x] for x in ("dataset", "seed", "protocol", "ordering", "budget", "control"))
        rows = indexed.get(key, [])
        sources = {r["source"] for r in rows}
        scopes = {r["scope"] for r in rows if r.get("classification") == "SELECTED_ONLY_UNVERIFIED"}
        if not rows:
            status = "NO_ARM_CHECKPOINT"
        elif len(sources) != 1:
            status = "AMBIGUOUS_MULTIPLE_SOURCES"
        elif any(r.get("classification") != "SELECTED_ONLY_UNVERIFIED" for r in rows):
            status = "ARM_NO_RECOVERABLE_REDUCT"
        elif len(scopes) == job["expected_scopes"] and len(rows) == len(scopes):
            status = "SELECTED_ONLY_ALL_SCOPES_UNVERIFIED"
        else:
            status = "SELECTED_ONLY_PARTIAL_SCOPES"
        output.append({**{k: job[k] for k in ("job_id", "dataset", "seed", "protocol", "ordering", "budget", "control")},
                       "expected_scopes": job["expected_scopes"], "selected_scopes": len(scopes),
                       "evidence_status": status, "candidate_set_complete": False,
                       "source": next(iter(sources)) if len(sources) == 1 else ""})
    return output


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--arm-inventory", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    if out in (a.plan.resolve(), a.arm_inventory.resolve()):
        ap.error("output must not overwrite inputs")
    plan = json.loads(a.plan.read_text(encoding="utf-8"))
    opener = gzip.open if a.arm_inventory.suffix == ".gz" else open
    with opener(a.arm_inventory, "rt", encoding="utf-8", newline="") as f:
        rows = reconcile(plan, csv.DictReader(f))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="") as f:
        fields = ["job_id", "dataset", "seed", "protocol", "ordering", "budget", "control", "expected_scopes",
                  "selected_scopes", "evidence_status", "candidate_set_complete", "source"]
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"reconciled {len(rows)} planned control jobs; no historic result is promoted to full enumeration")


if __name__ == "__main__":
    main()
