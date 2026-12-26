import threading

import pytest

from executor.errors import TransientToolError
from executor.executor import Executor
from executor.tool_registry import build_tool_specs
from executor.tool_spec import ToolSpec
from tools.mock_tools import MockTools
from types_schemas.llm import ToolCallInput
from types_schemas.schemas import Base


class EchoInput(Base):
    text: str


class EchoOutput(Base):
    text: str


class FakeTool:
    """Each run uses the next step: an exception is raised, a function is called,
    anything else is returned."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.runs = 0

    def __call__(self, request):
        step = self.steps[self.runs]
        self.runs += 1
        if isinstance(step, Exception):
            raise step
        return step() if callable(step) else step


CALL = ToolCallInput(id="call-1", name="echo", arguments={"text": "hi"})
GOOD = {"text": "hi"}


def make_executor(tool, needs_approval=False, timeout=5):
    delays = []
    spec = ToolSpec("echo", tool, EchoInput, EchoOutput, needs_approval)
    return Executor([spec], timeout=timeout, sleep=delays.append), delays


@pytest.fixture
def hang():
    """A function that blocks until the test is over."""
    test_is_over = threading.Event()
    yield test_is_over.wait
    test_is_over.set()


def test_success():
    executor, _ = make_executor(FakeTool(GOOD))
    result = executor.execute(CALL)
    assert (result.ok, result.content, result.attempts) == (True, '{"text":"hi"}', 1)


@pytest.mark.parametrize(
    ("change", "code", "hint"),
    [
        ({"name": "nope"}, "unknown_tool", "echo"),
        ({"arguments": {}}, "invalid_input", "text: Field required"),
    ],
)
def test_bad_call_never_reaches_the_tool(change, code, hint):
    tool = FakeTool()
    executor, _ = make_executor(tool)
    result = executor.execute(CALL.model_copy(update=change))
    assert (result.error_code, result.attempts, tool.runs) == (code, 0, 0)
    assert hint in result.content


def test_temporary_error_is_retried_until_it_works():
    executor, delays = make_executor(FakeTool(TransientToolError(), TransientToolError(), GOOD))
    result = executor.execute(CALL)
    assert (result.ok, result.attempts, delays) == (True, 3, [0.2, 0.4])


def test_temporary_error_stops_after_three_attempts():
    tool = FakeTool(*[TransientToolError()] * 5)
    executor, delays = make_executor(tool)
    result = executor.execute(CALL)
    assert (result.error_code, result.attempts, tool.runs) == ("temporary_error", 3, 3)
    assert delays == [0.2, 0.4]


def test_slow_tool_times_out(hang):
    executor, _ = make_executor(FakeTool(hang, hang, hang), timeout=0.02)
    result = executor.execute(CALL)
    assert (result.error_code, result.attempts) == ("timeout", 3)


@pytest.mark.parametrize("output", [{"secret": 1}, None, EchoOutput.model_construct(text=5)])
def test_bad_output_is_rejected(output):
    executor, _ = make_executor(FakeTool(output))
    result = executor.execute(CALL)
    assert (result.error_code, result.attempts) == ("invalid_output", 1)
    assert "secret" not in result.content


def test_unexpected_error_hides_the_details():
    executor, _ = make_executor(FakeTool(KeyError("db-password")))
    result = executor.execute(CALL)
    assert (result.error_code, result.attempts) == ("internal_error", 1)
    assert "db-password" not in result.content


def test_unapproved_call_does_not_run():
    tool = FakeTool(GOOD)
    executor, _ = make_executor(tool, needs_approval=True)
    assert executor.execute(CALL).error_code == "approval_required"
    assert tool.runs == 0


def test_approved_call_that_times_out_is_not_retried(hang):
    tool = FakeTool(hang, GOOD)
    executor, _ = make_executor(tool, needs_approval=True, timeout=0.02)
    result = executor.execute(CALL, approved=True)
    assert (result.error_code, result.attempts, tool.runs) == ("outcome_unknown", 1, 1)


def test_approved_call_with_temporary_error_is_not_retried():
    tool = FakeTool(TransientToolError(), GOOD)
    executor, _ = make_executor(tool, needs_approval=True)
    assert executor.execute(CALL, approved=True).error_code == "outcome_unknown"
    assert tool.runs == 1


def test_only_create_incident_needs_approval():
    specs = build_tool_specs(MockTools())
    assert [spec.name for spec in specs if spec.needs_approval] == ["create_incident"]


def test_unknown_service_tells_the_llm_which_ones_exist():
    call = ToolCallInput(id="1", name="get_service_status", arguments={"service_name": "nope"})
    result = Executor(build_tool_specs(MockTools())).execute(call)
    assert (result.error_code, result.attempts) == ("tool_error", 1)
    assert "checkout-api" in result.content
