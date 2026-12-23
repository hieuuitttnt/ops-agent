from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from types_schemas.schemas import Base


class ToolCallInput(Base):
    id: Annotated[str, Field(min_length=1)]
    name: Annotated[str, Field(min_length=1)]
    arguments: dict[str, Any]


class LLMReply(Base):
    text: str = ""
    tool_calls: list[ToolCallInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_tool_calls(self):
        if not self.text and len(self.tool_calls) == 0:
            raise ValueError("LLMReply must have either text or tool_calls")

        check = set()
        for tool_call in self.tool_calls:
            if tool_call.id in check:
                raise ValueError(f"Duplicate tool call id: {tool_call.id}")
            check.add(tool_call.id)
        return self


class ToolCallOutput(Base):
    call_id: str
    ok: bool
    content: str
    error_code: str | None = None
    attempts: int


class Message(Base):
    role: Literal["user", "assistant", "tool"]
    content: str
    tool_calls: list[ToolCallInput] = Field(default_factory=list)
    tool_call_id: str | None = None


class Run(Base):
    id: str
    objective: Annotated[str, Field(min_length=1, max_length=5000)]
    status: Literal["running", "waiting_approval", "completed", "failed", "limit_exceeded"] = (
        "running"
    )
    messages: list[Message] = Field(default_factory=list)
    steps: int = 0
    active_seconds: float = 0.0
    answer: str | None = None
    reason: str | None = None
