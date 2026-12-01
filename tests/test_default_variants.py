"""V1/V2 default-class variants: tie-break and label-type effects are tested separately."""
import pandas as pd
import pytest

from experiments.default_class_sensitivity_20261202.defaults import top_tie_size, v1, v2, v2a, v2b


def clients(*frames):
    return {f"c{i}": pd.DataFrame({"y": f}) for i, f in enumerate(frames)}


def test_no_tie_all_variants_agree():
    c = clients(["a", "a", "b"], ["a", "c"])
    assert v1(c, "y") == v2a(c, "y") == v2b(c, "y") == v2(c, "y") == "a"
    assert top_tie_size(c, "y") == 1


def test_v1_tie_depends_on_order_v2a_does_not():
    c1 = clients(["beta", "alpha"])
    c2 = clients(["alpha", "beta"])
    assert {v1(c1, "y"), v1(c2, "y")} == {"alpha", "beta"}        # legacy: order dependent
    assert v2a(c1, "y") == v2a(c2, "y") == "alpha"                 # deterministic
    assert top_tie_size(c1, "y") == 2


def test_client_order_dependence_v1():
    a = {"c0": pd.DataFrame({"y": ["x"]}), "c1": pd.DataFrame({"y": ["w"]})}
    b = {"c1": pd.DataFrame({"y": ["w"]}), "c0": pd.DataFrame({"y": ["x"]})}
    assert v1(a, "y") != v1(b, "y")
    assert v2a(a, "y") == v2a(b, "y") == "w"


def test_type_only_variant_changes_type_not_tie_rule():
    c = clients([2, 2, 10])
    assert v1(c, "y") == "2" and isinstance(v1(c, "y"), str)
    assert v2b(c, "y") == 2 and isinstance(v2b(c, "y"), int)
    tie = clients([10, 2])
    assert v2b(tie, "y") == 10                                     # legacy insertion order kept
    # V2 (272c94a) orders ties by (type name, repr): repr(10)='10' < repr(2)='2', i.e. lexicographic, NOT numeric.
    assert v2(tie, "y") == 10 and isinstance(v2(tie, "y"), int)
    assert v2a(tie, "y") == "10"                                   # same order on strings: '10' < '2'


def test_string_labels_make_type_variant_a_no_op():
    c = clients(["b", "a", "b"], ["a"])
    assert v2b(c, "y") == v1(c, "y") and v2(c, "y") == v2a(c, "y")


def test_empty_rejected():
    for f in (v2a, v2b, v2):
        with pytest.raises(ValueError):
            f({"c": pd.DataFrame({"y": []})}, "y")
