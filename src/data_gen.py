"""
data_gen.py
Generates a synthetic product A/B test dataset: a control and treatment
group with a binary conversion event, a continuous revenue metric, and a
signup cohort/date so cohort-level (retention-style) cuts are possible.

This stands in for a real experiment export (e.g. from an internal
experimentation platform or a warehouse table). Swap load_experiment_csv()
in for real data without touching anything downstream.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_ab_test_data(
    n_control: int = 5000,
    n_treatment: int = 5000,
    control_conversion_rate: float = 0.084,
    treatment_lift: float = 0.12,
    revenue_mean: float = 42.0,
    revenue_std: float = 18.0,
    revenue_lift: float = 0.05,
    n_cohorts: int = 4,
    srm_bias: float = 0.0,
    seed: int = 7,
) -> pd.DataFrame:
    """
    Build a synthetic experiment dataset.

    revenue_lift / treatment_lift are RELATIVE lifts applied to the
    treatment group so the ground-truth effect is known.

    srm_bias: set > 0 to intentionally under-allocate the treatment group
    and simulate a Sample Ratio Mismatch (a common, easy-to-miss data
    quality bug in real A/B tests) so the guardrail/SRM check has
    something to catch.
    """
    rng = np.random.default_rng(seed)

    if srm_bias:
        n_treatment = int(n_treatment * (1 - srm_bias))

    treatment_conversion_rate = control_conversion_rate * (1 + treatment_lift)
    treatment_revenue_mean = revenue_mean * (1 + revenue_lift)

    rows = []
    for group, n, conv_rate, rev_mean in [
        ("control", n_control, control_conversion_rate, revenue_mean),
        ("treatment", n_treatment, treatment_conversion_rate, treatment_revenue_mean),
    ]:
        converted = rng.binomial(1, conv_rate, size=n)
        # revenue only realized for converters, with noise; non-converters = 0
        revenue = np.where(
            converted == 1,
            rng.normal(rev_mean, revenue_std, size=n).clip(min=0),
            0.0,
        )
        cohort = rng.integers(1, n_cohorts + 1, size=n)
        signup_day = rng.integers(0, 28, size=n)

        rows.append(
            pd.DataFrame(
                {
                    "user_id": [f"{group[:1]}_{i}" for i in range(n)],
                    "group": group,
                    "converted": converted,
                    "revenue": revenue,
                    "cohort_week": cohort,
                    "signup_day": signup_day,
                }
            )
        )

    df = pd.concat(rows, ignore_index=True)
    return df.sample(frac=1.0, random_state=seed).reset_index(drop=True)


def load_experiment_csv(path: str) -> pd.DataFrame:
    """
    Load a real experiment export. Expected columns:
    user_id, group ("control"/"treatment"), converted (0/1), revenue (float),
    cohort_week (int, optional), signup_day (int, optional)
    """
    df = pd.read_csv(path)
    required = {"user_id", "group", "converted", "revenue"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    return df


if __name__ == "__main__":
    df = generate_ab_test_data()
    out = "sample_output/synthetic_experiment.csv"
    df.to_csv(out, index=False)
    print(f"Wrote {len(df)} rows to {out}")
    print(df.groupby("group")[["converted", "revenue"]].mean())
