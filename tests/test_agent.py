"""
test_agent.py
Tests run_agent() (the real Anthropic API loop) WITHOUT calling the API.
We fake anthropic.Anthropic so the loop's control flow — tool_use handling,
ledger population, termination on end_turn, max_turns fallback — is
verified for free and in CI. This is the piece of the pipeline that
touches an external, paid, non-deterministic service, so it's the piece
most worth pinning down with mocks rather than "just run it and eyeball
the output."

Live smoke-testing the real API is a separate, deliberate step — see
README "Testing the LLM agent" section.
"""

import sys
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import anthropic  # noqa: E402  (must be importable before we monkeypatch it)

from src import agent  # noqa: E402
from src.tools import Toolbox  # noqa: E402
from src.data_gen import generate_ab_test_data  # noqa: E402


def _text_block(text):
    return SimpleNamespace(type="text", text=text)


def _tool_use_block(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def _response(content, stop_reason):
    return SimpleNamespace(content=content, stop_reason=stop_reason)


def _make_fake_client(responses):
    fake_client = MagicMock()
    fake_client.messages.create.side_effect = responses
    return fake_client


def test_run_agent_executes_tools_then_returns_final_text(monkeypatch):
    """Two tool_use turns, then an end_turn with text — the common path."""
    toolbox = Toolbox(generate_ab_test_data())

    responses = [
        _response([_tool_use_block("t1", "check_sample_ratio_mismatch", {})], "tool_use"),
        _response([_tool_use_block("t2", "run_conversion_test", {})], "tool_use"),
        _response([_text_block("Conversion improved significantly. Ship it.")], "end_turn"),
    ]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    result = agent.run_agent(toolbox, api_key="fake-key")

    assert result == "Conversion improved significantly. Ship it."
    assert fake_client.messages.create.call_count == 3
    # both tool calls actually ran against the real stats engine and were logged
    assert [entry["tool"] for entry in toolbox.ledger] == [
        "check_sample_ratio_mismatch",
        "run_conversion_test",
    ]


def test_run_agent_stops_immediately_if_no_tool_use(monkeypatch):
    """Claude answers directly with no tool calls — loop should exit on turn 1."""
    toolbox = Toolbox(generate_ab_test_data())
    responses = [_response([_text_block("No analysis needed.")], "end_turn")]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    result = agent.run_agent(toolbox, api_key="fake-key")

    assert result == "No analysis needed."
    assert toolbox.ledger == []
    assert fake_client.messages.create.call_count == 1


def test_run_agent_respects_max_turns(monkeypatch):
    """Claude never stops calling tools — loop must not run forever."""
    toolbox = Toolbox(generate_ab_test_data())
    # every response is another tool_use, forever
    responses = [
        _response([_tool_use_block(f"t{i}", "run_conversion_test", {})], "tool_use")
        for i in range(10)
    ]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    result = agent.run_agent(toolbox, api_key="fake-key", max_turns=3)

    assert result == "Reached max turns without a final summary."
    assert fake_client.messages.create.call_count == 3


def test_run_agent_passes_tool_schemas_and_system_prompt(monkeypatch):
    """Sanity check we're actually sending the tools/system prompt we defined."""
    toolbox = Toolbox(generate_ab_test_data())
    responses = [_response([_text_block("done")], "end_turn")]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    agent.run_agent(toolbox, api_key="fake-key")

    _, kwargs = fake_client.messages.create.call_args
    assert kwargs["model"] == agent.MODEL
    assert kwargs["system"] == agent.SYSTEM_PROMPT
    tool_names = {t["name"] for t in kwargs["tools"]}
    assert tool_names == {
        "run_conversion_test",
        "run_revenue_test",
        "check_sample_ratio_mismatch",
        "compute_minimum_detectable_effect",
        "segment_by_cohort",
    }
