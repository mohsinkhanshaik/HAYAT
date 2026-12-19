"""One thread owns Playwright, and every caller borrows it.

`sync_playwright().start()` builds a greenlet-based driver that belongs to the
thread that called it. Touch any object it returned -- a page, a context, even
`page.is_closed()` -- from a different thread and it raises:

    greenlet.error: Cannot switch to a different thread

That is exactly what kept happening here, and it was not one bug. HAYAT runs
tools on the agent thread, narrates from the event thread, draws from the Tk
GUI thread, learns on a background thread, and takes state snapshots from
whichever thread is answering. Whichever of those touched the browser first
owned it, and every other one broke -- including, twice, an ordinary
conversational turn that had nothing to do with browsing and died mid-answer
with a greenlet traceback.

Guarding each call site was the wrong shape of fix: it turns a crash into a
gap, and the next call site added forgets. The problem is not that callers
are careless, it is that a thread-confined resource was being shared between
threads. So it is confined properly: one dedicated thread starts Playwright
and performs every operation on it, and all other threads hand work across
and wait for the result. Exceptions come back to the caller with their
traceback intact, so a real browser failure still looks like a browser
failure -- what disappears is the failure caused purely by which thread asked.

Handing work across must not change what the work is, either (2026-12-12,
`tests/test_browser_host_races.py`). Each action runs in a copy of its
caller's context, so Stop, budgets, the explicit request and the turn's record
go with it, and what one action sets never reaches the next caller. A caller
that stops waiting -- its timeout, or Stop, which it now notices within 50 ms
-- drops an action that has not started, and that action never runs; before,
it ran later anyway, after the owner had been told it failed. An action that
had started cannot be interrupted from here, and the error says it may still
complete.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any, Callable
from app import concurrency

_log = logging.getLogger(__name__)

#: A browser action that has not returned within this long is not going to.
#: Playwright's own timeouts are 30s; this sits above them so a real timeout
#: surfaces as Playwright's clear message rather than as this one.
DEFAULT_TIMEOUT = 180.0

#: How often a waiting caller looks at its Stop events. Short enough that Stop
#: feels immediate, long enough to cost nothing.
_STOP_POLL = 0.05


class HostStopped(RuntimeError):
    """Raised when work is submitted after the host has shut down."""


class _Work:
    """One borrowed call: what to run, in whose context, and what became of it.

    The state decides, under one lock, between the owner thread starting the
    work and its caller giving up on it. Without that, a caller could be told
    "timed out" while its action still sat in the queue -- and the action ran
    later anyway, unseen: a click or a form sent after the owner had been told
    it failed.
    """

    __slots__ = ("fn", "args", "kwargs", "done", "value", "error", "state", "_lock")

    QUEUED, RUNNING, FINISHED, DROPPED = "queued", "running", "finished", "dropped"

    def __init__(self, fn: Callable[..., Any], args: tuple, kwargs: dict) -> None:
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.done = threading.Event()
        self.value: Any = None
        self.error: BaseException | None = None
        self.state = _Work.QUEUED
        self._lock = threading.Lock()

    def claim(self) -> bool:
        """The owner thread takes the work. False: its caller already gave up, so it must not run."""
        with self._lock:
            if self.state != _Work.QUEUED:
                return False
            self.state = _Work.RUNNING
            return True

    def drop(self) -> bool:
        """The caller gives up. True: the work had not started, and now never will."""
        with self._lock:
            if self.state != _Work.QUEUED:
                return False
            self.state = _Work.DROPPED
            return True

    def finish(self) -> None:
        with self._lock:
            if self.state == _Work.RUNNING:
                self.state = _Work.FINISHED
        self.done.set()


class PlaywrightHost:
    """A single thread that owns every Playwright object in this process.

    Lazy: the thread starts on first use, so nothing pays for a browser that
    is never opened. Reentrant: work submitted from the owner thread runs
    inline instead of deadlocking on itself, which matters because the browser
    methods call each other.
    """

    def __init__(self, name: str = "playwright-owner") -> None:
        self._name = name
        self._queue: queue.Queue[_Work | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._stopped = False

    @property
    def owner_thread(self) -> threading.Thread | None:
        return self._thread

    @property
    def on_owner_thread(self) -> bool:
        return self._thread is not None and threading.current_thread() is self._thread

    def _ensure_thread(self) -> None:
        with self._lock:
            if self._stopped:
                raise HostStopped("the browser host has been shut down")
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = concurrency.thread(target=self._serve, name=self._name, daemon=True, context=concurrency.FRESH)
            self._thread.start()

    def _serve(self) -> None:
        while True:
            work = self._queue.get()
            if work is None:
                self._refuse_what_is_left()
                return
            if self._stopped:
                self._refuse(work)
                continue
            if not work.claim():
                # Its caller stopped waiting (a timeout or Stop) before its
                # turn came, and was told the action will not run. Keep that.
                _log.info("a browser action was dropped unrun: its caller had stopped waiting")
                work.done.set()
                continue
            try:
                work.value = work.fn(*work.args, **work.kwargs)
            except BaseException as exc:  # noqa: BLE001 -- relayed to the caller
                work.error = exc
            finally:
                work.finish()

    def _refuse_what_is_left(self) -> None:
        """At shutdown: every action still queued is refused, so no caller waits out its timeout for nothing."""
        while True:
            try:
                work = self._queue.get_nowait()
            except queue.Empty:
                return
            if work is not None:
                self._refuse(work)

    @staticmethod
    def _refuse(work: _Work) -> None:
        if work.claim():
            work.error = HostStopped("the browser host was shut down before this action ran")
            work.finish()

    def run(self, fn: Callable[..., Any], *args: Any, timeout: float = DEFAULT_TIMEOUT,
            **kwargs: Any) -> Any:
        """Run `fn` on the owning thread and return its result here.

        An exception raised over there is re-raised here, unchanged. The
        caller should not be able to tell that the work happened elsewhere --
        that is the whole point. So the work also runs in a copy of the
        caller's context (``concurrency.CALLER``): its Stop events, budgets,
        explicit request and turn record travel with it, and nothing it sets
        reaches the next caller.

        The caller waits at most `timeout` seconds and stops waiting at once
        when one of its Stop events is set. Work that had not started by then
        is dropped and never runs; work that had started cannot be interrupted
        from here, and the error says so.
        """
        if self.on_owner_thread:
            # Already home. Going through the queue would mean waiting for a
            # thread that is busy waiting for us.
            return fn(*args, **kwargs)

        from app.models import streaming  # here, not at the top: the model layer is heavier than this module

        stops = streaming.cancel_events()
        if streaming.cancelled(stops):
            raise streaming.GenerationCancelled("Response cancelled")
        self._ensure_thread()
        work = _Work(concurrency.bind(fn, context=concurrency.CALLER), args, kwargs)
        self._queue.put(work)
        deadline = time.monotonic() + timeout
        while not work.done.wait(max(0.0, min(_STOP_POLL, deadline - time.monotonic()))):
            stopped = streaming.cancelled(stops)
            if not stopped and time.monotonic() < deadline:
                continue
            if work.drop():
                if stopped:
                    raise streaming.GenerationCancelled("Response cancelled")
                raise TimeoutError(
                    f"the browser did not start {getattr(fn, '__name__', 'an action')} within {timeout:.0f}s "
                    "(it was waiting behind another browser action); it was dropped and will not run"
                )
            if work.done.is_set():
                break  # it finished in the same instant: its result is real, so it is returned
            if stopped:
                _log.info("Stop reached a caller whose browser action %s had already started",
                          getattr(fn, "__name__", "an action"))
                raise streaming.GenerationCancelled("Response cancelled")
            raise TimeoutError(
                f"the browser started {getattr(fn, '__name__', 'an action')} but did not finish within "
                f"{timeout:.0f}s; it may still complete in the background"
            )
        if work.error is not None:
            raise work.error
        return work.value

    def confine(self, method: Callable[..., Any]) -> Callable[..., Any]:
        """Wrap a callable so every call runs on the owning thread."""

        def confined(*args: Any, **kwargs: Any) -> Any:
            return self.run(method, *args, **kwargs)

        confined.__name__ = getattr(method, "__name__", "confined")
        confined.__doc__ = getattr(method, "__doc__", None)
        # Kept so the schema generator and anything else reading signatures
        # still sees the real method rather than this wrapper.
        confined.__wrapped__ = method  # type: ignore[attr-defined]
        return confined

    def shutdown(self, timeout: float = 5.0) -> None:
        """Stop the owning thread. Safe to call more than once."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            thread = self._thread
        if thread is not None and thread.is_alive():
            self._queue.put(None)
            thread.join(timeout=timeout)


#: The process-wide owner. Playwright's driver is per-process, so the thread
#: that owns it has to be too -- a second host would recreate the exact bug
#: this module exists to remove.
HOST = PlaywrightHost()
