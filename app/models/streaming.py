"""Opt-in public-answer streaming; partial text never becomes durable memory."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

from app.http_trust import verify_for
from app.concurrency import on_fork
from app.models.base import ModelError, ModelResponse
from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)


class GenerationCancelled(ModelError):
    pass


class PublicTextFilter:
    """Withhold reasoning tags even when a provider splits them across chunks."""

    TAGS = ("<think>", "</think>", "<analysis>", "</analysis>")
    PATTERN = re.compile(r"</?(?:think|analysis)>", re.IGNORECASE)

    def __init__(self):
        self.pending = ""
        self.hidden = 0

    def feed(self, text: str, final=False) -> str:
        self.pending += text
        output = []
        cursor = 0
        # Process spans in one pass. Repeatedly slicing/lowercasing the full
        # remainder made a large provider chunk quadratic in CPU and copies.
        for match in self.PATTERN.finditer(self.pending):
            if not self.hidden:
                output.append(self.pending[cursor:match.start()])
            tag = match.group()
            self.hidden = max(0, self.hidden - 1) if tag.startswith("</") else self.hidden + 1
            cursor = match.end()
        tail = self.pending[cursor:]
        withheld = 0
        if not final:
            for length in range(1, min(len(tail), max(map(len, self.TAGS)) - 1) + 1):
                if any(tag.startswith(tail[-length:].lower()) for tag in self.TAGS):
                    withheld = length
        visible = tail[:-withheld] if withheld else tail
        if not self.hidden:
            output.append(visible)
        self.pending = tail[-withheld:] if withheld else ""
        return "".join(output)


def without_working(text: str) -> str:
    """A whole reply without its private working, for an answer that did not come through the stream."""
    return re.sub(r"(?is)<(think|analysis)>.*?(?:</\1>\s*|$)|</(?:think|analysis)>", "", str(text or ""))


_stream: ContextVar[tuple | None] = ContextVar("hayat_answer_stream", default=None)
#: More events that stop the model calls made inside them, innermost last: the turn's own (set when the owner takes
#: the request back or replaces it, app/turns.py) and the agent task's (its cancel_current(), app/agent/core.py).
_scopes: ContextVar[tuple[threading.Event, ...]] = ContextVar("hayat_cancel_scopes", default=())


def _silent(*_args) -> None:
    return None


@on_fork
def _worker_keeps_stop_but_not_the_visible_answer() -> None:
    """In a worker started for the caller (app.concurrency CALLER): two workers streaming into the caller's answer
    would interleave their text, so a worker's model calls go nowhere visible. The answer's cancel event stays, so
    Stop still ends them."""
    active = _stream.get()
    if active is not None:
        _stream.set((_silent, active[1]))


@contextmanager
def answer_stream(callback, cancel: threading.Event):
    token = _stream.set((callback, cancel))
    try:
        yield
    finally:
        _stream.reset(token)


@contextmanager
def cancel_scope(event: threading.Event | None):
    """Model calls made inside stop when `event` is set, exactly as they do for the answer stream's own event."""
    if event is None:
        yield
        return
    token = _scopes.set((*_scopes.get(), event))
    try:
        yield
    finally:
        _scopes.reset(token)


def cancel_events(cancel: threading.Event | None = None) -> tuple[threading.Event, ...]:
    """Every event that should stop a model call made here, captured now.

    Threads do not inherit context variables, so a watcher on another thread is handed this tuple rather than
    reading the context itself.
    """
    active = _stream.get()
    events: list[threading.Event] = []
    for event in (cancel, active[1] if active else None, *_scopes.get()):
        if event is not None and all(event is not seen for seen in events):
            events.append(event)
    return tuple(events)


def cancelled(events: tuple[threading.Event, ...]) -> bool:
    return any(event.is_set() for event in events)


def check_cancelled(cancel=None):
    if cancelled(cancel_events(cancel)):
        raise GenerationCancelled("Response cancelled")


#: How often a waiting caller looks at its stop events (the browser host's figure, app/tools/browser_host.py).
_STOP_POLL = 0.05


def result_or_stop(future: Future, timeout: float | None = None, *,
                   events: tuple[threading.Event, ...] | None = None) -> Any:
    """``future.result(timeout)``, except that Stop ends the wait at once.

    ``events`` are the caller's stop events, ``cancel_events()`` captured now unless given. They are looked at every
    0.05 s. When one is set, the future is cancelled if it has not started and GenerationCancelled is raised here. Work
    that has started cannot be interrupted from here: a CALLER worker (app.concurrency) carries the same events, and its
    model calls and page fetches end at their next check.

    ``future.result(timeout)`` alone waited out its whole limit after Stop: 25 s in a camera check or a deep look, 15 s
    in a look around a place, and with no limit at all when choosing which camera to show (2026-12-13). A future that is
    done is answered, even when Stop came in the same instant; time running out raises TimeoutError, as
    ``future.result`` does.
    """
    stops = cancel_events() if events is None else events
    deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
    while True:
        if future.done():
            return future.result()
        if cancelled(stops):
            future.cancel()
            raise GenerationCancelled("Response cancelled")
        left = None if deadline is None else deadline - time.monotonic()
        if left is not None and left <= 0:
            raise FutureTimeout()
        try:
            return future.result(timeout=_STOP_POLL if left is None else min(_STOP_POLL, left))
        except FutureTimeout:
            continue


#: httpx.post as httpx ships it. A replaced one is a test's stand-in, and is called as it is.
_GENUINE_POST = httpx.post


def post_cancellable(url: str, *, payload: dict, timeout, headers: dict | None = None):
    """POST a generation request and return the response, stopping the moment a cancel event is set.

    httpx.post waits for the server to finish: a plan the brain was writing ran on for ~20 s after the owner
    pressed Stop (red-team audit 2026-11-22, A37: 23.4 s to stop). With a cancel event in scope the request goes
    through a client that a watcher closes on cancel. That ends the wait at once and, because Ollama stops
    generating when its client disconnects, frees the GPU for the next request too. Without one, nothing changes.
    """
    events = cancel_events()
    extra = {"headers": headers} if headers else {}
    if not events or httpx.post is not _GENUINE_POST:
        if cancelled(events):
            raise GenerationCancelled("Response cancelled")
        return httpx.post(url, json=payload, timeout=timeout, trust_env=False, verify=verify_for(url), **extra)
    if cancelled(events):
        raise GenerationCancelled("Response cancelled")
    finished = threading.Event()
    with httpx.Client(timeout=timeout, trust_env=False, verify=verify_for(url)) as client:

        def watch() -> None:
            while not finished.wait(.05):
                if cancelled(events):
                    try:
                        client.close()
                    except Exception:
                        log_swallowed(_log, "closing a cancelled model request")
                    return

        monitor = concurrency.thread(target=watch, name="hayat-model-cancel", daemon=True, context=concurrency.FRESH)
        monitor.start()
        try:
            response = client.post(url, json=payload, **extra)
        except Exception as exc:
            if cancelled(events):
                raise GenerationCancelled("Response cancelled") from exc
            raise
        finally:
            finished.set()
            monitor.join(timeout=.2)
    if cancelled(events):
        raise GenerationCancelled("Response cancelled")
    return response


@contextmanager
def private_answer_stream(cancel=None):
    """Keep internal critic/revision text out of public streaming callbacks."""
    active = _stream.get()
    event = cancel if cancel is not None else active[1] if active else None
    token = _stream.set((lambda *_: None, event) if event is not None else None)
    try:
        yield
    finally:
        _stream.reset(token)


def generate_answer(provider, messages, *, stream: bool = True, **kwargs):
    """One model answer within the provider's window; streamed to the active listener unless ``stream`` is False
    (a reply that stopped at a calculation is redone unstreamed, so its call can run: app/models/computing.py)."""
    check_cancelled()
    if kwargs.get('response_schema') is None:
        kwargs.pop('response_schema', None)
    from app.context_budget import fit_model_messages, message_tokens, required_message_indices
    from app.models.base import model_context_limit
    window = model_context_limit(provider)
    if window is not None:
        headroom = min(1024, window // 4)
        output = int(kwargs.get('max_tokens') or min(4096, window // 4))
        essential = sum(message_tokens(messages[i]) for i in required_message_indices(messages))
        # Reserve what the real instructions/request need before giving the
        # remainder to the answer. Never resize a provider or cut the request.
        minimum_output = min(output, 256)
        if essential + minimum_output + 128 <= window:
            # The default 1k headroom is an estimate, not an instruction. A
            # small declared window can need a smaller margin to carry the
            # actual instructions intact, still reserving at least 128.
            headroom = min(headroom, window - essential - minimum_output)
        available = window - headroom - essential
        if available >= min(output, 256):
            output = min(output, available)
        # The conversation itself before the answer's full allowance. Given everything the required messages left,
        # the reply took ~3,000 tokens of an 8,192-token window (the app's default) and the prompt kept only its
        # required part: the owner's own facts from ten turns back were dropped, and "who is my manager?" was
        # answered with the owner's name (live stress test, 2026-11-15). The prompt keeps what it offers while the
        # reply still has a working floor; a long answer that needs more continues in a follow-up call.
        offered = sum(message_tokens(item) for item in messages)
        floor = min(output, 1536)
        if offered + floor + headroom <= window:
            output = min(output, window - headroom - offered)
        elif available > floor:
            output = min(output, max(floor, available - 2048))
        messages = fit_model_messages(messages, window - output - headroom)
        kwargs['max_tokens'] = output
    active = _stream.get()
    check_cancelled()
    if (stream and active and kwargs.get('response_schema') is None
            and callable(getattr(provider, "generate_stream", None))):
        callback, cancel = active
        callback("start", f"{provider.name}/{getattr(provider, 'model', '')}")
        result = provider.generate_stream(messages, on_chunk=lambda text: callback("delta", text),
                                          cancel=cancel, **kwargs)
    else:
        result = provider.generate(messages, **kwargs)
    check_cancelled()
    return result


#: A reply is looked at every so many characters while it is written, and ended when at least this many of them only say again what stood before.
LOOK_EVERY, SAID_AGAIN = 1500, 1200


def says_it_again(text: str) -> bool:
    """Whether a reply has gone round in a circle for so long that the text guard (app/repetition.py) cuts it whatever comes next.

    Without this it went on to its last word part: up to 4,096 of them, nearly two minutes, for a text that is thrown away."""
    from app.repetition import without_runaway

    return len(text) - len(without_runaway(text)) >= SAID_AGAIN


def stream_local(provider, payload, *, compatible=False, on_chunk, cancel=None):
    """Consume a local stream after enforcing the request boundary.

    Where functions were offered with the request, a call to one comes back in the response's ``tool_calls``; a call nobody
    offered is still an error."""
    from app.policy.cost import require_local_endpoint
    require_local_endpoint(provider.base_url)
    # Captured here: the watcher below runs on its own thread, which cannot see this one's context.
    events = cancel_events(cancel)
    if cancelled(events):
        raise GenerationCancelled("Response cancelled")
    endpoint = provider.base_url + ("/chat/completions" if compatible else "/api/chat")
    payload = dict(payload, stream=True)
    headers = provider.headers if compatible else {}
    content = []
    called: list[dict[str, Any]] = []
    public = PublicTextFilter()
    done = False
    final = {}
    size = looked = 0
    circling = False
    stop_monitor = threading.Event()
    try:
        with httpx.stream("POST", endpoint, json=payload, headers=headers, timeout=provider.timeout, trust_env=False, verify=verify_for(endpoint)) as response:
            response.raise_for_status()

            def watch_cancel():
                while not stop_monitor.wait(.1):
                    if cancelled(events):
                        try:
                            response.close()
                        except Exception:
                            log_swallowed(_log, "closing a cancelled model stream")
                        return

            monitor = concurrency.thread(target=watch_cancel, name="hayat-stream-cancel", daemon=True, context=concurrency.FRESH)
            monitor.start()
            try:
                for line in response.iter_lines():
                    if cancelled(events):
                        raise GenerationCancelled("Response cancelled")
                    if not line:
                        continue
                    if compatible:
                        if not line.startswith("data:"):
                            continue
                        line = line[5:].strip()
                        if line == "[DONE]":
                            done = True
                            break
                    packet = json.loads(line)
                    if packet.get("error"):
                        raise ModelError("Local provider reported a generation error")
                    if compatible:
                        choices = packet.get("choices") or []
                        choice = choices[0] if choices else {}
                        delta = choice.get("delta") or {}
                        text = delta.get("content") or ""
                        if delta.get("tool_calls"):
                            raise ModelError("Unexpected tool proposal in conversation stream")
                        if choice.get("finish_reason"):
                            final["finish_reason"] = choice["finish_reason"]
                        if packet.get("usage"):
                            final["usage"] = packet["usage"]
                    else:
                        message = packet.get("message") or {}
                        text = message.get("content") or ""
                        if message.get("tool_calls"):
                            if not payload.get("tools"):
                                raise ModelError("Unexpected tool proposal in conversation stream")
                            called.extend(message["tool_calls"])
                        final = packet
                        done = bool(packet.get("done"))
                    if packet.get("model"):
                        final["model"] = packet["model"]
                    size += len(text)
                    if size > 1_000_000:
                        raise ModelError("Stream exceeded the bounded response size")
                    visible = public.feed(text)
                    if visible:
                        content.append(visible)
                        on_chunk(visible)
                    if size - looked >= LOOK_EVERY:
                        looked = size
                        circling = says_it_again("".join(content))
                    if done or circling:
                        break
            finally:
                stop_monitor.set()
                monitor.join(timeout=.2)
    except GenerationCancelled:
        raise
    except (httpx.HTTPError, ValueError, OSError) as exc:
        if cancelled(events):
            raise GenerationCancelled("Response cancelled") from exc
        raise ModelError("Local response stream failed", provider=provider.name, endpoint=endpoint) from exc
    finally:
        stop_monitor.set()
    if cancelled(events):
        raise GenerationCancelled("Response cancelled")
    if not (done or circling):
        raise ModelError("Local response stream ended before completion")
    tail = public.feed("", final=True)
    if tail:
        content.append(tail)
        on_chunk(tail)
    if circling and not done:
        _log.info("a reply that went round in a circle was ended after %d characters", size)      # leaving the stream ends the writing on the server too
    elif not compatible:
        from app.models.local import _note_generation

        # The server's own token count and timing, for the Mind window, and whether it had to load the model first.
        _note_generation(final, payload["model"], provider.base_url)
    return ModelResponse("".join(content), final.get("model", payload["model"]), provider.name, tool_calls=called,
        usage=final.get("usage", {}) if compatible else {
            "prompt_tokens": final.get("prompt_eval_count"), "completion_tokens": final.get("eval_count")},
        finish_reason=str(final.get("finish_reason" if compatible else "done_reason") or "stop"))
