"""First-use costs paid in the background right after start-up, before the owner's first message.

Measured on 2026-11-14 with the model left out (a sandboxed probe through `assistant.handle`):

* the first message after start-up spent about 0.3 s compiling the intent router's patterns (528 of them; later
  messages compile 0-10, so Python's pattern cache holds them);
* the first ordinary conversation turn spent 1.0-1.2 s in language identification loading its model (langid
  decompresses it on first use) before HAYAT could begin to reply.

Both are one-time costs, so a daemon thread pays them as soon as the runtime is up. It never asks a model, never
routes through the assistant (nothing is remembered or acted on) and uses a copy of the router, so the live router's
own state is never touched. If the owner's first message arrives while it is still running, that message simply
finds part of the work done. `HAYAT_DISABLE_WARMUP=1` turns it off; it does not run under pytest.
"""
from __future__ import annotations

import copy
import logging
import os
import threading
import time
from typing import Any

from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)

#: Messages of the kinds people send first: enough to walk the router through its pattern families.
SAMPLES = ("hi", "how are you", "thanks", "what time is it", "what is 17 times 23", "convert 5 miles to km",
           "why is the sky blue", "search the web for the latest news", "open notepad", "remind me at 6 pm",
           "what's the weather tomorrow", "bitcoin price", "read my email", "what can you do", "helo how r u")

#: What the last warm-up measured (seconds per part), for the record and for tests.
LAST: dict[str, float] = {}


def warm_language() -> None:
    from app.languages import warm as warm_languages

    warm_languages()


def warm_router(router: Any, samples: tuple[str, ...] = SAMPLES) -> int:
    """Route sample messages on a copy of the router, model never asked; returns how many were routed."""
    from app.intent.spelling import correct

    twin = copy.copy(router)
    done = 0
    for text in samples:
        try:
            correct(text)
            twin._route(text, None, allow_model=False)
            done += 1
        except Exception:
            log_swallowed(_log, f"warming the router with {text!r}")
    return done


def warm(runtime: Any) -> dict[str, float]:
    timings: dict[str, float] = {}
    for name, work in (("language", warm_language),
                       ("router", lambda: warm_router(runtime.intent_router))):
        started = time.perf_counter()
        try:
            work()
        except Exception:
            log_swallowed(_log, f"warming the {name}")
        timings[name] = round(time.perf_counter() - started, 3)
    LAST.clear()
    LAST.update(timings)
    _log.info("first-use costs paid in the background: %s", timings)
    return timings


def start(runtime: Any) -> threading.Thread | None:
    """Begin the warm-up in a daemon thread; None when it is switched off or under tests."""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("HAYAT_DISABLE_WARMUP", "").strip() == "1":
        return None
    thread = concurrency.thread(target=warm, args=(runtime,), name="ai-warmup", daemon=True, context=concurrency.FRESH)
    thread.start()
    return thread
