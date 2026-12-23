"""An explicit, single-principal cohort. No shared registry or response cache."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from math import isfinite
from threading import Event, RLock
from time import perf_counter
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


@dataclass
class Outcome(Generic[T]):
    value: T | None = field(default=None, repr=False)
    error: str | None = None
    start_ms: float = 0
    first_ms: float | None = None
    end_ms: float = 0


@dataclass
class Batch(Generic[T]):
    items: list[Outcome[T]]
    release: str
    release_ms: float
    elapsed_ms: float


class StreamError(Exception):
    """Public status code only. Do not include response bodies or headers."""
    def __init__(self, status: int):
        super().__init__("HTTP error")
        self.status = int(status)


def fanout(count: int, run: Callable[[int, Callable[[], None]], T], *,
           mode="direct", wait_seconds=3.5, parallel=8) -> Batch[T]:
    """run(index, ready) calls ready() at its first meaningful output.

    Make a new call per user, task, model and identical prefix. Results
    follow the input order. Time is measured from batch arrival, in ms.
    """
    if type(count) is not int or not 1 <= count <= 128:
        raise ValueError("batch size must be in 1..128")
    if type(parallel) is not int or not 1 <= parallel <= 32:
        raise ValueError("parallel must be in 1..32")
    if not isfinite(wait_seconds) or not 0 <= wait_seconds <= 120:
        raise ValueError("invalid leader wait")
    if mode not in ("direct", "first", "complete", "serial"):
        raise ValueError("mode must be direct, first, complete or serial")
    if mode == "serial":
        parallel = 1
    opened = Event()
    mutex = RLock()
    started = perf_counter()
    release, when = "", 0.0

    def elapsed():
        return round((perf_counter() - started) * 1000, 3)

    def unlock(reason):
        nonlocal release, when
        with mutex:
            if not opened.is_set():
                release, when = reason, elapsed()
                opened.set()

    def worker(i):
        result = Outcome(start_ms=elapsed())

        def ready():
            with mutex:
                if result.first_ms is None:
                    result.first_ms = elapsed()
                    if i == 0 and mode == "first":
                        unlock("first")

        try:
            result.value = run(i, ready)
        except StreamError as e:
            result.error = "http_" + str(e.status)
        except TimeoutError:
            result.error = "timeout"
        except Exception as e:
            # Never return exception messages: SDKs often include user data.
            result.error = type(e).__name__
        finally:
            result.end_ms = elapsed()
            if i == 0:
                unlock("leader_error" if result.error else "complete")
        return result

    if count == 1 or parallel == 1 or mode == "direct":
        unlock(mode if mode in ("serial", "direct") else "single")
    with ThreadPoolExecutor(max_workers=min(parallel, count)) as pool:
        futures = [pool.submit(worker, 0)]
        if not opened.wait(max(0.0, wait_seconds - (perf_counter() - started))):
            unlock("timeout")
        futures.extend(pool.submit(worker, i) for i in range(1, count))
        items = [f.result() for f in futures]
    return Batch(items, release, when, elapsed())
