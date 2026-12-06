"""Say so, in words, when the language model cannot answer at all.

The red-team audit (2026-11-22, A38) pointed every model endpoint at a closed port. The turn raised
"ModelError: All bounded model fallbacks failed: hayat:latest: ModelError: Ollama request failed: [WinError 10061]"
out of AssistantService.handle, so the voice loop, the phone and the API got an exception where an answer belonged,
and only the desktop window and the console knew how to explain one.

A turn that fails because the model service is not running, does not respond, has no model, cannot load it, or
reports a server error is now answered with what happened and what to do, on every client. The failure is still
recorded (app/failures.py) and "can you fix it?" still finds it. Anything else that goes wrong still raises: a bug
must stay visible as one.
"""
from __future__ import annotations

import re
from typing import Iterator
from urllib.parse import urlsplit

from app.models.base import ModelError

#: The service is not listening: WinError 10061, a refused connection, or a recovery that could not bring it back.
_NOT_RUNNING = re.compile(r"(?i)10061|actively refused|connection refused|connecterror|all connection attempts "
                          r"failed|not running and could not be brought back")
_TIMEOUT = re.compile(r"(?i)\btimed out\b|timeout")
_NOT_INSTALLED = re.compile(r"(?i)no installed models|has no configured or discoverable model|no (?:local|compatible) "
                            r"model is available|answered 404|model ['\"][^'\"]+['\"] not found")
_NO_ROOM = re.compile(r"(?i)insufficient resources|not enough (?:free )?memory|out of memory|requires more system memory")
_SERVER_ERROR = re.compile(r"(?i)answered 5\d\d")


def _chain(exc: BaseException | None) -> Iterator[BaseException]:
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen and len(seen) < 8:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def outage(exc: BaseException) -> dict[str, str] | None:
    """What kind of model outage `exc` is -- {"kind", "where", "detail"} -- or None when it is not one."""
    from app.models.streaming import GenerationCancelled

    chain = list(_chain(exc))
    if not any(isinstance(item, ModelError) for item in chain) or any(isinstance(item, GenerationCancelled)
                                                                       for item in chain):
        return None
    text = " ".join(f"{type(item).__name__}: {item}" for item in chain)
    if _NO_ROOM.search(text):
        kind = "no_room"
    elif _NOT_RUNNING.search(text):
        kind = "not_running"
    elif _NOT_INSTALLED.search(text):
        kind = "not_installed"
    elif _TIMEOUT.search(text):
        kind = "not_responding"
    elif _SERVER_ERROR.search(text):
        kind = "server_error"
    else:
        return None
    endpoint = next((str(item.endpoint) for item in chain if isinstance(item, ModelError)
                     and getattr(item, "endpoint", None)), "")
    where = urlsplit(endpoint).netloc if "://" in endpoint else ""
    return {"kind": kind, "where": where, "detail": str(exc)[:300],
            "restart_failed": "yes" if "could not be brought back" in text else ""}


def outage_reply(exc: BaseException) -> str | None:
    """The answer to give instead of raising, or None when `exc` is not a model outage."""
    found = outage(exc)
    if found is None:
        return None
    at = f" at {found['where']}" if found["where"] else ""
    health = "open Health (/doctor in the console)"
    if found["kind"] == "not_running":
        tried = ", and restarting it didn't work" if found["restart_failed"] else ""
        return (f"I can't answer right now: my language model isn't running (the local model service{at} refused "
                f"the connection{tried}). Memory, files and tools still work. Try again in a minute, or {health} to "
                "see why it stopped.")
    if found["kind"] == "not_responding":
        return (f"I can't answer right now: my language model didn't respond in time{at}. It may still be loading "
                "or busy with something else; try again in a minute.")
    if found["kind"] == "not_installed":
        return (f"I can't answer right now: the language model I answer with isn't installed{at}. "
                f"To set it up again, {health}.")
    if found["kind"] == "no_room":
        return ("I can't answer right now: my language model can't be loaded, because the computer doesn't have "
                "enough free memory at the moment. Closing other programs, or trying again in a minute, usually "
                "fixes it.")
    return (f"I can't answer right now: my language model service reported an error{at}. Try again in a minute; "
            f"if it keeps happening, {health}.")
