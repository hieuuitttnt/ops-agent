from typing import Any

from types_schemas.llm import Message


class ScriptedLLM:
    """Plays back prepared replies: call number n gets reply number n. Used in tests."""

    def __init__(self, replies: list[Any]):
        self.replies = replies
        self.seen: list[list[Message]] = []  # what the LLM was shown on each call

    def complete(self, messages: list[Message]) -> Any:
        call_number = len(self.seen)
        # Copy the list, because the harness keeps adding messages to the original.
        self.seen.append(messages.copy())

        if call_number >= len(self.replies):
            raise RuntimeError("script has no more replies")

        reply = self.replies[call_number]
        if isinstance(reply, Exception):
            raise reply
        return reply
