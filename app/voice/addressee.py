"""Whether a heard sentence is for HAYAT, and when HAYAT may speak up on its own.

A person in a room does not answer everything said near them. They answer when they are called by name, when the
person they are talking with replies to them, and when nobody else is in the conversation. They keep out of two other
people talking to each other, they do not answer their own echo, and they wait for a pause before mentioning news.

This keeps a short record of who spoke when (the owner, someone else, HAYAT) and decides for each sentence:

- HAYAT's own voice through the microphone: ignored.
- Called by name ("Hayat, ...", "Jarvis?"): answered -- unless he chose "only listen to me" and it is someone else.
- After being called, only the voice that called it is followed up, so a second person talking next to him is not
  taken as his follow-up.
- Hands-free with nobody else around: answered as before.
- Hands-free when someone else has spoken in the last minute: answered only by name, or when the owner replies
  within a few seconds of HAYAT speaking. A sentence that starts by addressing a person ("Amir, ...", "mom ...") or
  two voices taking turns without HAYAT is their conversation, and HAYAT stays out of it.
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

#: How long after HAYAT speaks a reply without its name still counts as the conversation with it.
FOLLOW_UP_SECONDS = 12.0
#: How long another voice keeps the room "in company" (answer only when called).
COMPANY_SECONDS = 60.0
#: How long another voice's sentence marks a conversation between people that HAYAT stays out of.
SIDE_TALK_SECONDS = 10.0

_TO_SOMEONE = re.compile(
    r"(?i)^\s*(?:(?:hey|oi|listen|look|yo)[,\s]+)?(?:mom|mum|mama|ammi|amma|ma|dad|papa|abbu|abba|bro|bhai|bhaiya|"
    r"didi|baji|apa|sis|babe|baby|honey|jaan|dude|man|guys|sir|madam|uncle|aunty|beta)\b[,!.\s]")
_THIRD_PARTY = re.compile(r"(?i)\b(?:tell (?:him|her|them)|ask (?:him|her|them)|did (?:he|she|they) say)\b")
_NAME_VOCATIVE = re.compile(r"^\s*([A-Z][a-z]{2,15}),\s+\S")


#: Everyday words are far more frequent than names in the spelling checker's word list: "sure" 1.4 million,
#: "okay" 160,000, "actually" 530,000, against "Amir" 314, "Alex" 2,872, "John" 6,920 ("Mohsin" is not listed).
#: "Sure, here you go." had been read as talking to someone named Sure.
COMMON_WORD = 50_000


def _is_name(word: str) -> bool:
    try:
        from app.intent.spelling import _frequency

        return _frequency(word.lower()) < COMMON_WORD
    except Exception:
        return word.lower() not in {"sure", "okay", "ok", "yeah", "yes", "no", "well", "thanks", "so", "now",
                                    "please", "right", "alright", "wait", "actually", "also", "great", "cool"}


@dataclass
class Turn:
    who: str            # "owner", "other", "hayat", "unknown"
    at: float
    named: bool = False


@dataclass(frozen=True)
class Decision:
    answer: bool
    reason: str


class Floor:
    """Who has spoken recently, and the rules above."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, wake_names: tuple[str, ...] = ("hayat", "jarvis")):
        self.clock = clock
        self.turns: deque[Turn] = deque(maxlen=40)
        self.wake_names = tuple(name.lower() for name in wake_names)
        self.only_owner = False
        self.focus = None            # the voiceprint of whoever called HAYAT last (for its follow-ups)
        self._lock = threading.Lock()

    def heard(self, who: str, *, named: bool = False) -> None:
        with self._lock:
            self.turns.append(Turn(who, self.clock(), named))

    def spoke(self) -> None:
        """HAYAT said something (a reply or a notice)."""
        self.heard("hayat")

    def _since(self, who: str) -> float:
        now = self.clock()
        for turn in reversed(self.turns):
            if turn.who == who:
                return now - turn.at
        return float("inf")

    def in_company(self) -> bool:
        return self._since("other") <= COMPANY_SECONDS

    def quiet_for(self) -> float:
        """Seconds since anyone (him, someone else, HAYAT) last spoke."""
        if not self.turns:
            return float("inf")
        return self.clock() - self.turns[-1].at

    def decide(self, text: str, who: str, *, named: bool, hands_free: bool) -> Decision:
        """Whether to answer a sentence just heard; records it either way."""
        value = " ".join(str(text or "").split())
        if who == "hayat":
            return Decision(False, "my own voice")
        lead = _NAME_VOCATIVE.match(value)
        to_someone = bool(_TO_SOMEONE.match(value) or _THIRD_PARTY.search(value)
                          or (lead and lead.group(1).lower() not in self.wake_names and _is_name(lead.group(1))))
        with self._lock:
            recent_other = self._since("other") <= SIDE_TALK_SECONDS
            hayat_just_spoke = self._since("hayat") <= FOLLOW_UP_SECONDS
            company = self._since("other") <= COMPANY_SECONDS
        self.heard(who, named=named)
        if self.only_owner and who == "other":
            return Decision(False, "someone else -- I'm only listening to you")
        if named:
            return Decision(True, "called by name")
        if not hands_free:
            return Decision(False, "not called by name")
        if to_someone:
            return Decision(False, "said to someone else")
        if who == "other":
            # Another voice, unnamed: their conversation, not a request (he can still call HAYAT by name).
            return Decision(False, "someone else talking")
        if hayat_just_spoke and not recent_other:
            return Decision(True, "replying to me")
        if recent_other:
            return Decision(False, "talking with someone")
        if company:
            return Decision(False, "someone else is here; I answer when called by name")
        return Decision(True, "talking to me")
