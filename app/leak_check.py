"""Has this password been leaked, and is it a good one? And a new one that nobody can guess.

A leaked password is tried first by everyone who breaks into accounts. The list of known ones is Have I Been Pwned's *Pwned
Passwords* (https://haveibeenpwned.com/API/v3#PwnedPasswords): free, without a key, and asked in a way that gives nothing away.
The password is turned into a check value on this computer (SHA-1, 40 characters); the first five are sent, about 2,000 endings
come back, and this computer looks for its own among them. The five characters are kept out of the transfer log too.

The password itself is typed into the Security window (app/gui_security.py) and nowhere else: a chat is saved, and so is what a
tool was called with. That is why there is no tool here, only answers that say where to go.

Whether an *address* was in a leak costs a program money there and is closed to programs elsewhere, so HAYAT opens the site and
the owner types the address.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import time
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

RANGE = "https://api.pwnedpasswords.com/range/"
SITE = "https://haveibeenpwned.com/"

_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890", "abcdefghijklmnopqrstuvwxyz", "azertyuiop", "qwertzuiop")
#: Words that begin most guessed passwords, beside names and football clubs.
_USUAL = re.compile(r"(?i)pass(?:word|wort)?|passw0rd|p[a@]ssw[o0]rd|qwert|welcome|admin|letmein|iloveyou|dragon|monkey|football|liverpool|arsenal|chelsea|cricket|sunshine|princess|master|summer|winter|spring|"
                    r"autumn|secret|hello|login|test|changeme|default|guest|hunter|superman|batman|pokemon|starwars|google|facebook|instagram|india|pakistan|dubai|london|england|allah|jesus|mohamm?ed|muhammad")


class LeakCheck:
    """``fetcher`` is HAYAT's public reader, so the question goes through Tor when the owner's route does."""

    def __init__(self, fetcher: Any) -> None:
        self.fetcher = fetcher

    def password(self, password: str) -> dict[str, Any]:
        """{"times": how often it stands in known leaks (None: the list could not be asked), "weak": [what else is wrong with it]}. The
        password is not kept."""
        if not password:
            raise ValueError("Type a password first.")
        digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()   # the service's own format; nothing is protected by it
        start, rest = digest[:5], digest[5:]
        try:
            answer = self.fetcher.keyed_text("GET", RANGE + start, secrets=(start,), request_headers={"Add-Padding": "true"}, max_bytes=2 * 1024 * 1024, timeout=20)
        except Exception:                            # no internet, or the service is down: what this computer can say by itself is still said
            log_swallowed(_log, "asking the list of leaked passwords")
            return {"times": None, "weak": weak_points(password), "checked_at": time.time()}
        times = 0
        for line in answer.splitlines():
            ending, _, count = line.partition(":")
            if ending.strip().upper() == rest:
                times = int(count.strip() or 0)
                break
        return {"times": times, "weak": weak_points(password), "checked_at": time.time()}


def weak_points(password: str) -> list[str]:
    """What makes a password easy to guess, as short sentences; empty when nothing stands out."""
    text, low, found = str(password), str(password).lower(), []
    if len(text) < 12:
        found.append(f"It is short: {len(text)} characters. From 14 on, trying them all is hopeless.")
    if text.isdigit():
        found.append("It is only digits.")
    elif re.fullmatch(r"[a-z]+|[A-Z]+", text) and len(text) < 20:
        found.append("It is only letters of one size.")
    if len(set(low)) <= max(2, len(low) // 4):
        found.append("It repeats the same few characters.")
    if any(row[at:at + 4] in low or row[at:at + 4][::-1] in low for row in _ROWS for at in range(len(row) - 3)):
        found.append("It has a run of keys or letters in it, such as 1234 or qwer.")
    if _USUAL.search(low.translate(str.maketrans("0134578@$!", "oleastbasi"))) or _USUAL.search(low):
        found.append("It is built on a word that is tried first.")
    if re.search(r"(?:19[4-9]\d|20[0-3]\d)\D*$|\b[0-3]?\d[./-]?[01]?\d[./-]?(?:19|20)\d\d", text):
        found.append("It holds a year or a date, which is what people add and what guessers try.")
    return found


_CONSONANTS, _VOWELS = "bcdfghjkmnpqrstvwxz", "aeiouy"


def make_password() -> str:
    """A new password from Windows' random source: three groups that can be read aloud, with a capital, a digit and hyphens, as
    sites ask for ("kofmut-Bivxar-pyd4em"). About 2^70 are possible; one that happens to hold a well-known word is drawn again.

    A language model must not make one up: it writes the same few again and again."""
    while weak_points(made := _random_words()):
        pass
    return made


def _random_words() -> str:
    pick = secrets.choice
    syllables = ["".join((pick(_CONSONANTS), pick(_VOWELS), pick(_CONSONANTS))) for _ in range(6)]
    letters = list("".join(syllables))
    digit_at = pick([5, 6, 11, 12, 17])
    letters[digit_at] = pick("23456789")
    capital_at = pick([at for at in range(18) if at != digit_at])
    letters[capital_at] = letters[capital_at].upper()
    return "-".join("".join(letters[at:at + 6]) for at in (0, 6, 12))


def said(found: dict[str, Any]) -> tuple[str, str]:
    """(level, text) for the window: "act", "look" or "good"."""
    times, weak = found.get("times"), list(found.get("weak") or [])
    more = " ".join(weak)
    if times is None:
        return ("look" if weak else "unknown"), "I couldn't reach the list of leaked passwords just now, so try again later. " + (more or "Nothing makes this one easy to guess.")
    if times:
        return "act", (f"This password stands {times:,} times in known leaks. Whoever breaks into accounts tries those first: stop using it, everywhere you have it." if times > 1 else
                       "This password stands in a known leak. Whoever breaks into accounts tries those first: stop using it, everywhere you have it.") + (f" {more}" if more else "")
    if weak:
        return "look", "It is in no known leak, but it is easy to guess. " + more
    return "good", "It is in no known leak, and nothing makes it easy to guess. Use it for one account only: a site that loses it would open the others."


# ---------------------------------------------------------------------- what is asked in chat
_LEAK = r"(?:leak(?:ed|s)?|breach(?:ed|es)?|pwned|stolen|hacked|compromised|exposed|dark\s*web)"
_OF_MINE = r"(?:my|our|the)\s+(?:(?:old|own|email|e-?mail|account|bank|gmail|facebook|main|new|usual)\s+)?"
_PASSWORD = re.compile(rf"(?i)\b(?:has|have|is|was|were|are|did|check|see|find\s+out|tell\s+me|know|test|look\s+up)\b.*\b{_OF_MINE}passwords?\b.*(?:\b{_LEAK}\b|\b(?:safe|strong|secure|weak|good|ok|okay)\b)|"
                       rf"^\W*(?:can\s+you\s+|please\s+)?(?:check|test)\s+{_OF_MINE}passwords?\W*$|\b{_LEAK}\b.*\b{_OF_MINE}passwords?\b")
_NEW = re.compile(r"(?i)^\W*(?:(?:can|could|would)\s+you\s+|please\s+|i\s+(?:need|want)\s+(?:you\s+to\s+)?)?(?:make|create|generate|give|suggest|invent|think\s+of|come\s+up\s+with|i\s+(?:need|want))?\s*(?:me\s+|us\s+)?(?:an?\s+|some\s+|the\s+)?"
                  r"(?:(?:new|strong|secure|safe|random|good|long|unique|better|really)\s+)*(?:pass(?:word|phrase|code)s?)(?:\s+(?:generator|for\s+[\w' .-]{1,40}|(?:of|with|that\s+(?:has|is))\s+[\w' ,-]{1,60}|please|\d+\s+characters(?:\s+long)?))*\W*$")
_MAKES = re.compile(r"(?i)\b(?:make|create|generate|give|suggest|invent|think\s+of|come\s+up\s+with|need|want|generator)\b")
_NOT_THIS = re.compile(r"(?i)\b(?:script|code|program|function|python|app|javascript|manager|policy|field|form|wifi|wi-fi|router|network|reset|forgot|forgotten|remember|change|excel|pdf|zip|document|file|database|hash)\b")
_ADDRESS = re.compile(rf"(?i)\b(?:has|have|is|was|were|are|did|check|see|find\s+out|tell\s+me|know|look\s+up|scan|search)\b.*(?:\b(?:my|our)\s+(?:own\s+|old\s+|work\s+|gmail\s+)?(?:e-?mails?(?:\s+address(?:es)?)?|gmail|data|details|info(?:rmation)?|account|phone\s+number|number)\b|"
                      rf"[\w.+-]+@[\w-]+(?:\.[\w-]+)+).*\b{_LEAK}\b|\b(?:check|search|scan|look\s+(?:on|in|at|through))\b.*\bdark\s*web\b.*\b(?:my|our)\s+(?:e-?mail|gmail|data|details|info(?:rmation)?|name|account|passwords?|phone|number)\b")

#: "Is hunter2 a good password?": it stands in the saved chat now, whatever the answer is.
_TYPED = re.compile(r"(?i)^\W*(?:(?:hey|ok|hayat|so)[\s,]+)*(?:(?:is|are|would)\s+(?:be\s+)?(?:[\"“'‘](?P<quoted>[^\"”'’]{4,60})[\"”'’]|(?P<one>\S{4,60}))\s+(?:be\s+)?(?:an?\s+)?(?:(?:really|very)\s+)?(?:good|strong|safe|secure|weak|bad|ok(?:ay)?|decent)\s+(?:enough\s+)?(?:as\s+)?(?:an?\s+|my\s+)?pass(?:word|phrase|code)|"
                    r"how\s+(?:good|strong|safe|secure|weak)\s+is\s+(?:the\s+|my\s+)?pass(?:word|phrase|code)\s+[\"“'‘]?(?P<two>\S{4,60})|"
                    r"(?:is|check|test|rate)\s+(?:my|this|the)\s+pass(?:word|phrase|code)\s*[:,]?\s+[\"“'‘]?(?P<three>(?=\S*(?:\d|\w[^\w\s]\w))\S{4,60})|my\s+pass(?:word|phrase|code)\s+is\s+[\"“'‘]?(?P<four>\S{4,60}?)[\"”'’]?\s*[,.;]?\s+(?:is|how|can|do)\b)")
_NO_PASSWORD = {"this", "that", "mine", "ours", "having", "using", "a", "the", "long", "short", "passphrase", "password", "generated", "random"}

WHERE = "Studios → Security → Passwords"


def leak_question(text: str) -> str:
    """"password", "typed", "new" or "address": what a message asks about leaks and passwords; "" for everything else."""
    raw = " ".join(str(text or "").split())
    if not raw or len(raw) > 300:
        return ""
    if (typed := _TYPED.match(raw)) and (word := next(filter(None, typed.groups()), "")) and word.lower().strip("\"'“”‘’.,?!") not in _NO_PASSWORD:
        return "typed"
    if _NEW.match(raw) and _MAKES.search(raw) and not _NOT_THIS.search(raw):
        return "new"
    if _PASSWORD.search(raw) and not _NOT_THIS.search(raw):
        return "password"
    return "address" if _ADDRESS.search(raw) else ""


def reply(kind: str) -> str:
    if kind == "new":
        return (f"I make it in **{WHERE}**, from Windows' random numbers, and not here: this chat is saved, and a password shouldn't be. "
                "Press **Make one** there and copy it into your password manager or the site.\n\n"
                "Don't take one that any AI wrote for you in a chat: it picks from a few favourites, and it isn't random.")
    if kind == "typed":
        return ("Don't use that one: you have just written it into a chat, and this chat is saved. The same goes for every password typed to an AI, a colleague or a website that “tests” it.\n\n"
                f"In **{WHERE}** I can tell you whether a password is known to thieves or easy to guess without keeping it, and make you a new one from Windows' random numbers. What counts is length: "
                "from 14 characters on, trying them all is hopeless, as long as it isn't built on a word, a name or a date.")
    if kind == "password":
        return (f"I can check it, but don't type it here: this chat is saved. Open **{WHERE}** and type it there.\n\n"
                "I turn it into a check value on this computer and send only the first five of its 40 characters to Have I Been Pwned's list of leaked passwords, so nobody learns which one you asked about. "
                "I also tell you when it is easy to guess. Nothing is kept.")
    return (f"I can't look an address up for you: the services that know charge programs for it or don't let them in. You can, free of charge: open [haveibeenpwned.com]({SITE}) and type your address. "
            "It lists the sites that lost it and what was taken.\n\n"
            "**If it finds something**\n"
            "- Change the password of that site, and of every other one where you used the same.\n"
            "- Turn on two-step sign-in, first for your email: whoever has your mailbox can reset the rest.\n"
            "- Expect mails that quote an old password of yours to frighten you. They know the password from the leak, nothing more; paste one here and I'll check it.\n\n"
            f"Your passwords I can check: **{WHERE}**.")
