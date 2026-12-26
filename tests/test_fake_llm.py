import pytest

from core_model.fake_llm import ScriptedLLM
from types_schemas.llm import Message


def test_replies_come_in_order_and_then_run_out():
    llm = ScriptedLLM([{"text": "one"}, "two"])
    assert llm.complete([]) == {"text": "one"}
    assert llm.complete([]) == "two"
    with pytest.raises(RuntimeError, match="no more replies"):
        llm.complete([])


def test_exception_in_the_script_is_raised_once():
    llm = ScriptedLLM([ConnectionError("LLM is down"), "ok"])
    with pytest.raises(ConnectionError):
        llm.complete([])
    assert llm.complete([]) == "ok"


def test_seen_is_not_changed_by_later_messages():
    llm = ScriptedLLM(["ok"])
    messages = [Message(role="user", content="hi")]
    llm.complete(messages)
    messages.append(Message(role="user", content="later"))
    assert [m.content for m in llm.seen[0]] == ["hi"]
