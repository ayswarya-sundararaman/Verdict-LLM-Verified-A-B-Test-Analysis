# A/B Test Executive Summary
_Generated 2026-08-04 17:26 UTC · mode: demo (scripted, no API)_

## LLM Summary
Sample ratio check passed (observed split 0.5).
Conversion rate moved from 8.14% to 9.28% (+14.00% relative), a statistically significant change (p=0.04324).
Revenue per user moved from $3.37 to $4.13 (+22.54% relative), a statistically significant change (p=0.00409).
Cohort breakdown shows relative lift ranging from +4.7% to +21.7% across 4 signup cohorts.

Recommendation: Ship — conversion lift is significant and positive.

## Guardrail Check
PASSED — all 12 numeric claims in the summary trace back to a tool result.

## Raw Tool Results (ground truth)

### `check_sample_ratio_mismatch`
- result: `{'control_n': 5000, 'treatment_n': 5000, 'observed_ratio': 0.5, 'expected_ratio': 0.5, 'chi2': 0.0, 'p_value': 1.0, 'srm_detected': False, 'note': 'No SRM detected at alpha=0.01.'}`

### `run_conversion_test`
- result: `{'metric': 'conversion_rate', 'control_n': 5000, 'treatment_n': 5000, 'control_value': 0.0814, 'treatment_value': 0.0928, 'absolute_lift': 0.0114, 'relative_lift_pct': 14.0, 'p_value': 0.04324, 'ci_95_low': 0.00035, 'ci_95_high': 0.02245, 'significant': True, 'test_used': 'two_proportion_z_test'}`

### `run_revenue_test`
- result: `{'metric': 'revenue_per_user', 'control_n': 5000, 'treatment_n': 5000, 'control_value': 3.3696, 'treatment_value': 4.1292, 'absolute_lift': 0.7596, 'relative_lift_pct': 22.54, 'p_value': 0.00409, 'ci_95_low': 0.2412, 'ci_95_high': 1.2781, 'significant': True, 'test_used': 'welch_t_test'}`

### `segment_by_cohort`
- input: `{'metric': 'converted'}`
- result: `{'cohorts': [{'cohort': '1', 'control_n': 1247, 'treatment_n': 1167, 'control_mean': 0.081, 'treatment_mean': 0.0985, 'relative_lift_pct': 21.67}, {'cohort': '2', 'control_n': 1207, 'treatment_n': 1248, 'control_mean': 0.0746, 'treatment_mean': 0.0825, 'relative_lift_pct': 10.68}, {'cohort': '3', 'control_n': 1273, 'treatment_n': 1293, 'control_mean': 0.0872, 'treatment_mean': 0.0913, 'relative_lift_pct': 4.66}, {'cohort': '4', 'control_n': 1273, 'treatment_n': 1292, 'control_mean': 0.0825, 'treatment_mean': 0.0991, 'relative_lift_pct': 20.11}]}`
