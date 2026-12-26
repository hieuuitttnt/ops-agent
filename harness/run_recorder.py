from typing import Any

from store.event_store import EventStore
from store.run_store import RunStore
from types_schemas.llm import Message, Run, ToolCallInput, ToolCallOutput


class RunRecorder:
    """Changes a run and saves it right away, so nothing is lost after a restart."""

    def __init__(self, run_store: RunStore, event_store: EventStore):
        self.run_store = run_store
        self.event_store = event_store

    def add_message(self, run: Run, message: Message) -> None:
        run.messages.append(message)
        self.run_store.save(run)

    def add_event(self, run: Run, event_type: str, data: dict[str, Any]) -> None:
        self.event_store.add(run.id, event_type, data)

    def add_tool_result(self, run: Run, tool_call: ToolCallInput, result: ToolCallOutput) -> None:
        """Add the result to the conversation, so the LLM sees it on its next turn."""
        if result.ok:
            content = result.content
        else:
            content = f"ERROR {result.error_code}: {result.content}"

        self.add_message(run, Message(role="tool", content=content, tool_call_id=tool_call.id))
        self.add_event(
            run,
            "tool_finished",
            {
                "tool": tool_call.name,
                "call_id": result.call_id,
                "ok": result.ok,
                "error_code": result.error_code,
                "attempts": result.attempts,
            },
        )

    def wait_for_approval(self, run: Run, tool_call: ToolCallInput) -> None:
        run.status = "waiting_approval"
        self.add_event(run, "approval_requested", tool_call.model_dump())
        self.run_store.save(run)

    def complete(self, run: Run, answer: str) -> None:
        run.status = "completed"
        run.answer = answer
        self._save_finished_run(run)

    def fail(self, run: Run, reason: str) -> None:
        run.status = "failed"
        run.reason = reason
        self._save_finished_run(run)

    def stop_at_limit(self, run: Run, reason: str) -> None:
        run.status = "limit_exceeded"
        run.reason = reason
        self._save_finished_run(run)

    def _save_finished_run(self, run: Run) -> None:
        self.run_store.save(run)
        self.add_event(run, "run_finished", {"status": run.status, "reason": run.reason})
