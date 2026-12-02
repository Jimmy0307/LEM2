"""Build phase3/data/FROZEN_SOURCES_186.json from the frozen SOURCE.json files + frozen source registry (read-only).

usage: python -m phase3.build_frozen_sources /home/user/lem2_runs/protocol_602020_20261130/checkpoints
"""
from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

from experiments.full_scale_20261118.registry import source_registry

from .config import PERMANENTLY_EXCLUDED
from .loader import FROZEN_SOURCES

KEEP = ("cohort", "raw_sha256", "prepared_sha256", "features", "continuous", "categorical", "original_rows",
        "original_features", "original_feature_names", "used_rows", "source_url", "dynamic_types",
        "excluded_features", "dropped_classes")


def main(ckpt_root):
    reg = {r.dataset: r for r in source_registry().itertuples()}
    out = {}
    for f in sorted(glob.glob(f"{ckpt_root}/*/SOURCE.json")):
        d = json.loads(Path(f).read_text())
        ds = d["dataset"]
        if ds in PERMANENTLY_EXCLUDED:
            continue
        rec = {k: d.get(k) for k in KEEP}
        rec["loader_name"] = reg[ds].name if ds in reg else None
        out[ds] = rec
    if len(out) != 186:
        raise SystemExit(f"expected 186 datasets, got {len(out)}")
    FROZEN_SOURCES.parent.mkdir(parents=True, exist_ok=True)
    FROZEN_SOURCES.write_text(json.dumps(out, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    print(len(out), "datasets ->", FROZEN_SOURCES)


if __name__ == "__main__":
    main(sys.argv[1])
