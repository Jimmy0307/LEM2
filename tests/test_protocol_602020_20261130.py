import numpy as np
import pandas as pd
import pytest

from experiments.protocol_602020_20261130.model import assert_same_test_rows, split_60_20_20
from fedrs.experiment import nested_split


def frame(n=500, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"a": rng.integers(0, 4, n), "b": rng.normal(size=n),
                         "y": rng.choice(["p", "q", "r"], n, p=[.5, .3, .2])})


@pytest.mark.parametrize("seed", [1, 7, 42])
def test_proportions_disjoint_and_same_test_rows(seed):
    df = frame()
    train, val, test = split_60_20_20(df, "y", seed)
    n = len(df)
    assert abs(len(train) / n - .60) < .02 and abs(len(val) / n - .20) < .02 and abs(len(test) / n - .20) < .02
    _, _, ref = nested_split(df, "y", seed)
    assert sorted(ref["__row_id__"]) == sorted(test["__row_id__"])
    assert_same_test_rows(df, "y", seed, test)
    ids = [set(x["__row_id__"]) for x in (train, val, test)]
    assert not (ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2])
    assert len(ids[0] | ids[1] | ids[2]) == n


def test_stratified_inner_split():
    df = frame(2000)
    train, val, _ = split_60_20_20(df, "y", 3)
    for part in (train, val):
        share = part["y"].value_counts(normalize=True)
        assert abs(share["p"] - .5) < .04 and abs(share["r"] - .2) < .04


def test_pairing_guard_detects_different_test_rows():
    df = frame()
    _, _, test = split_60_20_20(df, "y", 5)
    with pytest.raises(AssertionError):
        assert_same_test_rows(df, "y", 6, test)
