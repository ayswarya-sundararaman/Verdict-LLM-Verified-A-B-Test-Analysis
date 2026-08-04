import sys
import os
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import groq  # noqa: E402

from src import groq_chat_agent  # noqa: E402
from src.tools import Toolbox  # noqa: E402
from src.data_gen import generate_ab_test_data  # noqa: E402


def _tool_call(call_id, name, arguments_dict):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments_dict)),
        model_dump=lambda: {"id": call_id, "function": {"name": name, "arguments": json.dumps(arguments_dict)}, "type": "function"},
    )


def _message(content=None, tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls or [])


def _response(message):
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _make_fake_client(responses):
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = responses
    return fake_client


def test_groq_chat_calls_tool_then_answers(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    responses = [
        _response(_message(tool_calls=[_tool_call("c1", "run_revenue_test", {})])),
        _response(_message(content="Revenue lift looks solid.")),
    ]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(groq, "Groq", lambda **kwargs: fake_client)

    answer, history = groq_chat_agent.run_chat_turn_groq(
        toolbox, [], "How's the revenue lift?", api_key="fake"
    )

    assert answer == "Revenue lift looks solid."
    assert toolbox.ledger[0]["tool"] == "run_revenue_test"
    assert fake_client.chat.completions.create.call_count == 2
    assert history[0]["role"] == "system"


def test_groq_chat_no_tool_call_returns_directly(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    fake_client = _make_fake_client([_response(_message(content="Hi there."))])
    monkeypatch.setattr(groq, "Groq", lambda **kwargs: fake_client)

    answer, _ = groq_chat_agent.run_chat_turn_groq(toolbox, [], "hello", api_key="fake")

    assert answer == "Hi there."
    assert toolbox.ledger == []


def test_groq_chat_respects_max_turns(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    responses = [
        _response(_message(tool_calls=[_tool_call(f"c{i}", "run_conversion_test", {})]))
        for i in range(10)
    ]
    fake_client = _make_fake_client(responses)
    monkeypatch.setattr(groq, "Groq", lambda **kwargs: fake_client)

    answer, _ = groq_chat_agent.run_chat_turn_groq(
        toolbox, [], "loop forever?", api_key="fake", max_turns=2
    )

    assert "wasn't able to finish" in answer
    assert fake_client.chat.completions.create.call_count == 2


def test_groq_chat_auth_error_is_friendly(monkeypatch):
    toolbox = Toolbox(generate_ab_test_data())
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = Exception("Error 401: invalid api key")
    monkeypatch.setattr(groq, "Groq", lambda **kwargs: fake_client)

    answer, _ = groq_chat_agent.run_chat_turn_groq(toolbox, [], "hi", api_key="bad-key")

    assert "GROQ_API_KEY" in answer


def test_to_groq_tools_matches_anthropic_tool_names():
    from src.tools import TOOL_SCHEMAS

    converted = groq_chat_agent._to_groq_tools()
    assert len(converted) == len(TOOL_SCHEMAS)
    assert {t["function"]["name"] for t in converted} == {t["name"] for t in TOOL_SCHEMAS}


def test_check_groq_available_without_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    result = groq_chat_agent.check_groq_available()
    assert result["available"] is False
    assert "GROQ_API_KEY" in result["reason"]
