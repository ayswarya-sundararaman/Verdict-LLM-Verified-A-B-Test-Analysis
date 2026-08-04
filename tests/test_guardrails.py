import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.guardrails import check_narrative


FAKE_LEDGER = [
    {
        "tool": "run_conversion_test",
        "input": {},
        "result": {
            "control_value": 0.084,
            "treatment_value": 0.0941,
            "relative_lift_pct": 12.02,
            "p_value": 0.0031,
            "significant": True,
        },
    },
    {
        "tool": "check_sample_ratio_mismatch",
        "input": {},
        "result": {"srm_detected": False, "p_value": 0.71},
    },
]


def test_narrative_grounded_in_ledger_passes():
    narrative = (
        "Conversion rate moved from 8.40% to 9.41%, a 12.02% relative lift "
        "(p=0.0031), a statistically significant change. Ship it."
    )
    report = check_narrative(narrative, FAKE_LEDGER)
    assert report.passed is True
    assert report.unverified_claims == []


def test_narrative_with_invented_number_fails():
    narrative = (
        "Conversion rate improved by 47.5% relative lift, a huge and "
        "statistically significant win. Ship it."
    )
    report = check_narrative(narrative, FAKE_LEDGER)
    assert report.passed is False
    assert 47.5 in report.unverified_claims


def test_srm_detected_but_narrative_says_ship_flags_policy_violation():
    ledger = [
        {
            "tool": "check_sample_ratio_mismatch",
            "input": {},
            "result": {"srm_detected": True, "p_value": 0.001},
        }
    ]
    narrative = "Results look positive overall. Ship it."
    report = check_narrative(narrative, ledger)
    assert report.passed is False
    assert any("SRM" in flag for flag in report.policy_flags)
