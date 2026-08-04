"""
stats_engine.py
Ground-truth statistical computations for the experiment. Every number the
LLM is allowed to cite in its summary must trace back to a function here —
that traceability is what guardrails.py checks later.

No LLM calls in this module. Pure stats, fully unit-testable.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional

import numpy as np
from scipy import stats as sps


@dataclass
class TestResult:
    metric: str
    control_n: int
    treatment_n: int
    control_value: float
    treatment_value: float
    absolute_lift: float
    relative_lift_pct: float
    p_value: float
    ci_95_low: float
    ci_95_high: float
    significant: bool
    test_used: str

    def to_dict(self) -> dict:
        return asdict(self)


def two_proportion_ztest(
    control_conversions: int,
    control_n: int,
    treatment_conversions: int,
    treatment_n: int,
    alpha: float = 0.05,
) -> TestResult:
    """Two-proportion z-test for a binary conversion metric."""
    p1 = control_conversions / control_n
    p2 = treatment_conversions / treatment_n
    p_pool = (control_conversions + treatment_conversions) / (control_n + treatment_n)

    se_pool = np.sqrt(p_pool * (1 - p_pool) * (1 / control_n + 1 / treatment_n))
    z = (p2 - p1) / se_pool if se_pool > 0 else 0.0
    p_value = 2 * (1 - sps.norm.cdf(abs(z)))

    se_diff = np.sqrt(p1 * (1 - p1) / control_n + p2 * (1 - p2) / treatment_n)
    z_crit = sps.norm.ppf(1 - alpha / 2)
    diff = p2 - p1
    ci_low, ci_high = diff - z_crit * se_diff, diff + z_crit * se_diff

    return TestResult(
        metric="conversion_rate",
        control_n=control_n,
        treatment_n=treatment_n,
        control_value=round(p1, 5),
        treatment_value=round(p2, 5),
        absolute_lift=round(diff, 5),
        relative_lift_pct=round((diff / p1) * 100, 2) if p1 > 0 else 0.0,
        p_value=round(float(p_value), 5),
        ci_95_low=round(float(ci_low), 5),
        ci_95_high=round(float(ci_high), 5),
        significant=bool(p_value < alpha),
        test_used="two_proportion_z_test",
    )


def welch_ttest(
    control_values: list[float],
    treatment_values: list[float],
    metric_name: str = "revenue_per_user",
    alpha: float = 0.05,
) -> TestResult:
    """Welch's t-test (unequal variance) for a continuous metric like revenue/user."""
    c = np.asarray(control_values, dtype=float)
    t = np.asarray(treatment_values, dtype=float)

    t_stat, p_value = sps.ttest_ind(t, c, equal_var=False)

    mean_c, mean_t = c.mean(), t.mean()
    diff = mean_t - mean_c
    se_diff = np.sqrt(c.var(ddof=1) / len(c) + t.var(ddof=1) / len(t))
    df = (
        (c.var(ddof=1) / len(c) + t.var(ddof=1) / len(t)) ** 2
    ) / (
        (c.var(ddof=1) / len(c)) ** 2 / (len(c) - 1)
        + (t.var(ddof=1) / len(t)) ** 2 / (len(t) - 1)
    )
    t_crit = sps.t.ppf(1 - alpha / 2, df)
    ci_low, ci_high = diff - t_crit * se_diff, diff + t_crit * se_diff

    return TestResult(
        metric=metric_name,
        control_n=len(c),
        treatment_n=len(t),
        control_value=round(float(mean_c), 4),
        treatment_value=round(float(mean_t), 4),
        absolute_lift=round(float(diff), 4),
        relative_lift_pct=round(float((diff / mean_c) * 100), 2) if mean_c else 0.0,
        p_value=round(float(p_value), 5),
        ci_95_low=round(float(ci_low), 4),
        ci_95_high=round(float(ci_high), 4),
        significant=bool(p_value < alpha),
        test_used="welch_t_test",
    )


def sample_ratio_mismatch(
    control_n: int, treatment_n: int, expected_ratio: float = 0.5, alpha: float = 0.01
) -> dict:
    """
    Chi-square goodness-of-fit check for Sample Ratio Mismatch (SRM).
    SRM is one of the most common silent-killer bugs in real experiments —
    if the observed split deviates significantly from the intended split,
    every downstream result is suspect regardless of p-values.
    """
    total = control_n + treatment_n
    expected_control = total * expected_ratio
    expected_treatment = total * (1 - expected_ratio)

    chi2, p_value = sps.chisquare(
        f_obs=[control_n, treatment_n],
        f_exp=[expected_control, expected_treatment],
    )
    return {
        "control_n": control_n,
        "treatment_n": treatment_n,
        "observed_ratio": round(control_n / total, 4),
        "expected_ratio": expected_ratio,
        "chi2": round(float(chi2), 4),
        "p_value": round(float(p_value), 5),
        "srm_detected": bool(p_value < alpha),
        "note": (
            "SRM detected — investigate assignment/logging before trusting any "
            "other metric in this experiment."
            if p_value < alpha
            else "No SRM detected at alpha=0.01."
        ),
    }


def minimum_detectable_effect(
    baseline_rate: float,
    n_per_group: int,
    alpha: float = 0.05,
    power: float = 0.8,
) -> dict:
    """
    Minimum detectable relative lift for a proportion metric given current
    sample size — useful for telling a PM "we don't have enough power to
    see an effect this small" before they ship on a null result.
    """
    z_alpha = sps.norm.ppf(1 - alpha / 2)
    z_power = sps.norm.ppf(power)
    p = baseline_rate

    se = np.sqrt(2 * p * (1 - p) / n_per_group)
    mde_abs = (z_alpha + z_power) * se
    mde_rel_pct = (mde_abs / p) * 100 if p > 0 else 0.0

    return {
        "baseline_rate": baseline_rate,
        "n_per_group": n_per_group,
        "alpha": alpha,
        "power": power,
        "mde_absolute": round(float(mde_abs), 5),
        "mde_relative_pct": round(float(mde_rel_pct), 2),
    }


def cohort_breakdown(df, group_col: str, cohort_col: str, metric_col: str) -> list[dict]:
    """
    Per-cohort lift table (e.g. signup-week cohorts) — flags novelty effects
    or segments where the treatment behaves differently than in aggregate.
    """
    out = []
    for cohort_val, sub in df.groupby(cohort_col):
        c = sub[sub[group_col] == "control"][metric_col]
        t = sub[sub[group_col] == "treatment"][metric_col]
        if len(c) == 0 or len(t) == 0:
            continue
        c_mean, t_mean = c.mean(), t.mean()
        lift_pct = ((t_mean - c_mean) / c_mean * 100) if c_mean else 0.0
        out.append(
            {
                "cohort": str(cohort_val),
                "control_n": int(len(c)),
                "treatment_n": int(len(t)),
                "control_mean": round(float(c_mean), 4),
                "treatment_mean": round(float(t_mean), 4),
                "relative_lift_pct": round(float(lift_pct), 2),
            }
        )
    return out
