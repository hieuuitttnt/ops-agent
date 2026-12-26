"""The main loop: ask the LLM, run the tools it wants, show it the results, repeat."""

import logging
from collections.abc import Callable

from core_model.llm_client import LLMClient
from executor.executor import Executor
from harness.conversation import find_unanswered_calls
from harness.errors import BadReplyError
from harness.reply_parser import parse_reply
from harness.run_recorder import RunRecorder
from harness.run_timer import RunTimer
from types_schemas.llm import LLMReply, Message, Run

logger = logging.getLogger(__name__)

MAX_BAD_REPLIES = 3  # in a row


class RunLoop:
    def __init__(
        self,
        llm: LLMClient,
        executor: Executor,
        recorder: RunRecorder,
        max_steps: int,
        max_seconds: float,
        clock: Callable[[], float],
    ):
        self.llm = llm
        self.executor = executor
        self.recorder = recorder
        self.max_steps = max_steps
        self.max_seconds = max_seconds
        self.clock = clock

    def advance(self, run: Run) -> None:
        """Work on the run until it is finished or a human must approve something.

        Every step below may change run.status. As soon as it is not "running", we stop.
        """
        timer = RunTimer(run, self.max_seconds, self.clock)
        bad_replies = 0

        while True:
            # Step 1: run the tools the LLM asked for. On the first round there are none.
            self._run_requested_tools(run, timer)
            if run.status != "running":
                return

            # Step 2: stop if the run has used too many steps or too much time.
            self._check_limits(run, timer)
            if run.status != "running":
                return

            # Step 3: ask the LLM what to do next.
            run.steps = run.steps + 1
            try:
                raw_reply = self.llm.complete(run.messages)
            except Exception:
                # Details go to our log only. They could expose internals to the user.
                logger.exception("LLM call failed")
                self.recorder.fail(run, reason="the LLM call failed")
                return
            timer.update()

            # Step 4: check the reply. If it is bad, tell the LLM and ask again.
            try:
                reply = parse_reply(raw_reply, run.messages)
            except BadReplyError as error:
                bad_replies = bad_replies + 1
                self._handle_bad_reply(run, problem=str(error), bad_replies=bad_replies)
                if run.status != "running":
                    return
                continue
            bad_replies = 0

            # Step 5: save the reply. Without tool calls, it is the final answer.
            self._save_reply(run, reply)
            if len(reply.tool_calls) == 0:
                self.recorder.complete(run, answer=reply.text)
                return

    def _run_requested_tools(self, run: Run, timer: RunTimer) -> None:
        for tool_call in find_unanswered_calls(run.messages):
            if timer.is_time_up():
                self.recorder.stop_at_limit(run, reason="time limit reached")
                return

            # Check first, so nobody is asked to approve a call that cannot run anyway.
            error_result = self.executor.check(tool_call)
            if error_result is not None:
                self.recorder.add_tool_result(run, tool_call, error_result)
                continue

            if self.executor.needs_approval(tool_call):
                self.recorder.wait_for_approval(run, tool_call)
                return

            result = self.executor.execute(tool_call)
            self.recorder.add_tool_result(run, tool_call, result)

    def _check_limits(self, run: Run, timer: RunTimer) -> None:
        if run.steps >= self.max_steps:
            self.recorder.stop_at_limit(run, reason="step limit reached")
        elif timer.is_time_up():
            self.recorder.stop_at_limit(run, reason="time limit reached")

    def _handle_bad_reply(self, run: Run, problem: str, bad_replies: int) -> None:
        self.recorder.add_event(run, "llm_malformed", {"problem": problem})
        if bad_replies >= MAX_BAD_REPLIES:
            self.recorder.fail(run, reason=f"the LLM sent {bad_replies} bad replies in a row")
            return

        correction = f"Your last reply was invalid ({problem}). Please reply again."
        self.recorder.add_message(run, Message(role="user", content=correction))

    def _save_reply(self, run: Run, reply: LLMReply) -> None:
        message = Message(role="assistant", content=reply.text, tool_calls=reply.tool_calls)
        self.recorder.add_message(run, message)
        self.recorder.add_event(run, "llm_replied", reply.model_dump())
