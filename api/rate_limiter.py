import math
import time
from collections import deque
from collections.abc import Callable
from threading import Lock

from fastapi import HTTPException


class RateLimiter:
    """Allows a number of requests in any window of time. All callers share the same limit.

    The API has no login, so there is no reliable way to tell callers apart.
    """

    def __init__(
        self,
        max_requests: int = 20,
        window_seconds: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.clock = clock
        self.accepted_times: deque[float] = deque()
        self.lock = Lock()  # FastAPI calls check() from several threads

    def check(self) -> None:
        """Count this request, or raise a 429 if there were too many. Refused ones do not count."""
        with self.lock:
            now = self.clock()
            while self.accepted_times and now - self.accepted_times[0] >= self.window_seconds:
                self.accepted_times.popleft()
            if len(self.accepted_times) < self.max_requests:
                self.accepted_times.append(now)
                return
            wait = self.accepted_times[0] + self.window_seconds - now
        raise HTTPException(
            status_code=429,
            detail="too many new runs, try again later",
            headers={"Retry-After": str(math.ceil(wait))},
        )
