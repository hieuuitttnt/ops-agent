from types_schemas.llm import ToolCallInput, ToolCallOutput


def make_success(tool_call: ToolCallInput, content: str, attempts: int) -> ToolCallOutput:
    return ToolCallOutput(
        call_id=tool_call.id,
        ok=True,
        content=content,
        error_code=None,
        attempts=attempts,
    )


def make_failure(
    tool_call: ToolCallInput, error_code: str, message: str, attempts: int
) -> ToolCallOutput:
    return ToolCallOutput(
        call_id=tool_call.id,
        ok=False,
        content=message,
        error_code=error_code,
        attempts=attempts,
    )
