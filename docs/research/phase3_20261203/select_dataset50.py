"""Task 2 - DATASET50 selection (pre-registered; outcome-blind).

Inputs (metadata only - NO accuracy / Centralized-vs-IID outcome is read for the formal 50):
  catalog  : DATASET_CATALOG_HUMAN_188.csv (research/expanded-42seeds-20261120, report_catalog 20261123T114229)
  sources  : SOURCE.json of protocol_602020_20261130 (raw_sha256, prepared_sha256, source_url)
Separately, the DIAGNOSTIC subset is drawn from the historical audit extremes; it is written to its own file and
is never pooled with the formal 50.

Pre-recorded rules
  R1 eligible = 186 Protocol-Scope datasets (188 catalog minus EXCLUDED_RESOURCE_LIMIT openml_1169, openml_42732).
  R2 feature bin on ORIGINAL feature count: B1 2-6 (10), B2 7-12 (10), B3 13-24 (15), B4 25+ (15).
  R3 inside a bin, cell = size_group x class_group; cell targets by largest-remainder proportional allocation,
     remainder ties broken by the bin RNG.
  R4 bin RNG = numpy.random.default_rng([SELECTION_SEED, bin_index]); one permutation of the bin's datasets
     (sorted by id first) defines the acceptance order AND the reserve order.
  R5 family cap: at most FAMILY_CAP datasets per family_key over the whole 50 (bins processed B1..B4).
     family_key = catalog family if present; else OML51 -> dataset id; else name prefix before the first '_'
     with trailing digits/'+' stripped (e.g. mfeat_*, analcatdata_*, GAMETES_*, monk1/2/3).
  R6 pass 1 accepts in permutation order while cell < target and family < cap; pass 2 fills any shortfall in
     permutation order ignoring cells (family cap still applies); every shortfall is logged with its reason.
  R7 if a quota is infeasible after pass 2, the bin is reported SHORT with the reason (no borrowing across bins).
  R8 later replacement (e.g. raw SOURCE_MISMATCH on the remote side) = first reserve of the same bin and cell,
     else first reserve of the same bin; replacement is logged, never decided by results.
  R9 licence is recorded, not used to exclude (raw data are never redistributed; only hashes/metrics are).
usage: python select_dataset50.py CATALOG_CSV SOURCES_GLOB AUDIT_CSV OUT_DIR
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict

import numpy as np

SELECTION_SEED = 20261203
FAMILY_CAP = 2
EXCLUDED = {"OML51:openml_1169", "OML51:openml_42732"}
BINS = (("B1_F2_6", 2, 6, 10), ("B2_F7_12", 7, 12, 10), ("B3_F13_24", 13, 24, 15), ("B4_F25P", 25, 10 ** 9, 15))
LICENCE_HINT = {
    "UCI20": "UCI ML Repository page licence (most CC BY 4.0) - verify per dataset",
    "COMMERCE2": "UCI ML Repository page licence (most CC BY 4.0) - verify per dataset",
    "PMLB": "PMLB aggregates third-party data; licence follows the original source - verify per dataset",
    "OML51": "OpenML dataset licence field (often Public/CC0/CC BY) - verify per dataset",
    "NEXT12": "original source licence - verify per dataset",
    "EXT7": "original source licence - verify per dataset",
    "O3": "original source licence - verify per dataset",
}


def family_key(r):
    if r["family"].strip():
        return r["family"].strip().lower()
    name = r["dataset"].split(":", 1)[1]
    if r["cohort"] == "OML51":
        return name
    return re.sub(r"[\d+]+$", "", name.split("_")[0].lower()) or name.lower()


def bin_of(nf):
    for b, lo, hi, _ in BINS:
        if lo <= nf <= hi:
            return b
    raise ValueError(f"feature count {nf} outside all bins")


def allocate(cells, quota, rng):
    total = sum(cells.values())
    exact = {c: quota * n / total for c, n in cells.items()}
    alloc = {c: int(np.floor(v)) for c, v in exact.items()}
    left = quota - sum(alloc.values())
    keys = sorted(cells)
    tieb = dict(zip(keys, rng.random(len(keys))))
    for c in sorted(keys, key=lambda c: (-(exact[c] - alloc[c]), tieb[c]))[:left]:
        alloc[c] += 1
    return alloc


def main(cat_csv, src_glob, audit_csv, out):
    cat = [r for r in csv.DictReader(open(cat_csv, encoding="utf-8-sig")) if r["dataset"] not in EXCLUDED]
    src = {}
    for f in glob.glob(src_glob):
        d = json.load(open(f))
        src[d["dataset"]] = d
    if len(cat) != 186 or set(src) != {r["dataset"] for r in cat}:
        raise SystemExit(f"eligible set mismatch: catalog {len(cat)} vs sources {len(src)}")
    for r in cat:
        r["nf"] = int(float(r["original_features"]))
        r["feature_bin"] = bin_of(r["nf"])
        r["family_key"] = family_key(r)
        r["cell"] = f'{r["size_group"]}|{r["class_group"]}'
    fam = Counter()
    selected, reserve, log, bin_rep = [], [], [], []
    for bi, (b, lo, hi, quota) in enumerate(BINS):
        rng = np.random.default_rng([SELECTION_SEED, bi])
        items = sorted((r for r in cat if r["feature_bin"] == b), key=lambda r: r["dataset"])
        order = [items[i] for i in rng.permutation(len(items))]
        targets = allocate(Counter(r["cell"] for r in items), quota, rng)
        got, cellc = [], Counter()
        for r in order:                                                          # pass 1
            if len(got) < quota and cellc[r["cell"]] < targets[r["cell"]] and fam[r["family_key"]] < FAMILY_CAP:
                got.append(r); cellc[r["cell"]] += 1; fam[r["family_key"]] += 1; r["pass"] = 1
            elif fam[r["family_key"]] >= FAMILY_CAP:
                log.append({"bin": b, "dataset": r["dataset"], "event": "SKIP_FAMILY_CAP", "detail": r["family_key"]})
        for c, t in targets.items():
            if cellc[c] < t:
                log.append({"bin": b, "dataset": "", "event": "CELL_SHORTFALL",
                            "detail": f"{c}: target {t}, got {cellc[c]} (family cap / cell size); filled in pass 2"})
        for r in order:                                                          # pass 2
            if len(got) >= quota:
                break
            if r not in got and fam[r["family_key"]] < FAMILY_CAP:
                got.append(r); cellc[r["cell"]] += 1; fam[r["family_key"]] += 1; r["pass"] = 2
        status = "OK" if len(got) == quota else "SHORT"
        bin_rep.append({"bin": b, "eligible": len(items), "quota": quota, "selected": len(got), "status": status,
                        "cell_targets": json.dumps(targets, ensure_ascii=False)})
        rank = 0
        for perm_pos, r in enumerate(order, 1):
            r["perm_pos"] = perm_pos
            if r in got:
                selected.append(r)
            else:
                rank += 1
                r["reserve_rank"] = rank
                reserve.append(r)

    def rec(r, extra):
        s = src[r["dataset"]]
        return {**extra, "dataset": r["dataset"], "cohort": r["cohort"], "family_key": r["family_key"],
                "feature_bin": r["feature_bin"], "original_features": r["nf"],
                "frozen_used_features": int(float(r["used_features"])), "original_rows": r["original_rows"],
                "used_rows_frozen": r["used_rows"], "n_classes": int(float(r["n_classes"])),
                "minority_share": r["minority_share"], "feature_type_group": r["feature_type_group"],
                "size_group": r["size_group"], "class_group": r["class_group"],
                "binary_imbalance_group": r["binary_imbalance_group"], "selection_cell": r["cell"],
                "bin_permutation_position": r["perm_pos"], "source_url": r["source_url"],
                "raw_sha256": s["raw_sha256"], "frozen_prepared_sha256": s["prepared_sha256"],
                "licence_hint": LICENCE_HINT.get(r["cohort"], "verify per dataset"),
                "licence_status": "TO_VERIFY_PER_DATASET",
                "execution_location": "REMOTE_ONLY_FORMAL" ,
                "selection_seed": SELECTION_SEED}

    sel_rows = [rec(r, {"selection_rank": i, "selection_pass": r["pass"]}) for i, r in enumerate(selected, 1)]
    res_rows = [rec(r, {"reserve_rank": r["reserve_rank"]}) for r in reserve]
    write(f"{out}/DATASET50_MANIFEST.csv", sel_rows)
    write(f"{out}/DATASET50_RESERVE.csv", res_rows)
    write(f"{out}/DATASET50_SELECTION_LOG.csv", log or [{"bin": "", "dataset": "", "event": "NONE", "detail": ""}])
    write(f"{out}/DATASET50_BIN_REPORT.csv", bin_rep)

    bal = []
    for var in ("cohort", "feature_type_group", "size_group", "class_group", "binary_imbalance_group"):
        pe, ps = Counter(r[var] for r in cat), Counter(r[var] for r in selected)
        for lvl in sorted(pe):
            bal.append({"variable": var, "level": lvl, "eligible_n": pe[lvl], "eligible_pct": 100 * pe[lvl] / len(cat),
                        "selected_n": ps[lvl], "selected_pct": 100 * ps[lvl] / len(selected)})
    for var in ("minority_share", "original_rows", "nf"):
        ev = [float(r[var]) for r in cat]
        sv = [float(r[var]) for r in selected]
        bal.append({"variable": var, "level": "median", "eligible_n": len(ev), "eligible_pct": float(np.median(ev)),
                    "selected_n": len(sv), "selected_pct": float(np.median(sv))})
    write(f"{out}/DATASET50_BALANCE_CHECK.csv", bal)

    # ---------------- diagnostic subset (SEPARATE; drawn from historical outcomes on purpose)
    au = [r for r in csv.DictReader(open(audit_csv)) if r["scope"] == "PROTOCOL_186" and
          r["protocol"] == "HOLDOUT_80_20" and r["rule_variant"] == "A_ALL_RULES" and r["policy"] == "STANDARD_VOTING"]
    au.sort(key=lambda r: float(r["gap_accuracy_central_minus_iid"]))
    in50 = {r["dataset"] for r in selected}
    diag = []
    for tag, rs in (("IID_ADVANTAGE_EXTREME", [r for r in au if r["accuracy_outcome_ci"] == "IID_SIG"][:5]),
                    ("CENTRAL_ADVANTAGE_EXTREME", [r for r in au[::-1] if r["accuracy_outcome_ci"] == "CENTRAL_SIG"][:5])):
        for i, r in enumerate(rs, 1):
            diag.append({"diagnostic_group": tag, "rank": i, "dataset": r["dataset"],
                         "original_features": r["original_features"], "used_rows": r["used_rows"],
                         "hist_gap_accuracy_pp": r["gap_accuracy_central_minus_iid"],
                         "hist_gap_ci95": f'[{float(r["gap_accuracy_ci95_lo"]):.2f}, {float(r["gap_accuracy_ci95_hi"]):.2f}]',
                         "hist_gap_coverage_pp": r["gap_coverage_central_minus_iid"],
                         "hist_gap_conflict_pp": r["gap_conflict_central_minus_iid"],
                         "also_in_dataset50": r["dataset"] in in50,
                         "selection_basis": "historical PROTOCOL_186 HOLDOUT_80_20 STV A_ALL_RULES, 42 seeds, CI-significant",
                         "analysis_rule": "DIAGNOSTIC ONLY - never pooled into DATASET50 statistics"})
    write(f"{out}/DIAGNOSTIC_EXTREME_SUBSET.csv", diag)
    print(json.dumps({"selected": len(sel_rows), "reserve": len(res_rows), "bins": bin_rep,
                      "family_cap_skips": sum(e["event"] == "SKIP_FAMILY_CAP" for e in log),
                      "diagnostic": len(diag), "diag_in_50": sum(d["also_in_dataset50"] for d in diag),
                      "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest()}, indent=1))


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(*sys.argv[1:5])
