"""Keep the unchanging start of HAYAT's conversation prompt ready in the model server, so a reply starts sooner.

Measured 2026-11-12 (HAYAT's brain, Qwen3.6-35B-A3B, on this laptop): every reply re-read its whole 3,700-4,300 token
prompt, 5-6 s before the first word, although about 2,400 tokens at its start (identity, rules, capability list) are
the same on every turn. The brain is a hybrid model with recurrent layers, and llama.cpp can resume such a model only
from a saved checkpoint. It saves checkpoints near the *end* of each prompt (about 509 tokens before it and at its
last token), so after any turn none sat inside the shared start, and the next turn read everything again.

Priming sends the shared start once, padded by one batch (480 words at Ollama's default 512-token batch; the padding
follows the model's ``num_batch``, read from the server), so a checkpoint lands right at its end. Later turns
keep that checkpoint (only checkpoints past the point where two prompts differ are erased) and read only their own
part: 2,392 tokens reused and 2.0 s of reading instead of 0 and 5.1 s. A request with a different start (a review, a
background job) erases it, so priming runs again after the brain has been idle for a second, never during a request.

Reading ahead has its time (2026-12-28). In the owner's session of 26 December the server spent 41 minutes reading ahead beside
70 minutes of answers: after every small job of the background learner all through the night, and between the steps of a
running task, whose own prompt that pushed out, so the next step read 12,000 to 21,000 tokens again. Now it reads ahead only
while HAYAT is in use (a message or its window in the last ten minutes) and nothing is being worked on; ``wake`` does what was
put off as soon as somebody comes back to the window.

Reading ahead needs a second of quiet, and one request after the other never leaves it: in the exam, and for somebody who writes on at
once, every message read all of its 6,000 tokens again, 20 seconds, for 5 to 10 seconds of writing (measured 2026-12-29). So the first
request after the brain was loaded has the shared start read by itself (`ready`). That is the same reading in two parts, and from then on
a checkpoint lies where the start ends. Another prompt in between does not take it away: the server puts what it had read into ordinary
memory (``LLAMA_ARG_CACHE_RAM``) and takes it out again.

Since 2026-12-21 the conversation is kept read too. The prompt puts it before everything that belongs to one message
alone, and after each reply `follow` has the server read it, that reply included, while the owner reads the reply: at
the owner's Deep setting a turn read 2,500 to 7,000 tokens again, 5 to 15 seconds before the first word. Where the
server can show the prompt it would make (Ollama's render-only switch), the exact text up to the point where the next
message's own notes begin is sent as it is, so the checkpoint lands there without any padding; the padded chat request
stays for servers that cannot.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.http_trust import verify_for
from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)

IDLE_SECONDS = 1.0
#: Reading ahead is worth the server's time for this long after the last message or the last look at HAYAT's window.
IN_USE_SECONDS = 600.0
#: Ollama's own batch size, used when the model's package sets none (or the server cannot say).
DEFAULT_BATCH = 512


def padding_words(batch: int) -> int:
    """Filler after the shared start, so the checkpoint the server saves one batch before a prompt's end lands just
    inside the shared start. The distance is the batch: 512 tokens at Ollama's default, 1,024 with ``num_batch 1024``
    (measured 2026-12-05 on Ollama 0.40.21, where every checkpoint sat exactly ``-ub`` tokens before its prompt's end).
    480 at 512 was measured on Ollama 0.35 and 0.40 (520 put it 21 tokens past the start on 0.35)."""
    return max(16, int(batch) - 32)


PADDING_WORDS = padding_words(DEFAULT_BATCH)
_NUM_BATCH = re.compile(r"(?m)^\s*num_batch\s+(\d+)\s*$")


def _show_batch(base_url: str, model: str) -> int | None:
    """The batch size the server loads ``model`` with: its package's ``num_batch``, or None for the default."""
    import httpx

    from app.policy.cost import require_local_endpoint

    require_local_endpoint(base_url)
    response = httpx.post(f"{base_url}/api/show", json={"model": model}, timeout=10, trust_env=False, verify=verify_for(base_url))
    response.raise_for_status()
    found = _NUM_BATCH.search(str(response.json().get("parameters") or ""))
    return int(found.group(1)) if found else None


def _rendered(base_url: str, payload: dict[str, Any]) -> str | None:
    """The prompt text the server makes of a chat request, without running the model; None when it cannot say."""
    import httpx

    from app.policy.cost import require_local_endpoint

    require_local_endpoint(base_url)
    response = httpx.post(f"{base_url}/api/chat", json={**payload, "_debug_render_only": True}, timeout=30,
                          trust_env=False, verify=verify_for(base_url))
    if response.status_code >= 400:
        return None
    text = ((response.json() or {}).get("_debug_info") or {}).get("rendered_template")
    return text if isinstance(text, str) and text else None


#: The rules every conversation turn follows (app/agent/conversation.py), word for word the same on each turn.
STANDING_MARK = "How to answer every message:"
#: The runtime state that stays the same from message to message, after the rules.
STATE_MARK = "Authoritative runtime state (SYSTEM_STATE)"
#: What only this message needs (its subject rules, a length hint, the clock): the first part that changes. It follows
#: the conversation so far.
TURN_MARK = "For this turn:"


def enabled() -> bool:
    return os.environ.get("HAYAT_PROMPT_PRIMING", "1") != "0"


def conversation_start(messages: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The shared start of a conversation prompt -- the identity, the capability list when it is sent on its own, and
    the standing rules -- or None for any other prompt.

    The standing rules belong to it since 2026-11-15: left after the start, their ~800 tokens were read again on most
    turns (2,453 tokens reused and 6.4 s of reading for a one-word answer, live stress test)."""
    def system(index: int, mark: str) -> bool:
        return (len(messages) > index and messages[index].get("role") == "system"
                and str(messages[index].get("content", "")).startswith(mark))

    if not system(0, "You are "):
        return None
    standing = 2 if system(1, "What you can do on this machine") else 1
    if system(standing, STANDING_MARK) and (system(standing + 1, STATE_MARK) or system(standing + 1, TURN_MARK)):
        return [{"role": "system", "content": message["content"]} for message in messages[:standing + 1]]
    return None


@dataclass
class _State:
    start: list[dict[str, Any]] | None = None
    options: dict[str, Any] = field(default_factory=dict)
    keep_alive: Any = None
    think: Any = False
    #: The functions offered with the conversation: the server puts them in front of everything else.
    tools: list[dict[str, Any]] | None = None
    primed: bool = False
    #: The start was read by itself since the brain was loaded. Unlike ``primed`` it stays when another prompt comes between.
    alone: bool = False
    #: What the next message's prompt will begin with (the start and the conversation so far), and whether it is read.
    follow: Callable[[], list[dict[str, Any]]] | None = None
    followed: bool = False
    in_flight: int = 0
    #: Bumped by every request that erases the checkpoints; a priming that overlapped one does not count.
    epoch: int = 0
    timer: threading.Timer | None = None


class PromptPrimer:
    def __init__(self, poster=None, batch_reader=None, renderer=None, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        #: When HAYAT was last used: a message, or somebody at its window.
        self._used = clock()
        #: Set by the runtime: whether something is being worked on right now (app/nervous_system.py BODY.focused).
        self.busy: Callable[[], bool] = lambda: False
        #: How often reading ahead was put off, for the status.
        self.put_off = 0
        self._states: dict[tuple[str, str], _State] = {}
        self._poster = poster
        #: How the model's batch size is found: the server's /api/show when HAYAT talks to the real server; a test
        #: that fakes the server's replies (``poster``) keeps Ollama's default unless it gives a reader too.
        self._batch_reader = batch_reader if batch_reader is not None else (_show_batch if poster is None else None)
        self._batches: dict[tuple[str, str], int] = {}
        #: How the server's own prompt text is had; a test that fakes the server keeps the padded request.
        self._renderer = renderer if renderer is not None else (_rendered if poster is None else None)
        #: The server and model that read the latest conversation prompt, until `follow` has asked for it.
        self._answered: tuple[str, str] | None = None
        self.primes = 0
        self.follows = 0

    def batch(self, base_url: str, model: str) -> int:
        """The model's batch size, asked once per server and model (Ollama's default if it cannot be read)."""
        key = (base_url, model)
        if key not in self._batches:
            found = None
            if self._batch_reader is not None:
                try:
                    found = self._batch_reader(base_url, model)
                except Exception:
                    log_swallowed(_log, "reading the brain's batch size for prompt priming")
            self._batches[key] = int(found) if found else DEFAULT_BATCH
        return self._batches[key]

    def _state(self, key: tuple[str, str]) -> _State:
        return self._states.setdefault(key, _State())

    def before(self, base_url: str, payload: dict[str, Any]) -> None:
        """A request is about to start: note whether it keeps the shared start in the server's cache."""
        key = (base_url, str(payload.get("model") or ""))
        start = conversation_start(payload.get("messages") or [])
        with self._lock:
            state = self._state(key)
            state.in_flight += 1
            if state.timer is not None:
                state.timer.cancel()
                state.timer = None
            if start is not None:
                self._used = self._clock()
                tools = payload.get("tools") or None
                if state.start != start or state.tools != tools:
                    state.primed = state.alone = False  # a new shared start (the abilities, rules or functions changed): prime it once
                state.start, state.tools = start, tools
                state.options = {"num_ctx": (payload.get("options") or {}).get("num_ctx")}
                state.keep_alive = payload.get("keep_alive")
                state.think = payload.get("think", False)
                state.follow, state.followed = None, False  # the conversation goes on: the next reply says how far
                self._answered = key
            else:
                state.primed = state.followed = False  # another prompt start erases every checkpoint past its first token
                state.epoch += 1

    def ready(self, base_url: str, payload: dict[str, Any], cancel: Any = None) -> bool:
        """Between `before` and the request: have the shared start read by itself when that was not done since the brain was loaded. Once, whatever comes of it;
        the request reads what is missing. It can be stopped like the request itself."""
        from app.models.streaming import check_cancelled

        key = (base_url, str(payload.get("model") or ""))
        start = conversation_start(payload.get("messages") or [])
        if start is None or not enabled():
            return False
        with self._lock:
            state = self._state(key)
            if state.primed or state.alone or state.start != start:
                return False
            state.alone, epoch, body = True, state.epoch, self._asking(key, state)
        done, read, closes = threading.Event(), [False], []

        def reading() -> None:
            try:
                read[0] = self._read(base_url, key, body, start, closes)
            except Exception:
                log_swallowed(_log, "reading the start of the prompt before the first request")
            finally:
                done.set()

        concurrency.thread(reading, context=concurrency.CALLER, name="prompt-start", daemon=True).start()
        try:
            while not done.wait(0.05):
                check_cancelled(cancel)
        except BaseException:
            for close in closes:
                close()
            raise
        with self._lock:
            state = self._state(key)
            if read[0] and state.epoch == epoch and state.start == start:
                state.primed = True
                self.primes += 1
        return read[0]

    @staticmethod
    def _asking(key: tuple[str, str], state: _State) -> dict[str, Any]:
        """What a request says that only reads: one word is written, and thrown away."""
        return {"model": key[1], "stream": False, "think": state.think, "keep_alive": state.keep_alive,
                "options": {**{k: v for k, v in state.options.items() if v is not None}, "num_predict": 1, "temperature": 0},
                **({"tools": state.tools} if state.tools else {})}

    def after(self, base_url: str, payload: dict[str, Any]) -> None:
        key = (base_url, str(payload.get("model") or ""))
        with self._lock:
            state = self._state(key)
            state.in_flight = max(0, state.in_flight - 1)
            self._schedule(base_url, key, state)

    def follow(self, build: Callable[[], list[dict[str, Any]]]) -> bool:
        """Have the server that answered last read the conversation as far as it goes, once the brain is idle.

        ``build`` gives what the next message's prompt will begin with; it is asked when the reading starts, so what
        was added to the conversation meanwhile is in it. False when no local server read this conversation (the reply
        came from somewhere else): there is nothing to keep ready then."""
        with self._lock:
            key, self._answered = self._answered, None
            if key is None:
                return False
            state = self._state(key)
            state.follow, state.followed = build, False
            self._schedule(key[0], key, state)
        return True

    def wake(self) -> int:
        """Somebody is at HAYAT's window: read now what was put off. How many models something is read for."""
        with self._lock:
            self._used = self._clock()
            for key, state in self._states.items():
                self._schedule(key[0], key, state)
            return sum(state.timer is not None for state in self._states.values())

    def _in_use(self) -> bool:
        return self._clock() - self._used < IN_USE_SECONDS

    def reloaded(self, base_url: str, model: str) -> None:
        """The server loaded the model anew (after a rest, or a restart): what it had read before is gone."""
        key = (base_url, model)
        with self._lock:
            state = self._states.get(key)
            if state is not None:
                state.primed = state.followed = state.alone = False
                self._schedule(base_url, key, state)

    def _schedule(self, base_url: str, key: tuple[str, str], state: _State) -> None:
        """Read what is not read yet after a second without a request (called with the lock held)."""
        waiting = not state.primed or (state.follow is not None and not state.followed)
        if state.start is None or state.in_flight or not waiting or not enabled():
            return
        if not self._in_use():
            self.put_off += 1
            return                              # nobody is there: wake() reads it when somebody is back
        if state.timer is not None:
            state.timer.cancel()
        state.timer = concurrency.timer(IDLE_SECONDS, self._prime, args=(base_url, key), context=concurrency.FRESH)
        state.timer.daemon = True
        state.timer.start()

    def _prime(self, base_url: str, key: tuple[str, str]) -> None:
        """Read the shared start, then the conversation so far, whichever is not read yet; stop when a request comes."""
        while True:
            busy = self._is_busy()
            with self._lock:
                state = self._state(key)
                if state.in_flight or state.start is None:
                    return
                if busy:
                    # A task between two of its steps: its next request needs what the server holds now.
                    state.timer = None
                    self.put_off += 1
                    self._schedule(base_url, key, state)
                    return
                build = None
                if state.primed:
                    if state.follow is None or state.followed:
                        return
                    build = state.follow
                state.in_flight += 1
                epoch, start, payload = state.epoch, state.start, self._asking(key, state)
            ok = False
            try:
                messages = start if build is None else build()
                ok = bool(messages) and self._read(base_url, key, payload, messages)
            except Exception:
                log_swallowed(_log, "keeping the conversation prompt ready in the model server")
            finally:
                with self._lock:
                    state = self._state(key)
                    state.in_flight = max(0, state.in_flight - 1)
                    # Counts only if nothing else ran meanwhile (that request would have reset it).
                    undisturbed = state.epoch == epoch
                    if build is not None:
                        if state.follow is build and undisturbed:
                            state.followed = True          # read, or not readable: not tried again until something changes
                            self.follows += int(ok)
                    elif ok and undisturbed and state.start == start:
                        state.primed = state.alone = True
                        self.primes += 1
            if not ok:
                return

    def _read(self, base_url: str, key: tuple[str, str], payload: dict[str, Any], messages: list[dict[str, Any]], closes: list | None = None) -> bool:
        """Have the server read ``messages`` and keep a checkpoint where they end. ``closes`` gets what ends the reading early."""
        post = self._poster
        if post is None:
            import httpx

            from app.policy.cost import require_local_endpoint

            require_local_endpoint(base_url)
            if closes is None:
                post = lambda url, body: httpx.post(url, json=body, timeout=120, trust_env=False, verify=verify_for(url))  # noqa: E731
            else:
                client = httpx.Client(timeout=120, trust_env=False, verify=verify_for(base_url))
                closes.append(client.close)
                post = lambda url, body: client.post(url, json=body)  # noqa: E731
        text = ""
        if self._renderer is not None:
            try:
                # The exact text any next prompt begins with, whether notes of HAYAT's follow (the next message) or a
                # message of the owner's (the reading after that). The server keeps a checkpoint a few tokens before
                # a prompt's end; past that point the two differ, and a checkpoint there would serve only one of them.
                text = os.path.commonprefix([self._renderer(base_url, {
                    **payload, "messages": [*messages, {"role": role, "content": TURN_MARK}]}) or ""
                    for role in ("system", "user")])
            except Exception:
                log_swallowed(_log, "reading how the model server lays a prompt out")
        if text:
            body = {name: value for name, value in payload.items() if name not in {"think", "tools"}}
            response = post(f"{base_url}/api/generate", {**body, "raw": True, "prompt": text})
        else:
            padding = padding_words(self.batch(base_url, key[1]))
            response = post(f"{base_url}/api/chat", {**payload, "messages": [
                *messages, {"role": "system", "content": TURN_MARK},
                {"role": "user", "content": " ".join(["ok"] * padding)}]})
        return int(getattr(response, "status_code", 200) or 200) < 400

    def _is_busy(self) -> bool:
        try:
            return bool(self.busy())
        except Exception:
            log_swallowed(_log, "asking whether a task is running before reading ahead")
            return False

    def prime_start(self, base_url: str, model: str, start: list[dict[str, Any]], *, num_ctx: int | None = None,
                    keep_alive: Any = None, tools: list[dict[str, Any]] | None = None) -> bool:
        """Prime a conversation start before any conversation request has shown it (start-up, once the brain loads).

        The server's cache starts empty, so without this the first reply read its whole prompt. Skipped while a request
        is running, when priming is off, or when this start is already primed; True when the server took it."""
        start = [{"role": str(item.get("role")), "content": str(item.get("content", ""))} for item in start]
        if not enabled() or conversation_start(start + [{"role": "system", "content": TURN_MARK}]) != start:
            return False
        key = (base_url, model)
        with self._lock:
            state = self._state(key)
            if state.in_flight or (state.primed and state.start == start and state.tools == (tools or None)):
                return False
            state.primed = False
            self._used = self._clock()
            state.start, state.tools = start, tools or None
            state.options = {"num_ctx": num_ctx}
            state.keep_alive = keep_alive
        self._prime(base_url, key)
        with self._lock:
            return self._state(key).primed

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {f"{url} {model}": {"primed": state.primed, "known_start": state.start is not None,
                                       "conversation_read": state.followed}
                    for (url, model), state in self._states.items()}


PRIMER = PromptPrimer()
