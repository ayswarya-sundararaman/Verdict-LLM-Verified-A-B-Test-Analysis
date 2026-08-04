import sys
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ollama  # noqa: E402

from src import ollama_chat_agent  # noqa: E402
from src.tools import Toolbox  # noqa: E402
from src.data_gen import generate_ab_test_data  # noqa: E402


def _tool_call(name, arguments):
    return SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))


def _message(content="", tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls or [])


def _response(message):
    return SimpleNamespace(message=message)


def test_ollama_chat_calls_tool_then_answers(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())

    responses = [
        _response(_message(tool_calls=[_tool_call("check_sample_ratio_mismatch", {})])),
        _response(_message(content="Sample ratio looks fine.")),
    ]
    fake_client = MagicMock()
    fake_client.chat.side_effect = responses
    monkeypatch.setattr(ollama, "Client", lambda **kwargs: fake_client)

    answer, history = ollama_chat_agent.run_chat_turn_ollama(
        toolbox, [], "Is there a sample ratio mismatch?"
    )

    assert answer == "Sample ratio looks fine."
    assert toolbox.ledger[0]["tool"] == "check_sample_ratio_mismatch"
    assert fake_client.chat.call_count == 2
    # a fresh (empty) history gets a system prompt prepended
    assert history[0]["role"] == "system"


def test_ollama_chat_no_tool_call_returns_directly(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    fake_client = MagicMock()
    fake_client.chat.side_effect = [_response(_message(content="No analysis needed."))]
    monkeypatch.setattr(ollama, "Client", lambda **kwargs: fake_client)

    answer, _ = ollama_chat_agent.run_chat_turn_ollama(toolbox, [], "hello")

    assert answer == "No analysis needed."
    assert toolbox.ledger == []


def test_ollama_chat_connection_error_is_friendly(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    fake_client = MagicMock()
    fake_client.chat.side_effect = ConnectionError("Connection refused")
    monkeypatch.setattr(ollama, "Client", lambda **kwargs: fake_client)

    answer, _ = ollama_chat_agent.run_chat_turn_ollama(toolbox, [], "is this significant?")

    assert "ollama serve" in answer.lower() or "ollama" in answer.lower()


def test_ollama_chat_respects_max_turns(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    responses = [
        _response(_message(tool_calls=[_tool_call("run_conversion_test", {})]))
        for _ in range(10)
    ]
    fake_client = MagicMock()
    fake_client.chat.side_effect = responses
    monkeypatch.setattr(ollama, "Client", lambda **kwargs: fake_client)

    answer, _ = ollama_chat_agent.run_chat_turn_ollama(
        toolbox, [], "loop forever?", max_turns=2
    )

    assert "wasn't able to finish" in answer
    assert fake_client.chat.call_count == 2


def test_to_ollama_tools_matches_anthropic_tool_names():
    from src.tools import TOOL_SCHEMAS

    converted = ollama_chat_agent._to_ollama_tools()
    assert len(converted) == len(TOOL_SCHEMAS)
    assert {t["function"]["name"] for t in converted} == {t["name"] for t in TOOL_SCHEMAS}
    assert all(t["type"] == "function" for t in converted)
