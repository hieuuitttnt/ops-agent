"""Questions we can answer just by reading the messages of a run."""

from types_schemas.llm import Message, ToolCallInput


def find_unanswered_calls(messages: list[Message]) -> list[ToolCallInput]:
    """Return the calls of the last assistant message that have no result yet."""
    answered_call_ids = set()

    # Read from the newest message back to the last thing the LLM said.
    for message in reversed(messages):
        if message.role == "tool":
            answered_call_ids.add(message.tool_call_id)

        if message.role == "assistant":
            unanswered_calls = []
            for tool_call in message.tool_calls:
                if tool_call.id not in answered_call_ids:
                    unanswered_calls.append(tool_call)
            return unanswered_calls

    return []


def find_used_call_ids(messages: list[Message]) -> set[str]:
    used_call_ids = set()
    for message in messages:
        for tool_call in message.tool_calls:
            used_call_ids.add(tool_call.id)
    return used_call_ids
