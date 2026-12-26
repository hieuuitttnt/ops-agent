from typing import Any

from api.schemas.run_schemas import ApprovalRequest, RunResponse, StartRequest
from harness.harness import Harness
from types_schemas.llm import Run


class RunService:
    """Does the work behind each endpoint. It knows the harness, but nothing about HTTP."""

    def __init__(self, harness: Harness):
        self.harness = harness

    def start_run(self, request: StartRequest) -> RunResponse:
        run = self.harness.start(request.objective)
        return self._make_response(run)

    def get_run(self, run_id: str) -> RunResponse:
        run = self.harness.get_run(run_id)
        return self._make_response(run)

    def decide(self, run_id: str, request: ApprovalRequest) -> RunResponse:
        run = self.harness.decide(run_id, request.call_id, request.approved)
        return self._make_response(run)

    def get_events(self, run_id: str) -> list[dict[str, Any]]:
        return self.harness.get_events(run_id)

    def _make_response(self, run: Run) -> RunResponse:
        pending_call = self.harness.pending_call(run)
        return RunResponse(**run.model_dump(), pending_call=pending_call)
