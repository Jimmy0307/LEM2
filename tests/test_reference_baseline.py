"""Phase 1 CPU reference baseline tests (2026-12-02): DRSA/DOMLEM correctness against an independent oracle and the
paper example, refusal paths, resource gate, and golden-fixture reproduction for every lane importable here."""
from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from reference_baseline import golden
from reference_baseline.drsa import adapter as A
from reference_baseline.drsa import oracle as O

ROOT = Path(__file__).resolve().parents[1] / "reference_baseline"


# ------------------------------------------------------------------------------------------- provenance
def _definition_sha256(text):
    import ast
    out = {}
    for i, node in enumerate(ast.parse(text).body):
        seg = ast.get_source_segment(text, node)
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            key = node.name
        elif isinstance(node, ast.If) and "__name__" in seg.split("\n")[0]:
            key = "__main_guard__"
        else:
            key = f"{type(node).__name__}@{i}:" + seg.split("\n")[0][:60]
        out[key] = hashlib.sha256(seg.encode("utf-8")).hexdigest()
    return out


def test_vendored_paper_baseline_matches_provenance():
    prov = json.loads((ROOT / "drsa" / "PROVENANCE.json").read_text(encoding="utf-8"))
    data = (ROOT / "drsa" / prov["file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == prov["sha256"] and len(data) == prov["size_bytes"]
    # public release: only run_housing_demo (never called) differs from the original; all algorithm code identical
    got = _definition_sha256(data.decode("utf-8"))
    assert prov["changed_definitions"] == ["run_housing_demo"]
    assert set(got) == set(prov["original_definition_sha256"]) | {"run_housing_demo"}
    for name, sha in prov["original_definition_sha256"].items():
        assert got[name] == sha, f"{name} differs from the original paper baseline"


def test_reference_package_has_no_machine_specific_windows_paths():
    import re
    pat = re.compile(r"[A-Za-z]:[\\/](Users|Documents and Settings)[\\/]|Desktop[\\/]")
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".json", ".md", ".csv"}:
            assert not pat.search(p.read_text(encoding="utf-8", errors="replace")), p


# ------------------------------------------------------------------------------------------- paper example
def test_greco_table1_approximations_match_paper_example():
    frame, spec = A.greco_table_1_spec()
    ap = A.approximations(frame, spec)
    assert set(ap["upward>=2"]["lower"]) == {1, 2, 5, 8, 10, 11, 12, 13, 15, 16, 17}
    assert set(ap["upward>=2"]["upper"]) == {1, 2, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17}
    assert set(ap["upward>=3"]["lower"]) == {5, 16, 17}
    assert set(ap["upward>=3"]["upper"]) == {5, 8, 11, 16, 17}
    assert set(ap["downward<=1"]["lower"]) == {3, 4, 7}
    assert set(ap["downward<=1"]["upper"]) == {3, 4, 6, 7, 9, 14}
    assert set(ap["downward<=2"]["lower"]) == {1, 2, 3, 4, 6, 7, 9, 10, 12, 13, 14, 15}
    assert set(ap["downward<=2"]["upper"]) == {1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15}
    assert A.dominance_inconsistent(frame, spec) == [6, 8, 9, 11, 14]


def test_greco_table1_certain_rules():
    frame, spec = A.greco_table_1_spec()
    got = {(r["sense"], r["class_threshold"], tuple(sorted(f"{c} {o} {t:g}" for c, o, t in r["conditions"])))
           for r in A.canonical_rules(A.induce(frame, spec))}
    assert got == {("upward", 3, ("q1 >= 2.7",)), ("upward", 3, ("q1 >= 2.3", "q3 >= 13")),
                   ("upward", 2, ("q1 >= 1.2", "q2 >= 2.8")), ("upward", 2, ("q2 >= 2.8", "q3 >= 6")),
                   ("upward", 2, ("q1 >= 1.2", "q3 >= 7")), ("downward", 1, ("q3 <= 2.5",)),
                   ("downward", 1, ("q1 <= 1", "q2 <= 1.2")), ("downward", 2, ("q1 <= 2",))}


# ------------------------------------------------------------------------------------------- oracle equivalence
def _random_table(seed, n=24):
    rng = np.random.default_rng(seed)
    X = np.round(rng.uniform(0, 3, size=(n, 3)), 0)            # coarse grid -> ties and inconsistencies
    gain = rng.random(3) < 0.6
    latent = (X * np.where(gain, 1, -1)).sum(1) + rng.normal(0, 1.0, n)
    rank = np.digitize(latent, np.quantile(latent, [1 / 3, 2 / 3])) + 1
    frame = pd.DataFrame(X, columns=["a", "b", "c"])
    frame["d"] = np.array(["L", "M", "H"])[rank - 1]
    spec = A.DrsaSpec(tuple(zip(("a", "b", "c"), np.where(gain, "gain", "cost"))), "d", ("L", "M", "H"), f"test seed {seed}")
    return frame, spec, X, gain, rank


@pytest.mark.parametrize("seed", range(25))
def test_approximations_equal_independent_oracle(seed):
    frame, spec, X, gain, rank = _random_table(seed)
    got = A.approximations(frame, spec)
    ref = O.approximations(X, gain, rank, 3)
    for key, (u, lower, upper) in ref.items():
        assert set(got[key]["union"]) == set(np.flatnonzero(u))
        assert set(got[key]["lower"]) == set(np.flatnonzero(lower)), key
        assert set(got[key]["upper"]) == set(np.flatnonzero(upper)), key
        assert set(got[key]["boundary"]) == set(np.flatnonzero(upper & ~lower))


@pytest.mark.parametrize("seed", range(25))
def test_domlem_rules_are_certain_complete_minimal_nonredundant(seed):
    frame, spec, X, gain, rank = _random_table(seed)
    ref = O.approximations(X, gain, rank, 3)
    rules = A.canonical_rules(A.induce(frame, spec))
    cols = ["a", "b", "c"]
    groups = {}
    for r in rules:
        key = f"upward>={r['class_threshold']}" if r["sense"] == "upward" else f"downward<={r['class_threshold']}"
        _, lower, _ = ref[key]
        cov = O.cover(X, cols, r["conditions"])
        assert set(np.flatnonzero(cov)) == set(r["train_cover"])
        assert not (cov & ~lower).any(), "certain rule covers an object outside the lower approximation"
        for i in range(len(r["conditions"])) if len(r["conditions"]) > 1 else ():
            weaker = r["conditions"][:i] + r["conditions"][i + 1:]
            assert (O.cover(X, cols, weaker) & ~lower).any(), "a condition is redundant"
        for name, op, _ in r["conditions"]:
            g = bool(gain[cols.index(name)])
            up = r["sense"] == "upward"
            assert op == (">=" if g == up else "<="), "operator inconsistent with gain/cost and rule sense"
        groups.setdefault(key, []).append(cov)
    for key, (_, lower, _) in ref.items():
        covs = groups.get(key, [])
        union = np.any(covs, axis=0) if covs else np.zeros(len(X), dtype=bool)
        assert (union == lower).all(), f"{key}: rules must cover exactly the lower approximation"
        for i in range(len(covs)):
            others = [c for j, c in enumerate(covs) if j != i]
            rest = np.any(others, axis=0) if others else np.zeros(len(X), dtype=bool)
            assert not np.all(~lower | rest), f"{key}: rule {i} is redundant (others already cover the lower approx.)"


# ------------------------------------------------------------------------------------------- prediction semantics
def test_interval_prediction_statuses():
    frame, spec = A.greco_table_1_spec()
    rules = A.induce(frame, spec)
    probe = pd.DataFrame({"q1": [3.0, 0.1, 1.5, 2.9], "q2": [6.0, 0.1, 2.0, 0.1], "q3": [16.0, 1.0, 5.0, 1.0]})
    pred = A.predict_interval(probe, rules, spec)
    assert pred.loc[0, ["lower", "upper", "status"]].tolist() == [3, 3, "EXACT"]      # q1 >= 2.7 only
    assert pred.loc[1, ["lower", "upper", "status"]].tolist() == [1, 1, "EXACT"]      # q3 <= 2.5
    assert pred.loc[2, ["lower", "upper", "status"]].tolist() == [1, 2, "INTERVAL"]   # q1 <= 2 only
    assert pred.loc[3, ["lower", "upper", "status"]].tolist() == [3, 1, "CONFLICT"]   # q1 >= 2.7 and q3 <= 2.5
    m = A.interval_metrics(pred, pd.Series([3, 1, 2, 2]))
    assert m["point_accuracy_policy"].startswith("NOT_APPLIED")


# ------------------------------------------------------------------------------------------- refusals
@pytest.mark.parametrize("mutate,msg", [
    (lambda s: A.DrsaSpec((("q1", "up"),), s.decision, s.class_order, s.source), "direction"),
    (lambda s: A.DrsaSpec(s.criteria, s.decision, ("Cl1", "Cl2"), s.source), "without a declared rank"),
    (lambda s: A.DrsaSpec(s.criteria, s.decision, s.class_order, ""), "source"),
    (lambda s: A.DrsaSpec((), s.decision, s.class_order, s.source), "no criteria")])
def test_drsa_refuses_undefined_semantics(mutate, msg):
    frame, spec = A.greco_table_1_spec()
    with pytest.raises(A.DefinitionRequired, match=msg):
        A.induce(frame, mutate(spec))


def test_drsa_refuses_nominal_criterion():
    frame, spec = A.greco_table_1_spec()
    frame = frame.assign(q1=frame.q1.astype(str))
    with pytest.raises(A.DefinitionRequired, match="not numeric"):
        A.induce(frame, spec)


def test_equality_pipeline_still_refuses_dominance_rules():
    from harness.components import ADAPTERS
    assert ADAPTERS["drsa"].representation == "DOMINANCE_RULES"
    with pytest.raises(NotImplementedError):
        ADAPTERS["drsa"]().induce({}, (), "y", 1)


def test_resource_gate_refuses_large_tables():
    with pytest.raises(SystemExit, match="RESOURCE_GATE"):
        golden.resource_gate(pd.DataFrame({"x": range(golden.MAX_ROWS + 1)}), "big")


def test_excluded_datasets_cannot_be_loaded():
    from harness.components import DatasetExcluded, DatasetRegistry
    reg = DatasetRegistry(csv_cache=ROOT / "fixture_data")
    for ds in ("OML51:openml_1169", "OML51:openml_42732"):
        with pytest.raises(DatasetExcluded):
            reg.load(ds)


def test_golden_files_are_never_overwritten(tmp_path):
    p = tmp_path / "drsa_domlem" / "GRECO2001_TABLE1.json"
    p.parent.mkdir(parents=True)
    p.write_text("{}")
    with pytest.raises(SystemExit, match="never overwritten"):
        golden.main(["--algorithm", "drsa_domlem", "--out", str(tmp_path)])


# ------------------------------------------------------------------------------------------- golden reproduction
LANE_REQUIRES = {"lem2": ("fedrs",), "drsa_domlem": ("pandas",), "prism": ("federated_prism",),
                 "ripper_style": ("federated_decision_making",), "ripperk_wittgenstein": ("wittgenstein",)}


@pytest.mark.parametrize("lane", golden.ALGORITHMS)
def test_golden_fixtures_reproduce(lane):
    for mod in LANE_REQUIRES[lane]:
        try:
            importlib.import_module(mod)
        except ImportError:
            pytest.skip(f"{lane}: {mod} not importable in this environment (verified in its own venv)")
    stored = {p.relative_to(ROOT / "golden").as_posix(): json.loads(p.read_text(encoding="utf-8"))["payload_sha256"]
              for p in (ROOT / "golden" / lane).glob("*.json")}
    assert stored, f"no golden fixtures for {lane}"
    fresh = {rel: golden.seal(payload)["payload_sha256"]
             for rel, payload in golden.fixtures(lane, str(ROOT / "fixture_data"))}
    assert fresh == stored
