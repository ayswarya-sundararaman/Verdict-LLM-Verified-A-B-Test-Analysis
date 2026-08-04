# A/B Test Executive Summary
_Generated 2026-08-04 17:26 UTC · mode: demo (scripted, no API)_

## LLM Summary
WARNING: Sample ratio mismatch detected (p=0.0). Treat all results below as provisional until assignment is fixed.
Conversion rate moved from 8.14% to 9.13% (+12.15% relative), a non-significant change (p=0.09066).
At current sample size the test can only reliably detect a 18.8% relative lift or larger — this result may simply be underpowered rather than a true null.
Revenue per user moved from $3.37 to $4.01 (+19.03% relative), a statistically significant change (p=0.01907).
Cohort breakdown shows relative lift ranging from -2.6% to +20.9% across 4 signup cohorts.

Recommendation: Do not ship — fix the sample ratio mismatch and rerun.

## Guardrail Check
PASSED — all 13 numeric claims in the summary trace back to a tool result.

## Raw Tool Results (ground truth)

### `check_sample_ratio_mismatch`
- result: `{'control_n': 5000, 'treatment_n': 4250, 'observed_ratio': 0.5405, 'expected_ratio': 0.5, 'chi2': 60.8108, 'p_value': 0.0, 'srm_detected': True, 'note': 'SRM detected — investigate assignment/logging before trusting any other metric in this experiment.'}`

### `run_conversion_test`
- result: `{'metric': 'conversion_rate', 'control_n': 5000, 'treatment_n': 4250, 'control_value': 0.0814, 'treatment_value': 0.09129, 'absolute_lift': 0.00989, 'relative_lift_pct': 12.15, 'p_value': 0.09066, 'ci_95_low': -0.00161, 'ci_95_high': 0.0214, 'significant': False, 'test_used': 'two_proportion_z_test'}`

### `run_revenue_test`
- result: `{'metric': 'revenue_per_user', 'control_n': 5000, 'treatment_n': 4250, 'control_value': 3.3696, 'treatment_value': 4.0108, 'absolute_lift': 0.6413, 'relative_lift_pct': 19.03, 'p_value': 0.01907, 'ci_95_low': 0.1051, 'ci_95_high': 1.1774, 'significant': True, 'test_used': 'welch_t_test'}`

### `segment_by_cohort`
- input: `{'metric': 'converted'}`
- result: `{'cohorts': [{'cohort': '1', 'control_n': 1247, 'treatment_n': 1034, 'control_mean': 0.081, 'treatment_mean': 0.0909, 'relative_lift_pct': 12.24}, {'cohort': '2', 'control_n': 1207, 'treatment_n': 1054, 'control_mean': 0.0746, 'treatment_mean': 0.0901, 'relative_lift_pct': 20.88}, {'cohort': '3', 'control_n': 1273, 'treatment_n': 1072, 'control_mean': 0.0872, 'treatment_mean': 0.0849, 'relative_lift_pct': -2.65}, {'cohort': '4', 'control_n': 1273, 'treatment_n': 1090, 'control_mean': 0.0825, 'treatment_mean': 0.0991, 'relative_lift_pct': 20.13}]}`

### `compute_minimum_detectable_effect`
- result: `{'baseline_rate': 0.0814, 'n_per_group': 5000, 'alpha': 0.05, 'power': 0.8, 'mde_absolute': 0.01532, 'mde_relative_pct': 18.82}`
