from typing import Any, Protocol

from types_schemas.llm import Message


class LLMClient(Protocol):
    """The only thing the harness knows about an LLM. Any class with this method works."""

    def complete(self, messages: list[Message]) -> Any: ...
