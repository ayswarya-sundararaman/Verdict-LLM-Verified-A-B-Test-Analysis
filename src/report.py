"""report.py — assembles the final markdown deliverable."""

from __future__ import annotations

from datetime import datetime, timezone


def build_markdown_report(narrative: str, toolbox, guardrail_report, mode: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# A/B Test Executive Summary",
        f"_Generated {ts} · mode: {mode}_",
        "",
        "## LLM Summary",
        narrative.strip(),
        "",
        "## Guardrail Check",
    ]

    if guardrail_report.passed:
        lines.append(
            f"PASSED — all {guardrail_report.total_numeric_claims} numeric claims "
            "in the summary trace back to a tool result."
        )
    else:
        lines.append("FAILED — review before sharing this summary externally.")
        if guardrail_report.unverified_claims:
            lines.append(
                f"- Unverified numbers in narrative: {guardrail_report.unverified_claims}"
            )
        for flag in guardrail_report.policy_flags:
            lines.append(f"- {flag}")

    lines += ["", "## Raw Tool Results (ground truth)", ""]
    for entry in toolbox.ledger:
        lines.append(f"### `{entry['tool']}`")
        if entry["input"]:
            lines.append(f"- input: `{entry['input']}`")
        lines.append(f"- result: `{entry['result']}`")
        lines.append("")

    return "\n".join(lines)
