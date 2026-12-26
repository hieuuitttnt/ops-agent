from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel


@dataclass
class ToolSpec:
    """Everything the executor needs to know about one tool."""

    name: str
    function: Callable[[Any], Any]
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    needs_approval: bool
