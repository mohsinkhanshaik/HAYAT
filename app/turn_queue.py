"""Requests that arrive while HAYAT is answering wait their turn; only a cancel or a correction replaces one.

Every request used to replace whatever was still being answered: AssistantService called
TurnLog.supersede_active() on every arrival. Two questions sent together -- one spoken while another was typed, or
several from the phone -- got one answer, and the replaced work went on running on the model to the end for nothing
(red-team audit 2026-11-22: A36 sent four multiplications together and three came back empty; A42 lost the spoken
question of a spoken-and-typed pair).

Now every request is answered, one at a time, in the order it arrived. A message that takes back or corrects what is
in progress replaces it instead of waiting behind it:

* a cancel -- "never mind", "cancel that", "stop", "forget it", "scratch that" -- takes back everything still being
  answered or waiting (and "never mind, what time is it?" then asks the rest);
* a correction -- "actually ...", "no, I meant ...", "sorry, I meant ...", "*19" -- takes back the latest request.

Taking a turn back sets its cancel event (app/turns.py), which stops its model calls within a fraction of a second
(app/models/streaming.py) instead of letting them finish an answer nobody will see.

One at a time is not caution for its own sake. There is one brain on one GPU, so two answers at once take as long as
two in a row; and a turn writes the session as it goes (the last request and intent, modes, standing instructions,
the topic), so two at once would each answer from the other's state.
"""
from __future__ import annotations

import itertools
import logging
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

_log = logging.getLogger(__name__)

#: Words that may come before a cancel: "actually never mind", "no, cancel that", "hayat, stop".
_LEAD = (r"(?:(?:hey\s+)?hayat\b[,.!]?\s*)?"
         r"(?:(?:actually|no|nope|sorry|oh|ok(?:ay)?|wait|hmm+|um+|please)\b[,.!]?\s*)*")
#: ... and after it: "never mind, thanks".
_SOFTENER = r"(?:\s*,?\s*(?:please|hayat|thanks|thank\s+you|ok(?:ay)?)\b)*"
#: The whole message, or a new sentence after it ("never mind, what time is it?").
_TAIL = r"(?:\s*[.!]*\s*$|\s*[,.;:!-]+\s*(?=\S))"

#: Takes back everything still being answered or waiting.
CANCEL = re.compile(
    r"(?i)^\s*" + _LEAD + r"(?:"
    r"never\s*mind|nvm|forget\s+(?:it|that|about\s+(?:it|that))|scratch\s+that|leave\s+it|don['’]?t\s+bother"
    r"|(?:ignore|disregard)\s+(?:that|it|this|my\s+(?:last|previous)\s+(?:message|question|request|one))"
    r"|cancel(?:\s+(?:that|it|this|everything|all\s+of\s+(?:it|that)|the\s+(?:last|previous)\s+(?:one|request)))?"
    r"|stop(?:\s+(?:that|it|this|everything|working|now|replying))?"
    r")" + _SOFTENER + _TAIL)

#: Takes back the latest request: the owner is restating it.
CORRECTION = re.compile(
    r"(?i)^\s*(?:"
    r"actually\b|correction\b|oops\b|typo\b|instead\b"
    r"|no\b[,.!]?\s*(?:i\s+mean(?:t)?\b|wait\b|sorry\b|not\b|that['’]?s\s+(?:wrong|not\s+(?:it|what)))"
    r"|sorry\b[,.!]?\s*(?:i\s+mean(?:t)?\b|typo\b|wrong\b|that\s+was\s+wrong)"
    r"|wait\b[,.!]?\s*(?:i\s+mean(?:t)?\b|no\b|sorry\b|actually\b)"
    r"|i\s+mean(?:t)?\b"
    r"|make\s+(?:that|it)\s+(?:\d|a\b|an\b|the\b|instead\b)"
    r"|change\s+(?:that|it)\s+to\b"
    r"|\*\S"
    r")")


@dataclass(frozen=True)
class Replacing:
    """What an arriving message does to the work in progress."""

    kind: str           # "cancel": everything in progress; "correction": the latest request
    rest: str = ""      # for a cancel, a new request that follows it ("never mind, what time is it?")


def replacing(text: str) -> Replacing | None:
    """Whether `text` takes back work in progress, or is a request of its own (None) that waits its turn."""
    value = str(text or "")
    found = CANCEL.match(value)
    if found:
        return Replacing("cancel", value[found.end():].strip())
    if CORRECTION.match(value):
        return Replacing("correction")
    return None


def stopped_sentence(requests: list[str]) -> str:
    """'Stopped. I won't answer "..."' -- the requests in the owner's own words, shortened."""
    quoted = [f"“{_short(text)}”" for text in requests if str(text or "").strip()]
    if not quoted:
        return "Stopped."
    if len(quoted) == 1:
        return f"Stopped. I won't answer {quoted[0]}."
    return f"Stopped all {len(quoted)}: I won't answer {', '.join(quoted[:-1])} or {quoted[-1]}."


def _short(text: str, limit: int = 80) -> str:
    words = " ".join(str(text).split())
    return words if len(words) <= limit else words[:limit - 1].rstrip() + "…"


@dataclass(eq=False)
class Place:
    """One request's place in the queue, from arrival until its answer is given."""

    number: int
    turn: Any = None
    released: bool = False
    #: When it was taken back (monotonic): it then holds the requests behind it only while it stops.
    taken_back_at: float | None = None
    arrived: float = field(default_factory=time.monotonic)


class TurnQueue:
    """Arrival-ordered places; a request goes when every request ahead of it has been answered or taken back."""

    #: Work that was taken back holds the next request at most this long while it stops (a model call stops at once;
    #: a tool that is already running finishes first). After that the next request goes regardless.
    STOP_GRACE = 5.0
    #: Behind a request that never finishes, a waiting one is answered anyway after this long.
    MAX_WAIT = 900.0
    POLL = .25

    def __init__(self) -> None:
        self._condition = threading.Condition(threading.RLock())
        self._places: list[Place] = []
        self._numbers = itertools.count(1)

    @contextmanager
    def admission(self) -> Iterator[None]:
        """Arriving, deciding what the message replaces, and recording its turn happen as one step."""
        with self._condition:
            yield

    def arrive(self) -> Place:
        with self._condition:
            place = Place(next(self._numbers))
            self._places.append(place)
            return place

    def attach(self, place: Place, turn: Any) -> None:
        with self._condition:
            place.turn = turn

    def busy(self, place: Place) -> bool:
        """Whether anything that arrived before `place` is still being answered or waiting."""
        with self._condition:
            return any(other.number < place.number and not other.released for other in self._places)

    def earlier_turns(self, place: Place, *, latest_only: bool = False) -> list[str]:
        """Turn ids of the requests ahead of `place` that can still be taken back, oldest first."""
        with self._condition:
            ids = [other.turn.turn_id for other in self._places
                   if other.number < place.number and not other.released and other.turn is not None
                   and other.taken_back_at is None and not getattr(other.turn, "is_terminal", False)]
        return ids[-1:] if latest_only else ids

    def requests(self, turn_ids: list[str]) -> list[str]:
        """What the owner asked in those turns, in his words."""
        with self._condition:
            wanted = set(turn_ids)
            return [str(getattr(other.turn, "raw_input", "") or "") for other in self._places
                    if other.turn is not None and other.turn.turn_id in wanted]

    def take_back(self, turn_ids: list[str]) -> None:
        if not turn_ids:
            return
        with self._condition:
            now = time.monotonic()
            wanted = set(turn_ids)
            for other in self._places:
                if other.turn is not None and other.turn.turn_id in wanted and other.taken_back_at is None:
                    other.taken_back_at = now
            self._condition.notify_all()

    def ahead(self, place: Place) -> int:
        """How many requests this one is waiting for."""
        with self._condition:
            now = time.monotonic()
            return sum(1 for other in self._places if other.number < place.number and self._holds(other, now))

    def wait(self, place: Place) -> bool:
        """Block until every request ahead has been answered; False when this one was taken back while it waited."""
        deadline = time.monotonic() + self.MAX_WAIT
        with self._condition:
            while True:
                if place.taken_back_at is not None:
                    return False
                now = time.monotonic()
                if not any(other.number < place.number and self._holds(other, now) for other in self._places):
                    return True
                if now >= deadline:
                    _log.warning("A request waited %.0f s behind one that did not finish; answering it anyway.",
                                 self.MAX_WAIT)
                    return True
                self._condition.wait(timeout=min(self.POLL, max(0.01, deadline - now)))

    def release(self, place: Place | None) -> None:
        if place is None:
            return
        with self._condition:
            place.released = True
            self._places = [other for other in self._places if not other.released]
            self._condition.notify_all()

    def waiting(self) -> int:
        """Requests that arrived and have not been answered yet (the one being answered included)."""
        with self._condition:
            return sum(1 for other in self._places if not other.released)

    def _holds(self, other: Place, now: float) -> bool:
        if other.released:
            return False
        if other.taken_back_at is not None:
            return now - other.taken_back_at < self.STOP_GRACE
        return True
