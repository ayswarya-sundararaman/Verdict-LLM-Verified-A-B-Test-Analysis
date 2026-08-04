import sys
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import anthropic  # noqa: E402

from src import chat_agent  # noqa: E402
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


def test_chat_turn_calls_tool_and_answers(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    responses = [
        _response([_tool_use_block("t1", "segment_by_cohort", {"metric": "revenue"})], "tool_use"),
        _response([_text_block("Cohort 1 had the strongest revenue lift.")], "end_turn"),
    ]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    answer, history = chat_agent.run_chat_turn(toolbox, [], "Which cohort drove revenue?", api_key="fake")

    assert answer == "Cohort 1 had the strongest revenue lift."
    assert toolbox.ledger[0]["tool"] == "segment_by_cohort"
    # history includes the new user question + assistant turns, ready for the next question
    assert history[0]["content"] == "Which cohort drove revenue?"


def test_chat_turn_preserves_prior_history(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    prior_history = [
        {"role": "user", "content": "Is the result significant?"},
        {"role": "assistant", "content": [SimpleNamespace(type="text", text="Yes, p=0.04.")]},
    ]
    responses = [_response([_text_block("As I said, yes — p=0.04.")], "end_turn")]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    answer, history = chat_agent.run_chat_turn(
        toolbox, prior_history, "Are you sure?", api_key="fake"
    )

    assert answer == "As I said, yes — p=0.04."
    # prior turns are still present, new question appended after them
    assert history[0] == prior_history[0]
    assert history[2]["content"] == "Are you sure?"


def test_chat_turn_respects_max_turns(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    responses = [
        _response([_tool_use_block(f"t{i}", "run_conversion_test", {})], "tool_use")
        for i in range(10)
    ]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: fake_client)

    answer, _ = chat_agent.run_chat_turn(toolbox, [], "Loop forever?", api_key="fake", max_turns=2)

    assert "wasn't able to finish" in answer
    assert fake_client.messages.create.call_count == 2
