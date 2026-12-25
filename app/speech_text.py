"""Replies as they should be heard: symbols said as words, long codes left out, cut at a sentence end.

A reply written for the screen ("BTC $83,560.00 · +1.12% 24 h · fees 2 sat/vB") reads badly aloud,
and cutting it at 240 characters stopped mid-word. This turns it into speech:
* $83,560.00 → "83,560 dollars"; +1.12% → "up 1.12 percent"; $3 – $5 → "3 dollars to 5 dollars";
* list bullets and separators (· ● ◆ ▲ → ✓) become pauses or words; each list line its own sentence;
* units: sat/vB, EH/s, km, "24 h" are said in full;
* web addresses, wallet addresses and transaction hashes become "a link", "an address", "a hash"; a file's path becomes its name;
  a bracketed source domain is left out;
* whole sentences only, up to the limit.
A plain sentence passes through unchanged.
"""
from __future__ import annotations

import re

from app.intent.emoji import for_speech
from app.maths_text import plain_math as plain_math, spoken_math    # plain_math: imported from here elsewhere

_URL = re.compile(r"https?://\S+")
#: Where a file lies is for the eye ("D colon backslash AI backslash data ..."); its name is said.
_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:\\(?:[^\\/:*?\"<>|\r\n]+\\)*(?P<name>[^\\/:*?\"<>|\r\n]*?\.[A-Za-z][A-Za-z0-9]{0,4}\b|[^\\/:*?\"<>|\s]*)")
_HASH = re.compile(r"\b(?:0x)?[0-9a-fA-F]{64}\b")
_ADDRESS = re.compile(r"\b0x[0-9a-fA-F]{20,63}\b|\bbc1[02-9ac-hj-np-z]{11,71}\b")
#: A bracketed web domain ("(eth.blockscout.com)") is a source note for the eye, not something to say.
_SOURCE = re.compile(r"\s?\((?:[^()]*,\s*)?[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|space|fi|gov|info)\)")
_MONEY = re.compile(r"(?P<sign>[-+]?)(?P<symbol>[$€£])(?P<whole>\d+(?:,\d{2,3})*)(?:\.(?P<cents>\d+))?(?P<scale>\s?[KMBT]\b)?")
_SIGNED_PCT = re.compile(r"(?<![\w.])(?P<sign>[+-])(?P<value>\d+(?:\.\d+)?)\s?%")
_PCT = re.compile(r"(?P<value>\d+(?:\.\d+)?)\s?%")
_RANGE = re.compile(r"(?P<a>\d[\d,.]*)\s?[–—-]\s?(?P<b>\d[\d,.]*)(?=\s|$|[%,.;)])")
_DASH_BETWEEN = re.compile(r"\s[–—]\s(?=[-+]?\d|minus|plus)")
_NEEDS_WORK = re.compile(r"[$€£%·•●○◆★☆✓✗▲▼→←↗×≈…|∩∪⇒∈²³]|https?://|0x[0-9a-fA-F]{8}|\b[0-9a-fA-F]{64}\b|sat/vB|EH/s"
                         r"|(?<=\d) (?:h|km|min|ms|s)\b")
UNITS = ((re.compile(r"\bsat/vB\b"), "sats per byte"), (re.compile(r"\bEH/s\b"), "exahashes per second"),
         (re.compile(r"(?<=\d) ?km\b"), " kilometres"), (re.compile(r"(?<=\d) h\b"), " hours"), (re.compile(r"(?<=\d) min\b"), " minutes"),
         (re.compile(r"(?<=\d) s\b"), " seconds"), (re.compile(r"(?<=\d) ms\b"), " milliseconds"), (re.compile(r"\bvs\.?(?=\s)"), "versus"),
         (re.compile(r"\be\.g\.\s?"), "for example "), (re.compile(r"\bi\.e\.\s?"), "that is "))
CURRENCY = {"$": "dollars", "€": "euros", "£": "pounds"}
SCALE = {"K": "thousand", "M": "million", "B": "billion", "T": "trillion"}
SYMBOLS = (("·", ","), ("•", ""), ("●", ""), ("○", ""), ("◆", ""), ("◇", ""), ("★", ""), ("☆", ""), ("✓", ""), ("✗", "failed"),
           ("▲", ""), ("▼", ""), ("→", " to "), ("←", ""), ("↗", ""), ("×", " times "), ("≈", "about "), ("…", "."), ("|", ","),
           ("∩", " and "), ("∪", " or "), ("⇒", ", so "), ("∈", " in "), ("²", " squared"), ("³", " cubed"))


def _money(match: re.Match[str]) -> str:
    whole = match["whole"]
    cents = match["cents"] or ""
    amount = whole if not cents or int(whole.replace(",", "") or 0) >= 100 or set(cents) == {"0"} else f"{whole}.{cents}"
    scale = SCALE.get((match["scale"] or "").strip(), "")
    sign = {"-": "minus ", "+": "plus "}.get(match["sign"], "")
    return f"{sign}{amount}{' ' + scale if scale else ''} {CURRENCY[match['symbol']]}"


def _words(line: str) -> str:
    line = _SOURCE.sub("", line)
    line = _URL.sub("a link", line)
    line = _HASH.sub("a hash", line)
    line = _ADDRESS.sub("an address", line)
    line = _MONEY.sub(_money, line)
    line = _SIGNED_PCT.sub(lambda match: f"{'up' if match['sign'] == '+' else 'down'} {match['value']} percent", line)
    line = _PCT.sub(lambda match: f"{match['value']} percent", line)
    line = _RANGE.sub(lambda match: f"{match['a']} to {match['b']}", line)
    line = _DASH_BETWEEN.sub(" to ", line)
    for pattern, words in UNITS:
        line = pattern.sub(words, line)
    for symbol, words in SYMBOLS:
        line = line.replace(symbol, words)
    line = re.sub(r"\s+([,.;:!?])", r"\1", line)
    line = re.sub(r"([,;:])\1+", r"\1", line)
    line = re.sub(r"\(\s*\)", "", line)
    return " ".join(line.split()).strip(" ,;:")


#: Lines written for the record, not for the ear: provenance and audit notes, research report scaffolding, sources.
#: Said aloud they made HAYAT sound like a machine reading its log ("12 asterisk 12 equals 144. Calculated locally
#: from your numbers." -- live voice test, 2026-11-12).
_FOR_THE_RECORD = re.compile(
    r"(?i)^\s*(?:calculated locally\b|worked out from\b|nothing was sent out\b|sources?:|reason:\s*\d+\s+validated|"
    r"important caveat:|how far to trust this|overall confidence:|confidence is low\b|\(\d+ other pages\b|"
    r"\[\d+\]\s|answer:\s*$|still unanswered:|how it works:\s*$|how the parts fit together:\s*$|"
    r"[-•]\s*only one source says|\?\s*only one source says|i finished looking up\b|(?:each one i counted|what i found), marked on a copy:)")


def for_the_ear(text: str) -> str:
    """A reply rewritten to be said: record-keeping lines left out, maths in words."""
    kept = []
    for line in str(text or "").splitlines():
        if _FOR_THE_RECORD.search(line):
            continue
        line = spoken_math(line)
        line = re.sub(r"^\s*[-•*]\s+", "", line)  # a list dash is not said
        line = re.sub(r"\s?\[\d+\](?:\s?\[\d+\])*", "", line)  # nor citation numbers: "[3]"
        line = re.sub(r"([$€£]\d[\d,.]*)\s?[-–]\s?(?=[$€£]\d)", r"\1 to ", line)  # "$5-$10" is a range
        # "12 * 12 = 144" -> "12 times 12 is 144".
        line = re.sub(r"(?<=\d)\s*[*×x]\s*(?=\d)", " times ", line)
        line = re.sub(r"(?<=\d)\s*÷\s*(?=\d)", " divided by ", line)
        line = re.sub(r"(?<=\d)\s*/\s*(?=\d)(?![\d/]*\d{4})", " divided by ", line)
        line = re.sub(r"(?<=[\d)])\s*=\s*(?=[\d(-])", " is ", line)
        kept.append(line)
    return "\n".join(kept)


def file_names(text: str) -> str:
    """Paths said by their file's name: "Saved to D:\\AI\\data\\report one.pdf." -> "Saved to report one.pdf."."""
    return _PATH.sub(lambda match: match["name"] or match[0][:1] + " drive", text)


def speakable(text: str, limit: int = 320) -> str:
    """The reply to say aloud: words for symbols, no codes, whole sentences up to about `limit` characters."""
    lines = [for_speech(line) for line in file_names(for_the_ear(text)).splitlines()]
    lines = [line for line in lines if line.strip()]
    if not lines:
        return ""
    if len(lines) == 1 and not _NEEDS_WORK.search(lines[0]) and len(lines[0]) <= limit:
        return lines[0].strip()  # a plain sentence passes through unchanged
    sentences = []
    for line in lines:
        line = _words(line)
        if line and line not in ("a link", "an address", "a hash"):  # a line that was only a code says nothing
            sentences.append(line if line[-1] in ".!?" else line + ".")
    value = re.sub(r",\s*\.", ".", " ".join(sentences))
    if len(value) <= limit:
        return value
    spoken: list[str] = []
    total = 0
    for sentence in re.split(r"(?<=[.!?])\s+", value):
        if spoken and total + len(sentence) + 1 > limit:
            break
        spoken.append(sentence)
        total += len(sentence) + 1
    result = " ".join(spoken)
    if len(result) > limit:
        result = result[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return result
