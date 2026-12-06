"""Shared limits for public research HTTP operations, including worker threads."""
from contextvars import ContextVar
from threading import Lock
from time import monotonic
from typing import Callable


class RequestLimit(TimeoutError):
    pass


class RequestBudget:
    def __init__(self, seconds: float, limit: int, allowed: Callable[[], bool]) -> None:
        self.deadline = monotonic() + seconds
        self.limit = limit
        self.allowed = allowed
        self.counts: dict[str, int] = {}
        self._lock = Lock()

    def remaining(self, timeout: float) -> float:
        if not self.allowed():
            raise PermissionError("External research requests are disabled.")
        remaining = min(timeout, self.deadline - monotonic())
        if remaining <= 0:
            raise RequestLimit("The research time limit was reached.")
        return remaining

    def reserve(self, kind: str, timeout: float) -> float:
        with self._lock:
            remaining = self.remaining(timeout)
            if sum(self.counts.values()) >= self.limit:
                raise RequestLimit("The research request limit was reached.")
            self.counts[kind] = self.counts.get(kind, 0) + 1
            return remaining


active: ContextVar[RequestBudget | None] = ContextVar("research_request_budget", default=None)


def request_timeout(timeout: float, *, kind: str | None = None) -> float:
    from app.models.streaming import check_cancelled

    check_cancelled()
    budget = active.get()
    if budget is None:
        return timeout
    return budget.reserve(kind, timeout) if kind else budget.remaining(timeout)
