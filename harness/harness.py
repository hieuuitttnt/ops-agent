"""The entry point: start a run, look at it, and approve or deny an action."""

import time
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from core_model.llm_client import LLMClient
from executor.executor import Executor
from executor.results import make_failure
from harness.conversation import find_unanswered_calls
from harness.errors import ApprovalError
from harness.run_loop import RunLoop
from harness.run_recorder import RunRecorder
from store.event_store import EventStore
from store.run_store import RunStore
from types_schemas.llm import Message, Run, ToolCallInput


class Harness:
    def __init__(
        self,
        llm: LLMClient,
        executor: Executor,
        run_store: RunStore,
        event_store: EventStore,
        max_steps: int = 10,
        max_seconds: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.executor = executor
        self.run_store = run_store
        self.event_store = event_store
        self.recorder = RunRecorder(run_store, event_store)
        self.run_loop = RunLoop(llm, executor, self.recorder, max_steps, max_seconds, clock)

    def start(self, objective: str) -> Run:
        """Create a run and work on it until it finishes or needs approval."""
        run = Run(id=uuid4().hex, objective=objective)
        self.recorder.add_message(run, Message(role="user", content=run.objective))
        self.recorder.add_event(run, "run_started", {"objective": run.objective})
        self.run_loop.advance(run)
        return run

    def get_run(self, run_id: str) -> Run:
        return self.run_store.load(run_id)

    def get_events(self, run_id: str) -> list[dict[str, Any]]:
        self.run_store.load(run_id)  # raises RunNotFound for an unknown run
        return self.event_store.list_for_run(run_id)

    def pending_call(self, run: Run) -> ToolCallInput | None:
        """Return the call a human must decide on, if there is one."""
        if run.status != "waiting_approval":
            return None
        unanswered_calls = find_unanswered_calls(run.messages)
        return unanswered_calls[0]

    def decide(self, run_id: str, call_id: str, approved: bool) -> Run:
        """Approve or deny the waiting call, then continue the run."""
        run = self.run_store.load(run_id)
        tool_call = self._claim_pending_call(run, call_id)

        run.status = "running"
        self.run_store.save(run)
        self.recorder.add_event(
            run, "approval_decided", {"call_id": tool_call.id, "approved": approved}
        )

        if approved:
            result = self.executor.execute(tool_call, approved=True)
        else:
            message = "A human denied this action. It was not done."
            result = make_failure(tool_call, "user_denied", message, attempts=0)

        self.recorder.add_tool_result(run, tool_call, result)
        self.run_loop.advance(run)
        return run

    def _claim_pending_call(self, run: Run, call_id: str) -> ToolCallInput:
        """Return the waiting call, or raise ApprovalError if this decision is not allowed."""
        tool_call = self.pending_call(run)
        if tool_call is None:
            raise ApprovalError("this run is not waiting for approval")
        if tool_call.id != call_id:
            raise ApprovalError(f"the call waiting for approval is {tool_call.id}, not {call_id}")
        if not self.run_store.claim(run):
            raise ApprovalError("someone else has already decided")
        return tool_call
