"""The language somebody wants one reply in: "Explain in simple words why we have seasons. Answer in Arabic only."

Now and then HAYAT's brain answers such a request in English, the language it was asked in (one of 18 texts, 29 December 2026). What was wanted stands in the message, and what came can be
read off the text: a reply in another language is written once more (``ConversationService._in_the_asked_language``). The language of a whole conversation is app/languages.py's matter.
"""
from __future__ import annotations

import re

from app.languages import _LATIN_LETTER, _SCRIPT_PATTERNS, ALIASES, VOICES, detect, language_code, language_name

_NAMES = "|".join(sorted({name.lower() for name, _voice, _size in VOICES.values()} | {name for name, code in ALIASES.items() if code}, key=len, reverse=True))
_ASKED = re.compile(rf"(?i)\b(?:answer|reply|respond|write\s+back)\b(?:\s+(?:me|it|this|that|to\s+me|briefly|please))*\s+(?:only\s+)?in\s+(?:simple\s+|plain\s+|easy\s+)?(?P<one>{_NAMES})\b"
                    rf"|\bin\s+(?P<two>{_NAMES})\s+only\b|\bonly\s+in\s+(?P<three>{_NAMES})\b")
#: A question about answering in a language, or words told about somebody else, ask for nothing.
_ABOUT = re.compile(r"(?i)\b(?:how\s+(?:do|can|should|would|does)|(?:he|she|they|people|who|customers?|clients?)\s+(?:only\s+)?(?:answers?|repl(?:y|ies)|responds?|speaks?|writes?))\b")
#: Fewer letters than this say nothing about their language.
ENOUGH = 20


def wanted(message: str) -> str:
    """The code of the language this one reply is asked for in, "" when none is named."""
    text = " ".join(str(message or "").split())
    for match in reversed(list(_ASKED.finditer(text))):
        sentence = re.split(r"[.!?]\s+", text[:match.start()])[-1] + match.group(0)
        if not _ABOUT.search(sentence):
            return language_code(next(filter(None, match.groups()))) or ""
    return ""


def is_in(reply: str, code: str) -> bool:
    """Whether a reply is written in this language, as far as its letters tell; in doubt it is."""
    text = re.sub(r"```.*?```|`[^`\n]*`|https?://\S+", " ", str(reply or ""), flags=re.S)
    own = [pattern for _name, pattern, codes in _SCRIPT_PATTERNS if code in codes]
    latin = len(_LATIN_LETTER.findall(text))
    others = sum(len(pattern.findall(text)) for _name, pattern, _codes in _SCRIPT_PATTERNS)
    if latin + others < ENOUGH:
        return True
    if own:
        return sum(len(pattern.findall(text)) for pattern in own) >= .5 * (latin + others)
    if others > latin:
        return False
    found = detect(text)
    return found is None or not found.reliable or found.code == code


def again(code: str) -> str:
    """What the brain is told about a reply in another language."""
    name = language_name(code)
    return f"This reply was asked for in {name}, and yours is not in {name}. Write it once more, all of it in {name}, with the same content. Give the reply only."
