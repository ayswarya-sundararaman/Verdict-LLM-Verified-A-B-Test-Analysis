"""
tools.py
Defines the tool schemas Claude is offered (Anthropic API tool-use format)
and a Toolbox that actually executes them against the loaded experiment
DataFrame. Every tool call and its raw result is logged to
Toolbox.ledger — that ledger is the ground truth guardrails.py checks the
LLM's final narrative against.
"""

from __future__ import annotations

from typing import Any

from . import stats_engine as se

TOOL_SCHEMAS: list[dict] = [
    {
        "name": "run_conversion_test",
        "description": (
            "Run a two-proportion z-test comparing control vs treatment "
            "conversion rate. Use this for any binary conversion/signup/click "
            "metric. Returns lift, p-value, and 95% CI."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "run_revenue_test",
        "description": (
            "Run a Welch's t-test comparing control vs treatment revenue-per-user. "
            "Use this for any continuous metric like revenue, session length, or "
            "items purchased. Returns lift, p-value, and 95% CI."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "check_sample_ratio_mismatch",
        "description": (
            "Check whether the observed control/treatment split matches the "
            "intended allocation (default 50/50). Always call this BEFORE "
            "trusting any other result — SRM invalidates downstream metrics."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "expected_ratio": {
                    "type": "number",
                    "description": "Intended proportion assigned to control, e.g. 0.5",
                    "default": 0.5,
                }
            },
            "required": [],
        },
    },
    {
        "name": "compute_minimum_detectable_effect",
        "description": (
            "Compute the minimum relative lift the current sample size could "
            "reliably detect for the conversion metric. Use this when a result "
            "is NOT significant, to tell whether that's a true null or an "
            "underpowered test."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "power": {"type": "number", "default": 0.8},
            },
            "required": [],
        },
    },
    {
        "name": "segment_by_cohort",
        "description": (
            "Break the conversion or revenue lift down by signup cohort week. "
            "Use this to check whether the effect is consistent across cohorts "
            "or driven by a novelty effect in one segment."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {
                    "type": "string",
                    "enum": ["converted", "revenue"],
                    "description": "Which metric to break down by cohort.",
                }
            },
            "required": ["metric"],
        },
    },
]


class Toolbox:
    """Holds the experiment data and executes tool calls against it."""

    def __init__(self, df):
        self.df = df
        self.ledger: list[dict[str, Any]] = []  # ground-truth log for guardrails

    def _log(self, name: str, input_: dict, result: dict) -> dict:
        entry = {"tool": name, "input": input_, "result": result}
        self.ledger.append(entry)
        return result

    def execute(self, name: str, input_: dict) -> dict:
        df = self.df
        control = df[df["group"] == "control"]
        treatment = df[df["group"] == "treatment"]

        if name == "run_conversion_test":
            result = se.two_proportion_ztest(
                control_conversions=int(control["converted"].sum()),
                control_n=len(control),
                treatment_conversions=int(treatment["converted"].sum()),
                treatment_n=len(treatment),
            ).to_dict()

        elif name == "run_revenue_test":
            result = se.welch_ttest(
                control_values=control["revenue"].tolist(),
                treatment_values=treatment["revenue"].tolist(),
            ).to_dict()

        elif name == "check_sample_ratio_mismatch":
            result = se.sample_ratio_mismatch(
                control_n=len(control),
                treatment_n=len(treatment),
                expected_ratio=input_.get("expected_ratio", 0.5),
            )

        elif name == "compute_minimum_detectable_effect":
            baseline = control["converted"].mean()
            result = se.minimum_detectable_effect(
                baseline_rate=float(baseline),
                n_per_group=len(control),
                power=input_.get("power", 0.8),
            )

        elif name == "segment_by_cohort":
            metric = input_["metric"]
            result = {"cohorts": se.cohort_breakdown(df, "group", "cohort_week", metric)}

        else:
            result = {"error": f"Unknown tool: {name}"}

        return self._log(name, input_, result)
