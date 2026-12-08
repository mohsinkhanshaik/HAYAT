"""Concurrent work that says which execution context it runs in.

HAYAT keeps the facts about a piece of work in context variables: who asked and for which turn and task, whether the
owner asked for it explicitly (which carries their robots.txt choice), the events that stop it (Stop, a replaced
request, a cancelled task), the research and tool-call budgets with their deadlines, the turn's record of what ran,
and the scope of tools it may call. Python gives a new thread an empty context, and a thread pool runs every job in
its worker's context rather than its submitter's. Work started without that context loses all of it, silently. It
happened three times before this module: parallel parts of a look around a place lost the owner's robots.txt choice
and Stop, and people research read Wikidata, OpenAlex and GitHub outside the research time limit. Each was found and
fixed one site at a time, by someone remembering to copy the context.

So every thread, pool and timer in ``app/`` is started here, and each start names its context:

``CALLER``
    Work done for the caller: a fan-out inside a request, or work the owner asked for that continues after the reply
    (a background search). It runs in a copy of the caller's context, taken when the work is submitted (a pool's
    jobs take the submitter's, never the pool creator's). Everything in it travels: identity, the explicit request,
    Stop's events, budgets and deadlines (shared, lock-protected objects, so the worker's calls count against the
    caller's limits), the turn's record of what ran and the tool scope. Values the worker sets stay in its copy and
    never reach the caller or a later job. One deliberate exception: a worker never writes into the caller's visible
    answer stream. It keeps that stream's cancel event, so Stop still reaches it (see ``on_fork``).
``FRESH``
    A service that serves many requests over time: a watcher, a server, a loop, a warm-up, an evaluation harness. It
    starts with an empty context, exactly as a raw thread does, so it can never act later on the identity or the
    approval of the turn that happened to start it (stale authorization). Work it does for someone binds that
    identity itself (``app.execution.execution_scope``).

``tests/test_execution_context_contract.py`` reads ``app/`` and fails on any thread, timer, thread pool or
``run_in_executor`` that is not started here, and on any start here that does not name its context. It also checks
the behaviour: propagation through threads, pools and nested pools, isolation between concurrent requests and
between jobs on one worker, Stop reaching workers, and services carrying nothing.
"""
from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Literal

CALLER: Literal["caller"] = "caller"
FRESH: Literal["fresh"] = "fresh"
Choice = Literal["caller", "fresh"]

#: Run inside every CALLER copy before the work starts (registered by the modules that own a context variable).
_FORK_HOOKS: list[Callable[[], None]] = []


def on_fork(hook: Callable[[], None]) -> Callable[[], None]:
    """Register ``hook`` to run inside each CALLER copy, before the work, to adjust what a worker inherits.

    It runs in the copy, so what it sets changes only the worker's view. Used by app.models.streaming to keep a
    worker's model calls out of the caller's visible answer while keeping the answer's cancel event."""
    if hook not in _FORK_HOOKS:
        _FORK_HOOKS.append(hook)
    return hook


def _forked() -> None:
    for hook in _FORK_HOOKS:
        hook()


def _capture(context: str) -> contextvars.Context:
    if context == CALLER:
        captured = contextvars.copy_context()
        captured.run(_forked)
        return captured
    if context == FRESH:
        return contextvars.Context()
    raise ValueError(f"context must be CALLER or FRESH, not {context!r}")


def bind(function: Callable[..., Any], *, context: Choice) -> Callable[..., Any]:
    """``function`` made to run in the chosen context, captured now: for a callback that other code runs later.

    Each call runs in its own copy of what was captured, so the callback may run several times, even at once."""
    captured = _capture(context)

    def run(*args: Any, **kwargs: Any) -> Any:
        return captured.copy().run(function, *args, **kwargs)

    run.__name__ = getattr(function, "__name__", "bound")
    run.__wrapped__ = function  # type: ignore[attr-defined]
    return run


def thread(target: Callable[..., Any], *, context: Choice, name: str | None = None, args: tuple | None = (),
           kwargs: dict[str, Any] | None = None, daemon: bool | None = None) -> threading.Thread:
    """A thread, not yet started, whose target runs in the chosen context (CALLER: the context of this call)."""
    captured = _capture(context)
    return threading.Thread(target=captured.run, args=(target, *(args or ())), kwargs=kwargs or {}, name=name,
                            daemon=daemon)


def start_thread(target: Callable[..., Any], *, context: Choice, name: str | None = None, args: tuple | None = (),
                 kwargs: dict[str, Any] | None = None, daemon: bool | None = None) -> threading.Thread:
    """``thread(...)`` started; returns it."""
    worker = thread(target, context=context, name=name, args=args, kwargs=kwargs, daemon=daemon)
    worker.start()
    return worker


def timer(interval: float, function: Callable[..., Any], *, context: Choice, args: tuple | None = (),
          kwargs: dict[str, Any] | None = None, name: str | None = None, daemon: bool | None = None) -> threading.Timer:
    """A ``threading.Timer``, not yet started, whose function runs in the chosen context (captured now)."""
    captured = _capture(context)
    waiting = threading.Timer(interval, captured.run, args=(function, *(args or ())), kwargs=kwargs or {})
    if daemon is not None:  # as threading's own default: inherit from the creating thread
        waiting.daemon = daemon
    if name:
        waiting.name = name
    return waiting


class Pool(ThreadPoolExecutor):
    """A thread pool whose jobs run in the context the pool names.

    CALLER: each job runs in a copy of its submitter's context, taken at submit time; ``map`` submits from the
    calling thread, so each mapped call gets the caller's context too. FRESH: each job runs in an empty context.
    Either way a job never sees what an earlier job on the same worker thread set."""

    def __init__(self, max_workers: int | None = None, *, context: Choice, thread_name_prefix: str = "",
                 **options: Any) -> None:
        _capture(context)  # validates the choice before any thread exists
        super().__init__(max_workers=max_workers, thread_name_prefix=thread_name_prefix, **options)
        self.context = context

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future:
        return super().submit(_capture(self.context).run, fn, *args, **kwargs)
