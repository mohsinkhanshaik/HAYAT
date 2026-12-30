"""A text of the length somebody asked for: "about 250 words", "a 500-word essay", "200 to 250 words", "at least 300 words".

A language model cannot count while it writes. Asked for about 250 words, HAYAT's brain wrote 327, and after its training 202 (29 December 2026). Here the finished text is counted;
one that is far off is written once more with its measured count, and the version that comes nearer is kept (``ConversationService._finish``). Limits ("in under ten words", "250 words
max") are held by ``app/response_constraints.py``.

Only a plain request for a text counts. "Teach me 50 words of Italian" asks for fifty words, not for a length, and "I have to write a 500-word essay, any ideas?" asks for ideas. In doubt
nothing is done: a text that is a little long does less harm than a list of words cut to somebody's idea of a length.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.response_constraints import word_constraint, word_count

#: Fewer words are a limit rather than a length, and writing more than this twice takes minutes.
LEAST, MOST = 40, 900
#: "About 250 words" is met by 210 to 300.
BELOW, ABOVE = 0.84, 1.2

_N = r"(\d,\d{3}|\d{2,4})"
_WORDS = r"[\s-]*words?\b"
#: What makes it words to learn, a speed or a list: "50 words of Italian", "500 words a day", "40 words that rhyme with ...".
_NOT_A_LENGTH = r"(?!\s+(?:of\s+(?!text\b|prose\b|dialogue\b)|in\s+(?!length\b|total\b)|from\b|that\b|which\b|with\b|to\s+learn\b|I\b|you\b|(?:a|an|per|each|every)\s+(?:day|minute|hour|week|page|line|second)\b|meaning\b|starting\b|list\b|limit\b|vocabulary\b|count\b))"
_BETWEEN = re.compile(rf"(?i)\b(?:between\s+)?{_N}\s*(?:-|–|—|\bto\b|\band\b)\s*{_N}{_WORDS}{_NOT_A_LENGTH}")
_AT_LEAST = re.compile(rf"(?i)\b(?:(?:at\s+least|no\s+(?:less|fewer)\s+than|not\s+(?:less|fewer)\s+than|a\s+minimum\s+of|minimum)\s+{_N}{_WORDS}|{_N}\s*(?:\+\s*words?\b|words?\s+(?:minimum|min\b|at\s+least|or\s+more)))")
_ABOUT = re.compile(rf"(?i)(?:\b(?:about|around|roughly|approximately|approx\.?|circa|ca\.?)\s*|~\s*)(?:a\s+)?{_N}{_WORDS}{_NOT_A_LENGTH}")
_SO_LONG = re.compile(rf"(?i)\b(?:(?:of|a|an|to)\s+{_N}{_WORDS}{_NOT_A_LENGTH}|{_N}\s+words?\s+(?:long|or\s+so|in\s+length|of\s+(?:text|prose|dialogue)))")

#: The same in the other languages HAYAT talks: "en unas 200 palabras", "environ 150 mots", "in etwa 200 Wörtern", "circa 200 parole".
_ABOUT_ELSEWHERE = re.compile(rf"(?i)(?:\b(?:unas|aproximadamente|alrededor\s+de|cerca\s+de|environ|à\s+peu\s+près|autour\s+de|etwa|ungefähr|rund|circa|ca\.?|all'incirca|aproximadamente)\s+|~\s*){_N}\s+(?:palabras|mots|wörtern?|worte[n]?|parole|palavras)\b")

_A_REQUEST = re.compile(r"(?i)\b(?:write|draft|compose|create|prepare|give|tell|explain|describe|summari[sz]e|sum\s+up|outline|shorten|cut|trim|expand|extend|lengthen|rewrite|reword|make|turn|keep|"
                        r"answer|reply|respond|need|want|would\s+like|(?:can|could|would)\s+you)\b")
#: Somebody's own text or task: "I have to write 500 words", "my essay has 1,200 words", "she wrote about 300 words".
_THEIR_OWN = re.compile(r"(?i)\b(?:(?:I|we|he|she|they|you)\s+(?:have|has|had|need|needs|must|should|ought|was|were|am|are|is)\s+(?:\w+\s+){0,8}?(?:to\s+)?(?:write|hand\s+in|submit|deliver|asked\s+to|told\s+to|supposed\s+to)\b|"
                        r"(?:I|we|he|she|they)(?:'ve|\s+have|\s+has|\s+had)?\s+(?:already\s+|just\s+|only\s+)?(?:wrote|written|read|typed|got|have|has|had)\b|(?:my|our|his|her|their|the|this|that|it)\s*(?:\w+\s+){0,3}(?:has|have|is|was|are|had|'s)\b)")
#: A question about lengths: "how long is 500 words?", "how do I write a 250-word abstract?"
_ABOUT_LENGTHS = re.compile(r"(?i)\b(?:how\s+(?:long|many|much|do\s+I|do\s+you|does\s+one|can\s+I|should\s+I|to)\b|what\s+(?:is|does|makes)\s+an?\s+\d|is\s+\d|are\s+\d)")


@dataclass(frozen=True)
class Length:
    """How many words a text should have, and how the person put it."""

    least: int
    most: int
    said: str

    def off(self, text: str) -> int:
        """0 for a text of the right length, else how many words it has too many (more than 0) or too few (less than 0)."""
        there = word_count(text)
        return there - self.most if there > self.most else there - self.least if there < self.least else 0

    def again(self, text: str) -> str:
        """What the brain is told about a text that is far off."""
        there, aim = word_count(text), round((self.least + self.most) / 2)
        how = (f"Leave out what matters least, about {there - aim} words of it, and keep the rest as it is." if there > self.most
               else f"Say more where it helps the reader, about {aim - there} words of it, and invent no facts.")
        return (f"Your text has {there} words; \"{self.said}\" was asked for. Write it again with about {aim} words. {how} Same form, same tone, every wish of the request still met. "
                "Return the text only, without a word about its length.")

    @property
    def tokens(self) -> int:
        """Room for the longest text that is still right, in any of the brain's languages."""
        return self.most * 3 + 120


def _number(said: str) -> int:
    return int(said.replace(",", ""))


def wanted(message: str) -> Length | None:
    """The length asked for in a request for a text; nothing when there is none, or when it is not plain that it is one."""
    text = " ".join(str(message or "").split())
    if (elsewhere := _ABOUT_ELSEWHERE.search(text)) and LEAST <= (number := _number(elsewhere.group(1))) <= MOST and "?" not in text[elsewhere.start():]:
        return Length(round(number * BELOW), round(number * ABOVE), elsewhere.group(0).strip())
    if "word" not in text.lower() or word_constraint(text) is not None:
        return None
    for pattern, reach in ((_BETWEEN, None), (_AT_LEAST, (1.0, 1.6)), (_ABOUT, (BELOW, ABOVE)), (_SO_LONG, (BELOW, ABOVE))):
        for match in reversed(list(pattern.finditer(text))):
            numbers = [_number(value) for value in match.groups() if value]
            if not all(LEAST <= number <= MOST for number in numbers) or not _is_a_request(text, match):
                continue
            if reach is None:
                low, high = sorted(numbers)
                return Length(round(low * 0.95), round(high * 1.05), match.group(0).strip()) if high <= low * 3 else None
            return Length(round(numbers[0] * reach[0]), round(numbers[0] * reach[1]), match.group(0).strip())
    return None


#: The words that say a length, with what leads to them: ", between 150 and 200 words", "in at most 300 words", "(200 words max)".
_LENGTH_SAID = re.compile(
    rf"(?i)[,;(]?\s*(?:\b(?:in|with|using|of)\s+)?(?:\b(?:between|about|around|roughly|approximately|approx\.?|circa|ca\.?|exactly|only|just|at\s+(?:least|most)|(?:no|not)\s+(?:more|less|fewer)\s+than|"
    rf"under|less\s+than|fewer\s+than|up\s+to|max(?:imum)?(?:\s+of)?|minimum(?:\s+of)?)\s+)*~?\s*{_N}(?:\s*(?:-|–|—|\bto\b|\band\b)\s*{_N})?{_WORDS}"
    r"(?:\s+(?:or\s+(?:so|less|fewer|more)|long|max(?:imum)?|min(?:imum)?|at\s+(?:the\s+)?(?:most|least)|in\s+(?:length|total)))?\)?")


def without_length(message: str) -> str:
    """A request without the words that only say how long the text should be; as it is when none are in it."""
    text = str(message or "")
    return _LENGTH_SAID.sub(" ", text) if wanted(text) is not None or word_constraint(text) is not None else text


def _is_a_request(text: str, match: re.Match) -> bool:
    """Whether the length belongs to a text HAYAT is asked for: the nearest part before it that says who writes decides."""
    sentence = re.split(r"[.!?]\s+", text[:match.start()])[-1] + text[match.start():match.end()]
    into = re.search(r"(?i)\bin\s*$", text[:match.start()]) is not None                   # "..., in about 400 words"
    if not text[match.end():].strip(" .!") and re.search(r"[.!?]\s*$", text[:match.start()]):
        return True                                                                         # "Who was Ibn Battuta? About 250 words."
    if _ABOUT_LENGTHS.search(sentence) and not into:
        return False
    for part in reversed(re.split(r"[.!?;:,]\s+|\s+(?:and|but|so)\s+", text[:match.end()])):
        if _THEIR_OWN.search(part):
            return False
        if _A_REQUEST.search(part):
            return True
    return into
