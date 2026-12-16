import random

import numpy as np
import pandas as pd
import pytest

from phase3.v5_lem2 import choose_best_pair, induce_lem2, induce_lem2_on_reduct
from v4.lem2_bitset import choose_best_pair as reference_choose
from v4.lem2_bitset import induce_lem2 as reference
from v4.lem2_bitset import induce_lem2_on_reduct as reference_reduct
from v4.shadow import canonical


@pytest.mark.parametrize("seed", range(80))
def test_reused_partition_matches_v4_rules(seed):
    rng = random.Random(seed)
    n = rng.randrange(1, 65)
    frame = pd.DataFrame({f"x{i}": [rng.choice(["a", "b", "c", np.nan]) for _ in range(n)] for i in range(3)})
    frame["y"] = [rng.choice(["0", "1", "2"]) for _ in range(n)]
    if seed % 2:
        frame["x1"] = pd.Categorical(frame["x1"])
    frame.index = np.arange(n) + 101
    cols = ["x2", "x0", "x1"]
    try:
        wanted = canonical(reference(frame, cols, "y", source="test"))
    except Exception as exc:
        with pytest.raises(type(exc)):
            induce_lem2(frame, cols, "y", source="test")
    else:
        assert canonical(induce_lem2(frame, cols, "y", source="test")) == wanted


@pytest.mark.parametrize("decisions", [[], ["0", "0"], ["0", "1"]])
def test_empty_reduct(decisions):
    frame = pd.DataFrame({"y": decisions})
    assert canonical(induce_lem2_on_reduct(frame, [], "y")) == canonical(reference_reduct(frame, [], "y"))


@pytest.mark.parametrize("values", [["a", None, "a", "b"], ["a", np.nan, "b", np.nan],
                                    pd.Categorical(["a", None, "a", "b"])])
def test_missing_decision_matches_v4(values):
    frame = pd.DataFrame({"x": [0, 0, 1, 1], "y": values})
    try:
        wanted = canonical(reference(frame, ["x"], "y"))
    except Exception as exc:
        with pytest.raises(type(exc)):
            induce_lem2(frame, ["x"], "y")
    else:
        assert canonical(induce_lem2(frame, ["x"], "y")) == wanted


def test_single_pass_keeps_stable_ties_and_failure():
    class SameRepr:
        def __repr__(self):
            return "same"
    first, second = ("a", SameRepr()), ("a", SameRepr())
    blocks = {first: 0b11, second: 0b11}
    sizes = {pair: 2 for pair in blocks}
    assert choose_best_pair(blocks, sizes, 0b11, []) == reference_choose(blocks, sizes, 0b11, []) == first
    assert choose_best_pair(blocks, sizes, 0b11, [first]) == second
    with pytest.raises(RuntimeError, match="No candidate pair"):
        choose_best_pair(blocks, sizes, 0, [])
