import pandas as pd
import pytest
import sys
import types

# The imported historical pipeline only calls resource at execution time;
# these scope tests do not call it. Unix/Spark uses the real module.
if sys.platform == "win32":
    sys.modules.setdefault("resource", types.ModuleType("resource"))

from fedrs import discretize as dz
from phase3 import config as C
from phase3.controls import Layout, raw_clients_for
from phase3.v5_scopes import prepare_control


@pytest.fixture
def layout():
    frame = pd.DataFrame({"x": [1., 2., 3., 4., 5., 6.], "z": ["a", "b", "a", "b", "a", "b"],
                          "y": ["0", "1", "0", "1", "0", "1"], "__row_id__": range(6)})
    return Layout("80_20", frame, frame.iloc[:0], frame.iloc[:0],
                  {"Client_1": frame.iloc[[0, 3]], "Client_2": frame.iloc[[1, 4]],
                   "Client_3": frame.iloc[[2, 5]]}, "fixture", {})


@pytest.mark.parametrize("control", ["C1", "F1", "F2", "F3", "F4", "C1G", "F2G"])
def test_scopes_match_direct_frozen_control_discretization(layout, control):
    cond, cut, prepared = prepare_control(layout, ["x", "z"], ["x"], ["z"], "y", control)
    raw = raw_clients_for(layout, C.CONTROLS[control]["system"])
    expected_cut = dz.fit_method(C.DISCRETIZER, raw, ["x"], "y", ["z"])
    expected = {k: dz.apply_cuts(v, expected_cut, "y", ["z"]) for k, v in raw.items()}
    if control == "F1":
        expected = {"GLOBAL": pd.concat(list(expected.values()), ignore_index=True)}
    assert cond == ["x_bin", "z"]
    assert cut.cuts == expected_cut.cuts
    assert set(prepared) == set(expected)
    for key in expected:
        pd.testing.assert_frame_equal(prepared[key], expected[key])


@pytest.mark.parametrize("control", ["C0", "F0"])
def test_no_reduct_controls_do_not_prepare_search(layout, control):
    assert prepare_control(layout, ["x"], ["x"], [], "y", control)[2] == {}
