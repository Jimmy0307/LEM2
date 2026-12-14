import pandas as pd

from phase3.v5_profile_lem2 import profile


def test_small_profile_keeps_rule_order_and_marks_missing_counters():
    frame = pd.DataFrame({"a": [0, 1, 0, 1], "b": [0, 0, 1, 1], "y": [0, 1, 0, 1]})
    result = profile(frame, ["a", "b"], "y")
    assert result["frozen_rule_sequence_equal"]
    assert result["rule_count"] == 2
    assert result["functions"]["choose_best_pair"][0]["calls"] > 0
    assert result["candidate_evaluations"] is None
