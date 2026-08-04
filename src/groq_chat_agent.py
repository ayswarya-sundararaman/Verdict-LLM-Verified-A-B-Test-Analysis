"""
groq_chat_agent.py
Same job as chat_agent.py — answer follow-up questions by calling the
dashboard's tools on demand — running against Groq's free, fast, cloud-hosted
inference instead of a paid API or a slow local model. Free tier, no card
required (console.groq.com), and unlike Ollama this works from a deployed
server too, since it's a normal cloud API call, not localhost.

Groq's API is OpenAI-compatible, so tool schemas and the response shape
follow the OpenAI function-calling format — different from both Anthropic's
tools.py format and Ollama's, so this file adapts the wire format the same
way ollama_chat_agent.py does. tools.py stays the single source of truth
for what the five tools actually do.
"""

from __future__ import annotations

import json
import os
from typing import Any

from .tools import TOOL_SCHEMAS, Toolbox

GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_TIMEOUT_SECONDS = float(os.environ.get("GROQ_TIMEOUT_SECONDS", "30"))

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


def _to_groq_tools() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["input_schema"],
            },
        }
        for t in TOOL_SCHEMAS
    ]


def _friendly_error(exc: Exception) -> str:
    text = str(exc).lower()
    if "timed out" in text or "timeout" in text:
        return f"Groq didn't respond within {int(GROQ_TIMEOUT_SECONDS)}s — try again in a moment."
    if "401" in text or "authentication" in text or "invalid api key" in text:
        return "Groq API key is missing or invalid — check GROQ_API_KEY in .env."
    if "429" in text or "rate limit" in text:
        return "Hit Groq's free-tier rate limit — wait a minute and try again."
    return f"Groq error: {exc}"


def run_chat_turn_groq(
    toolbox: Toolbox,
    history: list[dict[str, Any]],
    question: str,
    api_key: str | None = None,
    model: str | None = None,
    max_turns: int = 5,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Same contract as chat_agent.run_chat_turn / ollama_chat_agent.run_chat_turn_ollama:
    runs one question through the tool-calling loop, using `history` (prior
    OpenAI-format messages, may be empty) as context. Returns (answer_text,
    updated_history).
    """
    import groq

    client = groq.Groq(
        api_key=api_key or os.environ.get("GROQ_API_KEY"), timeout=GROQ_TIMEOUT_SECONDS
    )
    model = model or GROQ_MODEL
    tools = _to_groq_tools()

    messages: list[dict[str, Any]] = list(history)
    if not messages:
        messages.append({"role": "system", "content": CHAT_SYSTEM_PROMPT})
    messages.append({"role": "user", "content": question})

    for _ in range(max_turns):
        try:
            response = client.chat.completions.create(
                model=model, messages=messages, tools=tools, max_tokens=800
            )
        except Exception as exc:
            return _friendly_error(exc), messages

        msg = response.choices[0].message
        messages.append(
            {
                "role": "assistant",
                "content": msg.content,
                **({"tool_calls": [tc.model_dump() for tc in msg.tool_calls]} if msg.tool_calls else {}),
            }
        )

        if not msg.tool_calls:
            return (msg.content or "").strip() or "I didn't get a clear answer — try rephrasing.", messages

        for call in msg.tool_calls:
            args = json.loads(call.function.arguments) if call.function.arguments else {}
            result = toolbox.execute(call.function.name, args)
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": str(result)}
            )

    fallback = "I wasn't able to finish looking into that — try a more specific question."
    return fallback, messages


def check_groq_available() -> dict:
    """Health check for /api/chat/status: is a Groq API key configured?"""
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return {
            "available": False,
            "reason": "GROQ_API_KEY isn't set — get a free key at console.groq.com and add it to .env.",
        }
    return {"available": True, "reason": None}
