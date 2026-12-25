"""Characters of another alphabet that slipped into a reply, put right sentence by sentence.

In a French translation of a page the brain wrote "8 pour cent des personnes测试结果 positives à la grippe" (live,
22 December 2026). The word is right, only in the wrong language. The sentence is written once more by the brain; if the
slip stays, the characters are taken out.

A word that belongs there is left alone: one in quotation marks or brackets, one in a request or a sentence about a
language or a name, and one that the request or the page HAYAT read holds itself.
"""
from __future__ import annotations

import logging
import re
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
    if not found or _ABOUT_WORDS.search(request):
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
    blocks = text.split("```")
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
