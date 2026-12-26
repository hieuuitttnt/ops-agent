from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any


def run_with_timeout(function: Callable[[Any], Any], argument: Any, timeout: float) -> Any:
    """Call function(argument). Raise TimeoutError if it takes longer than `timeout` seconds.

    A timeout only means that we stop waiting. The function keeps running in its thread.
    """
    # Do not use "with ThreadPoolExecutor()": it waits for the function even after a timeout.
    thread_pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = thread_pool.submit(function, argument)
        return future.result(timeout=timeout)
    finally:
        thread_pool.shutdown(wait=False)
