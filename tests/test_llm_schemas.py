import pytest
from pydantic import ValidationError

from types_schemas.llm import LLMReply, Message, Run, ToolCallInput, ToolCallOutput

CALL = {"id": "call-1", "name": "get_service_status", "arguments": {"service_name": "user-login"}}


def test_text_only_reply():
    reply = LLMReply.model_validate({"text": "All good"})
    assert reply.text == "All good"
    assert reply.tool_calls == []


def test_tool_call_only_reply():
    reply = LLMReply.model_validate({"tool_calls": [CALL]})
    assert reply.text == ""
    assert reply.tool_calls[0].name == "get_service_status"
    assert reply.tool_calls[0].arguments == {"service_name": "user-login"}


def test_reply_with_text_and_two_calls():
    reply = LLMReply.model_validate(
        {"text": "Checking", "tool_calls": [CALL, CALL | {"id": "call-2"}]}
    )
    assert [call.id for call in reply.tool_calls] == ["call-1", "call-2"]


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"text": "", "tool_calls": []},
        {"text": "   "},
        {"text": "hi", "tool_calls": None},
        {"text": "hi", "extra": 1},
        {"tool_calls": [CALL, CALL]},
        None,
        "just a string",
    ],
    ids=["no-fields", "both-empty", "blank", "null-calls", "extra", "same-id", "none", "string"],
)
def test_bad_reply_is_rejected(raw):
    with pytest.raises(ValidationError):
        LLMReply.model_validate(raw)


@pytest.mark.parametrize(
    "change", [{"id": ""}, {"name": "  "}, {"arguments": "user-login"}, {"arguments": None}]
)
def test_bad_tool_call_is_rejected(change):
    with pytest.raises(ValidationError):
        ToolCallInput.model_validate(CALL | change)


def test_tool_call_needs_arguments_but_they_can_be_empty():
    assert ToolCallInput(id="1", name="a", arguments={}).arguments == {}
    with pytest.raises(ValidationError):
        ToolCallInput.model_validate({"id": "1", "name": "a"})


def test_tool_error_is_plain_text():
    result = ToolCallOutput(
        call_id="call-1", ok=False, content="No such tool", error_code="unknown_tool", attempts=0
    )
    assert result.content == "No such tool"


def test_unknown_message_role_is_rejected():
    with pytest.raises(ValidationError):
        Message.model_validate({"role": "system", "content": "hi"})


def test_new_run_defaults():
    run = Run(id="run-1", objective="Check user-login")
    assert run.status == "running"
    assert run.messages == []
    assert run.steps == 0
    assert run.answer is None
    assert run.reason is None


@pytest.mark.parametrize(
    "change", [{"objective": "  "}, {"objective": "x" * 5001}, {"status": "banana"}]
)
def test_bad_run_is_rejected(change):
    with pytest.raises(ValidationError):
        Run.model_validate({"id": "run-1", "objective": "Check user-login"} | change)


def test_run_survives_json_round_trip():
    run = Run(
        id="run-1",
        objective="Check user-login",
        messages=[
            Message(role="user", content="Check user-login"),
            Message(role="assistant", content="", tool_calls=[ToolCallInput(**CALL)]),
            Message(role="tool", content='{"status": "operational"}', tool_call_id="call-1"),
        ],
    )
    assert Run.model_validate_json(run.model_dump_json()) == run
