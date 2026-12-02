"""P0 regression test (2026-11-30): the #4 report must label 64/16/20 correctly and never as 60/20.

Run (WSL):  cd /tmp && /home/user/lem2_venv/bin/python -m pytest -q /mnt/d/Desk/LEM2_expanded_resume/tools/test_report_labels.py
"""
import itertools
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_data as rd  # noqa: E402


def synthetic_protocol_rows():
    rows = []
    for ds, seed, sc, var, pol in itertools.product(("d1", "d2"), (1, 2), rd.SCENARIOS, rd.VARIANTS, rd.POLICIES):
        base = rd.POLICIES.index(pol) + seed
        for proto, split in (("NESTED_64_16_20", "val"), ("NESTED_64_16_20", "test"), ("HOLDOUT_80_20", "test")):
            rows.append({"dataset": ds, "seed": seed, "scenario": sc, "rule_variant": var, "selection_policy": pol,
                         "protocol": proto, "split": split, "accuracy_pct": 50.0 + base + (split == "test"),
                         "balanced_accuracy_pct": 45.0 + base, "rule_count": 10 + (proto == "HOLDOUT_80_20")})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def section_text():
    prot = rd.protocol_tables(synthetic_protocol_rows())
    return "\n\n".join(rd.render_protocol_section(prot, 2))


def test_section7_uses_64_16_label(section_text):
    assert "80/20 vs 80(64/16)/20" in section_text
    assert "64% 訓練／16% 驗證／20% 測試" in section_text
    assert f"### 7.3 固定策略的平均測試準確率：{rd.LABEL_64}" in section_text
    assert f"### 7.3 固定策略的平均測試準確率：{rd.LABEL_80}" in section_text


def test_section7_never_mentions_60_20(section_text):
    for bad in ("80(60/20)/20", "60/20/20", "60% 訓練", "(60/20)"):
        assert bad not in section_text
    rd.assert_protocol_labels(section_text)          # gate passes on the real renderer output


@pytest.mark.parametrize("bad", ["## 7. #4 協定比較：80/20 vs 80(60/20)/20", "- 60/20/20 結果", "用 60% 訓練"])
def test_gate_blocks_mislabelled_text(bad):
    with pytest.raises(rd.ProtocolLabelError):
        rd.assert_protocol_labels("ok\n" + bad + "\n")


def test_old_mislabel_would_have_been_blocked():
    before = Path(__file__).resolve().parents[1] / "research_closure_20261130" / "p0" / "report_data.before.py"
    if not before.exists():
        pytest.skip("pre-change snapshot not present")
    assert "80(60/20)/20" in before.read_text(encoding="utf-8")   # the defect this test pins


def test_label_constants():
    assert rd.LABEL_64.startswith("80(64/16)/20") and "60" not in rd.LABEL_64
    assert rd.LABEL_80.startswith("80/20")
