from collections.abc import Callable

from types_schemas.llm import Run


class RunTimer:
    """Measures how long a run has been working. Waiting for a human does not count."""

    def __init__(self, run: Run, max_seconds: float, clock: Callable[[], float]):
        self.run = run
        self.max_seconds = max_seconds
        self.clock = clock
        # A run that continues after an approval has already used some seconds.
        # Example: the clock says 4000 and the run used 5 seconds, so we count from 3995.
        self.started_at = clock() - run.active_seconds

    def update(self) -> None:
        self.run.active_seconds = self.clock() - self.started_at

    def is_time_up(self) -> bool:
        self.update()
        return self.run.active_seconds >= self.max_seconds
