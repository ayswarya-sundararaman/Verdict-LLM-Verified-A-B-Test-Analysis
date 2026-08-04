"""
ollama_chat_agent.py
Same job as chat_agent.py — answer follow-up questions by calling the
dashboard's tools on demand — but running entirely on your own machine via
Ollama, with zero API calls and zero cost. Requires Ollama installed and
running locally (https://ollama.com), and a tool-calling-capable model
pulled (default: qwen3 — see README for setup).

Tool schemas are converted from tools.py's Anthropic-format TOOL_SCHEMAS
into Ollama/OpenAI's {"type": "function", "function": {...}} shape, so
there's still one source of truth for what the five tools do — this file
only adapts the wire format and the request/response loop.
"""

from __future__ import annotations

import os
from typing import Any

from .tools import TOOL_SCHEMAS, Toolbox

OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("OLLAMA_TIMEOUT_SECONDS", "90"))

CHAT_SYSTEM_PROMPT = """You are a data-science assistant sitting next to a live \
A/B test dashboard, running locally. A data scientist is asking follow-up \
questions about the experiment.

Rules:
1. Call a tool to get real numbers before stating any statistic — never \
guess or estimate one.
2. You may need to call more than one tool before you can answer. Keep \
calling tools until you have what you need, then answer in plain text.
3. Keep answers short: 2-5 sentences unless a breakdown is asked for.
4. If the available tools can't answer the question, say so plainly.
"""


def _to_ollama_tools() -> list[dict]:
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
        return (
            f"The local model didn't respond within {int(OLLAMA_TIMEOUT_SECONDS)}s. It may still be "
            "loading into memory (slow on the first question after a restart), or the model/machine "
            "combo is too slow for this. Try again, or switch to a smaller model — see README."
        )
    if "connection" in text or "refused" in text or "connect" in text:
        return (
            "Can't reach Ollama on this machine. Make sure it's running — "
            "open the Ollama app, or run `ollama serve` in a terminal — then try again."
        )
    if "not found" in text or "404" in text:
        return (
            f"Model '{OLLAMA_MODEL}' isn't pulled yet. Run `ollama pull {OLLAMA_MODEL}` "
            "in a terminal (it's a one-time download), then try again."
        )
    return f"Local model error: {exc}"


def run_chat_turn_ollama(
    toolbox: Toolbox,
    history: list[dict[str, Any]],
    question: str,
    model: str | None = None,
    max_turns: int = 5,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Same contract as chat_agent.run_chat_turn: runs one question through the
    tool-calling loop against a local Ollama model, using `history` (prior
    messages, may be empty) as context. Returns (answer_text, updated_history).
    """
    import ollama

    client = ollama.Client(host=OLLAMA_HOST, timeout=OLLAMA_TIMEOUT_SECONDS)
    model = model or OLLAMA_MODEL
    tools = _to_ollama_tools()

    messages: list[Any] = list(history)
    if not messages:
        messages.append({"role": "system", "content": CHAT_SYSTEM_PROMPT})
    messages.append({"role": "user", "content": question})

    for _ in range(max_turns):
        try:
            response = client.chat(model=model, messages=messages, tools=tools)
        except Exception as exc:  # ollama.RequestError / ResponseError / connection errors
            return _friendly_error(exc), messages

        messages.append(response.message)

        if not response.message.tool_calls:
            return (response.message.content or "").strip() or (
                "I didn't get a clear answer from the local model — try rephrasing."
            ), messages

        for call in response.message.tool_calls:
            result = toolbox.execute(call.function.name, dict(call.function.arguments))
            messages.append(
                {"role": "tool", "tool_name": call.function.name, "content": str(result)}
            )

    fallback = "I wasn't able to finish looking into that — try a more specific question."
    return fallback, messages


def check_ollama_available(model: str | None = None) -> dict:
    """Health check for /api/chat/status: is Ollama running, and is the model pulled?"""
    import ollama

    model = model or OLLAMA_MODEL
    try:
        client = ollama.Client(host=OLLAMA_HOST)
        local_models = {m.model for m in client.list().models}
        # tags may or may not include ":latest" — check both forms
        pulled = model in local_models or f"{model}:latest" in local_models or any(
            m.split(":")[0] == model.split(":")[0] for m in local_models
        )
        if not pulled:
            return {
                "available": False,
                "reason": f"Ollama is running, but '{model}' isn't pulled yet. "
                f"Run: ollama pull {model}",
            }
        return {"available": True, "reason": None}
    except Exception as exc:
        return {"available": False, "reason": _friendly_error(exc)}
