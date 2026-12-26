"""Runs one tool call and always returns a result. A broken tool never crashes the harness."""

import logging
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from executor.errors import TransientToolError
from executor.results import make_failure, make_success
from executor.timeout import run_with_timeout
from executor.tool_spec import ToolSpec
from tools.mock_tools import UnknownServiceError
from types_schemas.llm import ToolCallInput, ToolCallOutput
from types_schemas.validation import describe_validation_error

logger = logging.getLogger(__name__)

FIRST_RETRY_DELAY = 0.2  # seconds


class Executor:
    def __init__(
        self,
        tool_specs: list[ToolSpec],
        timeout: float = 5,
        max_attempts: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.sleep = sleep
        self.tool_specs: dict[str, ToolSpec] = {}
        for tool_spec in tool_specs:
            self.tool_specs[tool_spec.name] = tool_spec

    def needs_approval(self, tool_call: ToolCallInput) -> bool:
        return self.tool_specs[tool_call.name].needs_approval

    def check(self, tool_call: ToolCallInput) -> ToolCallOutput | None:
        """Return an error if the call cannot run, or None if it is valid."""
        tool_spec = self.tool_specs.get(tool_call.name)
        if tool_spec is None:
            known_tools = ", ".join(self.tool_specs)
            message = f"No such tool. Available tools: {known_tools}"
            return make_failure(tool_call, "unknown_tool", message, attempts=0)

        try:
            tool_spec.input_model.model_validate(tool_call.arguments)
        except ValidationError as error:
            message = describe_validation_error(error)
            return make_failure(tool_call, "invalid_input", message, attempts=0)

        return None

    def execute(self, tool_call: ToolCallInput, approved: bool = False) -> ToolCallOutput:
        error_result = self.check(tool_call)
        if error_result is not None:
            return error_result

        # The harness already asks for approval. This second check protects us from a harness bug.
        if self.needs_approval(tool_call) and not approved:
            message = "A human must approve this action first."
            return make_failure(tool_call, "approval_required", message, attempts=0)

        return self._run_with_retries(tool_call)

    def _run_with_retries(self, tool_call: ToolCallInput) -> ToolCallOutput:
        tool_spec = self.tool_specs[tool_call.name]
        tool_input = tool_spec.input_model.model_validate(tool_call.arguments)
        attempt = 1
        retry_delay = FIRST_RETRY_DELAY

        while True:
            try:
                tool_output = run_with_timeout(tool_spec.function, tool_input, self.timeout)
            except TimeoutError:
                error_code = "timeout"
            except TransientToolError:
                error_code = "temporary_error"
            except UnknownServiceError as error:
                return make_failure(tool_call, "tool_error", str(error), attempt)
            except Exception:
                # Details go to our log only. They could expose internals to the LLM.
                logger.exception("tool %s crashed", tool_call.name)
                message = "The tool failed unexpectedly."
                return make_failure(tool_call, "internal_error", message, attempt)
            else:
                return self._check_output(tool_call, tool_output, attempt)

            # Only a timeout or a temporary error gets here.
            if tool_spec.needs_approval:
                # The action may have happened and only the answer got lost.
                # Trying again could do it twice, so we stop.
                message = "No confirmation. It may already be done, so check before retrying."
                return make_failure(tool_call, "outcome_unknown", message, attempt)

            if attempt >= self.max_attempts:
                message = f"Still failing after {attempt} attempts."
                return make_failure(tool_call, error_code, message, attempt)

            self.sleep(retry_delay)
            retry_delay = retry_delay * 2
            attempt = attempt + 1

    def _check_output(
        self, tool_call: ToolCallInput, tool_output: Any, attempt: int
    ) -> ToolCallOutput:
        # Pydantic does not re-check an object that is already a model, so turn it into a dict.
        if isinstance(tool_output, BaseModel):
            tool_output = tool_output.model_dump()

        output_model = self.tool_specs[tool_call.name].output_model
        try:
            checked_output = output_model.model_validate(tool_output)
        except ValidationError as error:
            problem = describe_validation_error(error)
            logger.error("tool %s returned bad output: %s", tool_call.name, problem)
            message = "The tool returned invalid data."
            return make_failure(tool_call, "invalid_output", message, attempt)

        return make_success(tool_call, checked_output.model_dump_json(), attempt)
