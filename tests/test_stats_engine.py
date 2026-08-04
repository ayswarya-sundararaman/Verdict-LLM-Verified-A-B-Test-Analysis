import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src import stats_engine as se


def test_two_proportion_ztest_detects_clear_lift():
    result = se.two_proportion_ztest(
        control_conversions=400, control_n=5000,
        treatment_conversions=520, treatment_n=5000,
    )
    assert result.significant is True
    assert result.relative_lift_pct > 0
    assert result.p_value < 0.05


def test_two_proportion_ztest_no_effect_not_significant():
    result = se.two_proportion_ztest(
        control_conversions=400, control_n=5000,
        treatment_conversions=405, treatment_n=5000,
    )
    assert result.significant is False


def test_welch_ttest_matches_known_direction():
    control = [10.0] * 200
    treatment = [15.0] * 200
    result = se.welch_ttest(control, treatment)
    assert result.significant is True
    assert result.absolute_lift == 5.0


def test_sample_ratio_mismatch_flags_skewed_split():
    result = se.sample_ratio_mismatch(control_n=6000, treatment_n=4000)
    assert result["srm_detected"] is True


def test_sample_ratio_mismatch_passes_balanced_split():
    result = se.sample_ratio_mismatch(control_n=5010, treatment_n=4990)
    assert result["srm_detected"] is False


def test_minimum_detectable_effect_shrinks_with_more_data():
    small = se.minimum_detectable_effect(baseline_rate=0.08, n_per_group=1000)
    large = se.minimum_detectable_effect(baseline_rate=0.08, n_per_group=100_000)
    assert large["mde_relative_pct"] < small["mde_relative_pct"]


def test_cohort_breakdown_shape():
    import pandas as pd

    df = pd.DataFrame(
        {
            "group": ["control", "treatment"] * 4,
            "cohort_week": [1, 1, 2, 2, 3, 3, 4, 4],
            "converted": [0, 1, 0, 1, 1, 1, 0, 0],
        }
    )
    out = se.cohort_breakdown(df, "group", "cohort_week", "converted")
    assert len(out) == 4
    assert {"cohort", "relative_lift_pct"}.issubset(out[0].keys())
