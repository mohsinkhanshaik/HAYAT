"""Characters of another alphabet that slipped into a reply, put right sentence by sentence.

In a French translation of a page the brain wrote "8 pour cent des personnes测试结果 positives à la grippe" (live,
22 December 2026). The word is right, only in the wrong language. The sentence is written once more by the brain; if the
slip stays, the characters are taken out.

A word that belongs there is left alone: one in quotation marks or brackets, one in a request or a sentence about a
language or a name, and one that the request or the page HAYAT read holds itself.

Inside one word it needs no brain. The scripts of India lie in Unicode in parallel blocks, the same sound at the same
place in each, and HAYAT's brain now and then takes a letter of a Telugu word from the Bengali or the Hindi block (in 7
of 20 texts, 29 December 2026): ``put_right`` brings it back into the script of its word.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from typing import Any

from app.languages import _SCRIPT_PATTERNS
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: Greek letters are maths and units in any language.
_ALPHABETS = tuple((name, pattern) for name, pattern, _codes in _SCRIPT_PATTERNS if name != "greek")
_LETTER = re.compile(r"[^\W\d_]")
_SENTENCE = re.compile(r"[^\n.!?。！？]*(?:[.!?。！？](?=\S)[^\n.!?。！？]*)*[.!?。！？]*\n*")
#: A request or a sentence about words: their own letters belong in it.
_ABOUT_WORDS = re.compile(
    r"(?i)\b(?:kanji|hanzi|hangul|hiragana|katakana|pinyin|cyrillic|script|alphabet|characters?|letters?|symbols?|glyphs?|unicode|spell\w*|spelt|written|writes?|pronounc\w*|transliterat\w*|"
    r"etymolog\w*|calligraph\w*|tattoo|names?|called|known\s+as|titled?|language|native|original|slogan|motto|lyrics?|verse|quran\w*|hadith|torah|scripture|dua|"
    r"chinese|mandarin|cantonese|japanese|korean|arabic|persian|farsi|urdu|hindi|hebrew|russian|ukrainian|bulgarian|serbian|kazakh|thai|bengali|telugu|malayalam|marathi|nepali|georgian|armenian)\b")
_HELD = re.compile(r"[\"“«„‹'‘`(\[（「『《【][^\"”»“›'’`)\]）」』》】\n]{0,60}[\"”»“›'’`)\]）」』》】]")
#: At most this share of a reply's letters is a slip; more is a reply that uses both.
MOST = 0.05
#: "Answer in Telugu, please": how the reply is to be written, no request about words. Without this such a request kept every slip in its reply.
_WRITTEN_IN = re.compile(
    r"(?i)\b(?:in|into|to)\s+(?:simple\s+|easy\s+|plain\s+|good\s+|proper\s+|clear\s+|my\s+language,?\s+)?(?:the\s+)?"
    r"(?:chinese|mandarin|cantonese|japanese|korean|arabic|persian|farsi|urdu|hindi|hebrew|russian|ukrainian|bulgarian|serbian|kazakh|thai|bengali|bangla|telugu|tamil|kannada|gujarati|punjabi|malayalam|marathi|nepali|"
    r"georgian|armenian|greek)(?:\s+(?:language|script|letters?|only|alone))*\b")
#: The first place of each of India's parallel blocks: Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam.
_PARALLEL = tuple(range(0x0900, 0x0D80, 0x80))
#: The full stops (danda) and digits, which are used across them.
_COMMON = range(0x64, 0x70)
_INDIAN_WORD = re.compile(r"[\u0900-\u0d7f\u200c\u200d]+")


def put_right(text: str) -> str:
    """The text with every letter that a word took from a neighbouring Indian script brought into the script of that word."""
    def block(char: str) -> int | None:
        start = ord(char) & ~0x7F
        return start if start in _PARALLEL and ord(char) - start not in _COMMON else None

    def one(match: re.Match) -> str:
        word = match.group(0)
        counted = Counter(start for char in word if (start := block(char)) is not None).most_common(2)
        if len(counted) < 2:
            return word
        (own, many), (_other, few) = counted
        if many == few:                                             # as many of each: the script of the whole text decides
            own = Counter(start for char in str(text) if (start := block(char)) is not None).most_common(1)[0][0]
        right = "".join(chr(ord(char) - start + own) if (start := block(char)) not in (None, own) else char for char in word)
        return right if all(unicodedata.name(char, "") for char in right) else word            # a sound the other script has no letter for

    return _INDIAN_WORD.sub(one, str(text or ""))


def _own(text: str) -> str:
    """The alphabet most of a text is written in ("latin" for a..z and its accents)."""
    counts = {name: len(pattern.findall(text)) for name, pattern in _ALPHABETS}
    counts["latin"] = len(re.findall(r"[A-Za-zÀ-ɏ]", text))
    return max(counts, key=lambda name: counts[name])


def slips(reply: str, request: str, material: str = "") -> list[tuple[int, int]]:
    """Where a reply holds a few letters of an alphabet that belongs neither to it nor to what it answers."""
    text, seen = str(reply or ""), f"{material}\n{request}"
    letters = len(_LETTER.findall(text))
    if letters < 40:
        return []
    own = _own(text)
    family = {"han", "kana"} if own in {"han", "kana"} else {own}
    found: list[tuple[int, int]] = []
    for name, pattern in _ALPHABETS:
        if name in family or pattern.search(seen):
            continue
        runs = [match.span() for match in re.finditer(f"(?:{pattern.pattern}[ ]?)+", text)]
        if not runs or sum(end - start for start, end in runs) > MOST * letters:
            continue
        found.extend(runs)
    if not found or _ABOUT_WORDS.search(request if own == "latin" else _WRITTEN_IN.sub(" ", request)):
        return []
    held = [match.span() for match in _HELD.finditer(text)]
    return sorted((start, end) for start, end in found if not any(left <= start and end <= right for left, right in held))


def _sentences(text: str) -> list[tuple[int, int]]:
    return [match.span() for match in _SENTENCE.finditer(text) if match.group(0)]


def without(sentence: str, spans: list[tuple[int, int]]) -> str:
    """The sentence with those characters taken out and one space left in their place."""
    for start, end in reversed(spans):
        sentence = sentence[:start].rstrip(" ") + " " + sentence[end:].lstrip(" ")
    return re.sub(r" +([,.;:!?])", r"\1", sentence)


def repaired(reply: str, request: str, model: Any = None, *, material: str = "", most: int = 4) -> str:
    """The reply without the slips. `material` is what it was written from: the page, the evidence, the conversation.

    Code is left alone, and so is a sentence about words or names.
    """
    text = str(reply or "")
    if not any(pattern.search(text) for _name, pattern in _ALPHABETS):
        return text
    blocks = [block if index % 2 else put_right(block) for index, block in enumerate(text.split("```"))]
    for index in range(0, len(blocks), 2):
        block = blocks[index]
        spans = slips(block, request, material)
        if not spans:
            continue
        for start, end in reversed(_sentences(block)):
            here = [(max(left, start) - start, min(right, end) - start) for left, right in spans if left < end and right > start]
            sentence = block[start:end]
            if not here or _ABOUT_WORDS.search(sentence):
                continue
            better = _again(sentence, model) if most > 0 else ""
            most -= 1
            block = block[:start] + (better or without(sentence, here)) + block[end:]
        blocks[index] = block
    return "```".join(blocks)


def _again(sentence: str, model: Any) -> str:
    """The same sentence written once more by the brain in one alphabet, or "" when it did not come out right."""
    if model is None:
        return ""
    from app.models.base import Message

    core, ending = sentence.rstrip(), sentence[len(sentence.rstrip()):]
    try:
        result = model.generate([
            Message("system", "You correct one sentence. A few characters of another alphabet slipped into it by mistake. Write the sentence again in the language of the rest of it, with the "
                              "right words in their place, and change nothing else. Give only the sentence."),
            Message("user", core)], temperature=0.0, max_tokens=min(400, 60 + len(core)))
    except Exception:
        log_swallowed(_log, "writing a sentence again without the letters that slipped in")
        return ""
    better = " ".join(str(result.content or "").split())
    if not better or not 0.6 * len(core) <= len(better) <= 1.6 * len(core) + 20 or any(pattern.search(better) for name, pattern in _ALPHABETS if name != _own(core)):
        return ""
    return better + ending
