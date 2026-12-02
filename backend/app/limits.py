from contextlib import contextmanager
from functools import wraps
from threading import BoundedSemaphore


class BusyError(RuntimeError):
    pass


class CorpusLimitError(ValueError):
    pass


class WorkLimit:
    def __init__(self, slots: int):
        self.slots = BoundedSemaphore(slots)

    @contextmanager
    def reserve(self):
        if not self.slots.acquire(blocking=False):
            raise BusyError("All execution slots are in use. Retry shortly.")
        try:
            yield
        finally:
            self.slots.release()

    def __call__(self, operation):
        @wraps(operation)
        def bounded(*args, **kwargs):
            with self.reserve():
                return operation(*args, **kwargs)
        return bounded


ingest_work = WorkLimit(2)
retrieval_work = WorkLimit(3)
benchmark_work = WorkLimit(1)
