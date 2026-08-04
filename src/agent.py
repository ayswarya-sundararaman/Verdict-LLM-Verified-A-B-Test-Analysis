"""
agent.py
Runs the agentic tool-calling loop: Claude is given the tool schemas from
tools.py and a system prompt that forbids it from stating any number it
did not get from a tool call. We loop on stop_reason == "tool_use" until
Claude produces a final text summary.

A --demo mode (see cli.py) skips the live API call and instead runs a
scripted tool-call sequence, so the whole pipeline (tools -> ledger ->
guardrails -> report) can be exercised and demoed without an API key.
"""

from __future__ import annotations

import os
from typing import Any

from .tools import TOOL_SCHEMAS, Toolbox

MODEL = "claude-sonnet-5"  # see README for current model options

SYSTEM_PROMPT = """You are a senior product data scientist producing an \
executive summary of an A/B test for a PM audience.

Hard rules:
1. You MUST call tools to get every number before you state it. Never \
estimate, round from memory, or invent a statistic.
2. Always call check_sample_ratio_mismatch first. If SRM is detected, lead \
the summary with that warning and treat every other result as provisional.
3. For any metric that is NOT statistically significant, call \
compute_minimum_detectable_effect and say whether the test was underpowered \
or the effect is genuinely likely null.
4. Call segment_by_cohort on the primary metric to check the effect is \
consistent, not driven by a single cohort/novelty effect.
5. End with a clear one-line recommendation: Ship, Hold for more data, or \
Do not ship, plus the single strongest piece of evidence for it.
6. Every specific number in your summary must be traceable to a tool result. \
Do not restate a number with different rounding than the tool returned it.
"""


def run_agent(toolbox: Toolbox, api_key: str | None = None, max_turns: int = 8) -> str:
    """Real agentic loop against the Anthropic API. Requires ANTHROPIC_API_KEY."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))

    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": (
                "Analyze this A/B test and give me an executive summary I can "
                "bring to the ship/no-ship review."
            ),
        }
    ]

    for _ in range(max_turns):
        response = client.messages.create(
            model=MODEL,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            tools=TOOL_SCHEMAS,
            messages=messages,
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            return "".join(
                block.text for block in response.content if block.type == "text"
            )

        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = toolbox.execute(block.name, block.input)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(result),
                    }
                )
        messages.append({"role": "user", "content": tool_results})

    return "Reached max turns without a final summary."


def run_agent_demo(toolbox: Toolbox) -> str:
    """
    Scripted stand-in for the live agent loop: calls the same tools in the
    same order the system prompt instructs, then hands back a templated
    narrative built ONLY from the ledger. No API key needed. Useful for
    reviewers running this repo without credentials, and as a golden-path
    check that the guardrail logic actually catches drift.
    """
    srm = toolbox.execute("check_sample_ratio_mismatch", {})
    conv = toolbox.execute("run_conversion_test", {})
    rev = toolbox.execute("run_revenue_test", {})
    cohorts = toolbox.execute("segment_by_cohort", {"metric": "converted"})["cohorts"]

    lines = []
    if srm["srm_detected"]:
        lines.append(
            f"WARNING: Sample ratio mismatch detected (p={srm['p_value']}). "
            "Treat all results below as provisional until assignment is fixed."
        )
    else:
        lines.append(f"Sample ratio check passed (observed split {srm['observed_ratio']}).")

    sig = "a statistically significant" if conv["significant"] else "a non-significant"
    lines.append(
        f"Conversion rate moved from {conv['control_value']:.2%} to "
        f"{conv['treatment_value']:.2%} ({conv['relative_lift_pct']:+.2f}% relative), "
        f"{sig} change (p={conv['p_value']})."
    )

    if not conv["significant"]:
        mde = toolbox.execute("compute_minimum_detectable_effect", {})
        lines.append(
            f"At current sample size the test can only reliably detect a "
            f"{mde['mde_relative_pct']:.1f}% relative lift or larger — this "
            f"result may simply be underpowered rather than a true null."
        )

    sig_r = "a statistically significant" if rev["significant"] else "a non-significant"
    lines.append(
        f"Revenue per user moved from ${rev['control_value']:.2f} to "
        f"${rev['treatment_value']:.2f} ({rev['relative_lift_pct']:+.2f}% relative), "
        f"{sig_r} change (p={rev['p_value']})."
    )

    lift_spread = [c["relative_lift_pct"] for c in cohorts]
    if lift_spread:
        lines.append(
            f"Cohort breakdown shows relative lift ranging from "
            f"{min(lift_spread):+.1f}% to {max(lift_spread):+.1f}% across "
            f"{len(cohorts)} signup cohorts."
        )

    if srm["srm_detected"]:
        rec = "Do not ship — fix the sample ratio mismatch and rerun."
    elif conv["significant"] and conv["absolute_lift"] > 0:
        rec = "Ship — conversion lift is significant and positive."
    else:
        rec = "Hold for more data — result is not yet statistically significant."
    lines.append(f"\nRecommendation: {rec}")

    return "\n".join(lines)
