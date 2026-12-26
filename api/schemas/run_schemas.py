from typing import Annotated

from pydantic import Field, StrictBool

from types_schemas.llm import Run, ToolCallInput
from types_schemas.schemas import Base


class StartRequest(Base):
    objective: Annotated[str, Field(min_length=1, max_length=5000)]


class ApprovalRequest(Base):
    call_id: str
    approved: StrictBool  # only true or false, so "yes" or 1 is never read as an approval


class RunResponse(Run):
    """A run, plus the action a human has to decide on."""

    pending_call: ToolCallInput | None
