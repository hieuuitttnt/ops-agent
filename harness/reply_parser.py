import json
from typing import Any

from pydantic import ValidationError

from harness.conversation import find_used_call_ids
from harness.errors import BadReplyError
from types_schemas.llm import LLMReply, Message
from types_schemas.validation import describe_validation_error


def parse_reply(raw_reply: Any, messages: list[Message]) -> LLMReply:
    """Turn the raw LLM output into an LLMReply, or raise BadReplyError."""
    try:
        # Runs are stored as JSON, so a reply that cannot become JSON is a bad reply too.
        if not isinstance(raw_reply, str):
            raw_reply = json.dumps(raw_reply, allow_nan=False)
        reply = LLMReply.model_validate_json(raw_reply)
    except ValidationError as error:
        raise BadReplyError(describe_validation_error(error)) from error
    except (TypeError, ValueError, RecursionError) as error:
        raise BadReplyError("the reply is not valid JSON") from error

    # Approvals are matched by call id. If an id came back for a new action,
    # clicking "approve" twice could approve that new action by mistake.
    used_call_ids = find_used_call_ids(messages)
    for tool_call in reply.tool_calls:
        if tool_call.id in used_call_ids:
            raise BadReplyError(f"tool call id {tool_call.id} was already used")

    return reply
