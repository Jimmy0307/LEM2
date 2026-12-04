"""Row-level paired evidence: transitions, exact accuracy-gap decomposition, candidate recall, rule precision.

Gap convention: A minus B (A = centralized-side arm, B = federated-side arm), in percentage points of test rows.
Decomposition (exact, additive):  acc_A - acc_B = sum_s [ #(A correct & A state s) - #(B correct & B state s) ] / n
for s in {SINGLE, CONFLICT, NO_RULE}; NO_RULE rows are predicted by the default class (frozen semantics).
The joint 3x3 table (A state x B state) of per-row (correct_A - correct_B) is also returned; it sums to the gap.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

STATES = ("SINGLE", "CONFLICT", "NO_RULE")


def state_counts(state, hit, covered_mask=None) -> dict:
    """Per-variant counts stored in every aggregate row (Amendment A4)."""
    st = np.asarray(state)
    hit = np.asarray(hit, dtype=bool)
    return {"n_single": int((st == "SINGLE").sum()), "n_conflict": int((st == "CONFLICT").sum()),
            "n_no_rule": int((st == "NO_RULE").sum()),
            "cand_hit_covered": int(hit[st != "NO_RULE"].sum()), "cand_hit_conflict": int(hit[st == "CONFLICT"].sum())}


def correct_by_state(state, correct) -> dict:
    st, c = np.asarray(state), np.asarray(correct, dtype=bool)
    return {f"correct_{s.lower()}": int(c[st == s].sum()) for s in STATES}


def aggregate_decomposition(ra: dict, rb: dict) -> dict:
    """Exact gap decomposition from two aggregate rows scored on the same test rows (same n).
    Identical to decomposition() on per-row evidence except that the joint 3x3 table needs row pairing."""
    n = int(ra["eval_rows"])
    if int(rb["eval_rows"]) != n:
        raise AssertionError("paired models were scored on different row counts")
    ca = sum(int(ra[f"correct_{s.lower()}"]) for s in STATES)
    cb = sum(int(rb[f"correct_{s.lower()}"]) for s in STATES)
    out = {"n": n, "gap_pp": 100.0 * (ca - cb) / n}
    for s in STATES:
        k = s.lower()
        na, nb = int(ra[f"n_{k}"]), int(rb[f"n_{k}"])
        out[f"contrib_{k}_pp"] = 100.0 * (int(ra[f"correct_{k}"]) - int(rb[f"correct_{k}"])) / n
        out[f"share_a_{k}_pct"] = 100.0 * na / n
        out[f"share_b_{k}_pct"] = 100.0 * nb / n
        out[f"acc_a_given_{k}_pct"] = 100.0 * int(ra[f"correct_{k}"]) / na if na else float("nan")
        out[f"acc_b_given_{k}_pct"] = 100.0 * int(rb[f"correct_{k}"]) / nb if nb else float("nan")
    if abs(sum(out[f"contrib_{s.lower()}_pp"] for s in STATES) - out["gap_pp"]) > 1e-9:
        raise AssertionError("aggregate decomposition does not sum to the gap")
    return out


def aggregate_candidate_recall(row: dict) -> dict:
    n, cov, conf = int(row["eval_rows"]), int(row["eval_rows"]) - int(row["n_no_rule"]), int(row["n_conflict"])
    return {"overall_candidate_recall_pct": float(row["candidate_coverage_pct"]),
            "covered_candidate_recall_pct": 100.0 * int(row["cand_hit_covered"]) / cov if cov else float("nan"),
            "conflict_candidate_recall_pct": 100.0 * int(row["cand_hit_conflict"]) / conf if conf else float("nan"),
            "covered_rows": cov, "conflict_rows": conf}


def align(ev_a: dict, ev_b: dict):
    if not np.array_equal(ev_a["row_id"], ev_b["row_id"]):
        raise AssertionError("paired models were scored on different rows")
    return ev_a, ev_b


def transitions(ev_a, ev_b, variant, policy) -> dict:
    align(ev_a, ev_b)
    t = ev_a["truth"]
    ca = ev_a[f"{variant}__{policy}"] == t
    cb = ev_b[f"{variant}__{policy}"] == t
    return {"n": len(t), "a_only_correct": int((ca & ~cb).sum()), "b_only_correct": int((~ca & cb).sum()),
            "both_correct": int((ca & cb).sum()), "both_incorrect": int((~ca & ~cb).sum())}


def decomposition(ev_a, ev_b, variant, policy) -> dict:
    align(ev_a, ev_b)
    t, n = ev_a["truth"], len(ev_a["truth"])
    ca = (ev_a[f"{variant}__{policy}"] == t).astype(int)
    cb = (ev_b[f"{variant}__{policy}"] == t).astype(int)
    sa, sb = ev_a[f"{variant}__state"], ev_b[f"{variant}__state"]
    out = {"n": n, "gap_pp": 100.0 * (ca.sum() - cb.sum()) / n}
    for s in STATES:
        out[f"contrib_{s.lower()}_pp"] = 100.0 * (ca[sa == s].sum() - cb[sb == s].sum()) / n
        out[f"share_a_{s.lower()}_pct"] = 100.0 * float((sa == s).mean())
        out[f"share_b_{s.lower()}_pct"] = 100.0 * float((sb == s).mean())
        out[f"acc_a_given_{s.lower()}_pct"] = 100.0 * float(ca[sa == s].mean()) if (sa == s).any() else float("nan")
        out[f"acc_b_given_{s.lower()}_pct"] = 100.0 * float(cb[sb == s].mean()) if (sb == s).any() else float("nan")
        for s2 in STATES:
            m = (sa == s) & (sb == s2)
            out[f"joint_{s.lower()}__{s2.lower()}_pp"] = 100.0 * float((ca[m] - cb[m]).sum()) / n
    total = sum(out[f"contrib_{s.lower()}_pp"] for s in STATES)
    if abs(total - out["gap_pp"]) > 1e-9:
        raise AssertionError("decomposition does not sum to the gap")
    return out


def candidate_recall(ev, variant) -> dict:
    st, hit = ev[f"{variant}__state"], ev[f"{variant}__truth_in_candidates"].astype(bool)
    cov, conf = st != "NO_RULE", st == "CONFLICT"
    return {"overall_candidate_recall_pct": 100.0 * float(hit.mean()),
            "covered_candidate_recall_pct": 100.0 * float(hit[cov].mean()) if cov.any() else float("nan"),
            "conflict_candidate_recall_pct": 100.0 * float(hit[conf].mean()) if conf.any() else float("nan"),
            "covered_rows": int(cov.sum()), "conflict_rows": int(conf.sum())}


def rule_quality(rules: list) -> dict:
    """Global (pooled-train) vs local (producer) precision of the merged rule set."""
    g = np.asarray([r["global_precision"] for r in rules if not r["is_empty"]], dtype=float)
    loc = np.asarray([v["precision"] for r in rules if not r["is_empty"] for v in r["local"].values()], dtype=float)
    multi = sum(len(r["provenance"]) > 1 for r in rules)
    return {"rules": len(rules), "empty_rules": sum(r["is_empty"] for r in rules),
            "rules_multi_producer": multi,
            "global_precision_mean": float(np.nanmean(g)) if len(g) else float("nan"),
            "global_precision_lt1_share": float(np.mean(g < 1 - 1e-12)) if len(g) else float("nan"),
            "local_precision_mean": float(np.nanmean(loc)) if len(loc) else float("nan"),
            "mean_rule_length": float(np.mean([len(r["conditions"]) for r in rules])) if rules else float("nan"),
            "global_support_mean": float(np.mean([r["global_support"] for r in rules])) if rules else float("nan")}


def evidence_frame(ev: dict) -> pd.DataFrame:
    return pd.DataFrame({k: (v.astype(str) if v.dtype == object else v) for k, v in ev.items()})
