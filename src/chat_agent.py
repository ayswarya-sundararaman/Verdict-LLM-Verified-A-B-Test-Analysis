"""
chat_agent.py
Free-form follow-up Q&A over the experiment, for the dashboard's AI
assistant panel. Same five tools as agent.py's executive summary, just
called on-demand based on what's asked instead of in a fixed sequence.
Each turn is guardrail-checked the same way the summary is — see
webapp/main.py's /api/chat endpoint.
"""

from __future__ import annotations

import os
from typing import Any

from .tools import TOOL_SCHEMAS, Toolbox

MODEL = "claude-sonnet-5"  # see README for current model options

CHAT_SYSTEM_PROMPT = """You are a data-science assistant sitting next to a live \
A/B test dashboard. A data scientist has already seen the headline summary and \
is asking follow-up questions to dig deeper.

Rules:
1. Call a tool to get real numbers before stating any statistic. Don't reuse a \
number from earlier in the conversation if the question asks for a different \
cut (a different cohort, a different metric, a different sample size) — call \
the tool again with the right arguments.
2. Keep answers tight: 2-5 sentences, unless the question explicitly asks for a \
breakdown or list.
3. If the available tools genuinely can't answer the question, say so plainly \
instead of guessing.
4. Ground any recommendation in the significance, SRM, and MDE results — not \
generic A/B testing advice.
5. Every number you state must trace back to a tool result from this \
conversation, not from memory.
"""


def run_chat_turn(
    toolbox: Toolbox,
    history: list[dict[str, Any]],
    question: str,
    api_key: str | None = None,
    max_turns: int = 5,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Runs one user question through the tool-calling loop, using `history`
    (prior raw API messages, may be empty) as context.

    Returns (answer_text, updated_history). Tool calls made during this
    turn land in toolbox.ledger as usual, so the caller can guardrail-check
    the answer the same way the executive summary is checked.
    """
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))

    messages: list[dict[str, Any]] = list(history) + [{"role": "user", "content": question}]

    for _ in range(max_turns):
        response = client.messages.create(
            model=MODEL,
            max_tokens=800,
            system=CHAT_SYSTEM_PROMPT,
            tools=TOOL_SCHEMAS,
            messages=messages,
        )
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            answer = "".join(
                block.text for block in response.content if block.type == "text"
            )
            return answer, messages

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

    fallback = "I wasn't able to finish looking into that — try a more specific question."
    return fallback, messages
