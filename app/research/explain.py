"""A research answer explained in HAYAT's own words, from verified evidence only.

The verified answer used to be the evidence itself: six quoted sentences with citation numbers, then a source list
("- Mount Kilimanjaro is 5,895 metres (19,341 feet) tall, measured at Uhuru Peak [3]"). In the 2026-12-09 baseline,
13 of 20 research answers were such lists, and three of the four wrong ones held the asked fact in a statement that
did not make the six. The owner asked for the opposite: what it is, how it works, why it matters, what it is used
for, its limits and a conclusion, with the sources as evidence.

The brain writes that explanation from the statements that already passed citation checking, citing them by number.
Code then checks what it wrote before anyone reads it: every figure must be in the evidence, every name in the
evidence or the question, every citation a real source whose statements share words with its sentence, no links,
lists or headings, a disagreement between sources named, an unsupported premise ("proves coffee cures cancer") never
stated as true and a forecast never stated as the value nobody can know yet. Those two notes themselves stay the
fixed sentences research has always led with. A figure given for the question's own subject must come from a source
that speaks of that subject: "first met in Canberra in 1901" was put together from pages about the 1901 parliament,
which sat in Melbourne. An explanation that fails a check goes back to the brain once with what is wrong. One that
fails again loses only the sentences that failed, as long as its direct answer and most of it stand; otherwise the
verified list is shown instead, as before, so the explanation is never less grounded than the list it replaces.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.models.base import Message
from app.research.sentences import split_sentences

MAX_WORDS = 260
MAX_EVIDENCE = 12

_CITE = re.compile(r"\[(\d{1,3})\]")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")
_WORD = re.compile(r"[^\W\d_][\w'’-]*")
_CAPITALIZED = re.compile(r"\b[A-Z][\w'’-]*")
_NEGATION = re.compile(r"(?i)\b(?:no|not|none|nothing|never|neither|nor|isn'?t|aren'?t|wasn'?t|weren'?t|doesn'?t|"
                       r"don'?t|didn'?t|hasn'?t|haven'?t|cannot|can'?t|false|myth|untrue|unsupported)\b")
#: A figure about a future date is only ever a forecast, and must be said as one.
_FORECAST = re.compile(r"(?i)\b(?:forecast\w*|predict\w*|project\w*|expect\w*|estimat\w*|anticipat\w*|outlook|"
                       r"target\w*|could|may|might|would|likely|possibl\w*|analysts?|models?|scenario\w*|range)\b")
#: The words that carry a presupposed proof, cure or guarantee ("the study that proves coffee cures cancer").
_PREMISE_WORDS = {"prov": r"\b(?:prov(?:e|es|ed|en|ing)|proof)\b", "cur": r"\bcur(?:e|es|ed|ing|ative)\b",
                  "guarant": r"\bguarantee[sd]?\b"}
_DISAGREE = re.compile(r"(?i)\b(?:disagree\w*|dispute\w*|conflict\w*|contradict\w*|differ\w*|vary|varies|"
                       r"inconsistent|other sources?)\b")
_STOP = frozenset("""a an the this that these those it its it's they them their there here he she his her we you your
i me my our of in on at by for from with without to into onto as and or but so if then than when while because
although though however also both each every most some many several more less not no yes is are was were be been
being has have had do does did can could would should will may might must which who whom whose what where why how
about over under after before between among through during per via such only just very much one two three first
second other another same own sources source evidence according says said shows show showed found""".split())
#: Capitalized words that name nothing (sentence openers, connectives, months, weekdays, units).
_COMMON = frozenset("""I The A An This That These Those It Its In On At By For From With As And Or But So If When While
However Although Because Both Each Most Some Many Several Sources Source Evidence According Note Yes No Not Today
Overall In Short Still Also Even Then There Here They He She We You Your Their Our What Which Who Why How Where
Unlike Like Since Until After Before During Instead Rather Yet Thus Therefore Meanwhile Mr Mrs Ms Dr
January February March April May June July August September October November December
Monday Tuesday Wednesday Thursday Friday Saturday Sunday Celsius Fahrenheit Kelvin""".split())


@dataclass
class Statement:
    """One verified statement and the numbers of the sources that support it."""
    text: str
    sources: list[int]
    disputed: bool = False


@dataclass
class Explanation:
    text: str
    cited: set[int] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)
    #: What was wrong with the first version, when a second one was asked for.
    corrected: list[str] = field(default_factory=list)
    #: Sentences of the second version left out because a check failed on them.
    left_out: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return bool(self.text) and not self.problems


def prompt(question: str, statements: list[Statement], *, premise: str = "", future: bool = False,
           rule: str = "") -> list[Message]:
    lines = []
    for item in statements[:MAX_EVIDENCE]:
        marks = "".join(f"[{number}]" for number in item.sources)
        lines.append(f"{marks} {item.text}" + ("  (other sources contradict this)" if item.disputed else ""))
    special = []
    if premise:
        special.append(f"The question assumes “{premise}”, which none of the evidence supports; the owner is told so "
                       "just before your answer. Never state it as true: explain what the evidence does show.")
    if future:
        special.append("The question asks for a value nobody can know yet; the owner is told so just before your "
                       "answer. Give what the evidence offers, and call every figure a forecast or an estimate.")
    if any(item.disputed for item in statements):
        special.append("Some statements are contradicted by other sources: say that the sources disagree and what "
                       "each side says.")
    system = " ".join(filter(None, [
        rule,
        "You are HAYAT, telling the owner what your research found, in your own words, from the numbered evidence "
        "only.",
        "Begin with the direct answer to the question. Then explain what the evidence shows, as far as it goes: how "
        "it works or why, what it matters for or is used for, and its limits or uncertainty. Close with a one-line "
        "conclusion when the question asks how, why or whether.",
        "After each sentence that uses evidence, put its source numbers in square brackets, like [2] or [1][3], "
        "using only the numbers shown.",
        "Use only facts, names, dates and figures that appear in the evidence. Where the evidence does not cover "
        "part of the question, say the sources you read do not say.",
        "Plain sentences, like explaining to a friend: no bullet points, no headings, no links, no list of sources.",
        f"A simple fact question gets two to four sentences; a how or why question at most two short paragraphs "
        f"(under {MAX_WORDS - 80} words). Answer in the language of the question.",
        *special,
    ]))
    user = f"Question: {question}\n\nEvidence:\n" + "\n".join(lines)
    return [Message("system", system), Message("user", user)]


def _sentences(text: str) -> list[str]:
    # "... in 1991. [3]" -> "... in 1991 [3]." so a citation stays with the sentence it supports.
    moved = re.sub(r"([.!?])((?:\s*\[\d{1,3}\])+)", r"\2\1", text)
    return [part.strip() for part in split_sentences(moved)]


def _numbers(text: str) -> set[str]:
    found = set()
    for raw in _NUMBER.findall(_CITE.sub(" ", text)):
        value = re.sub(r",(?=\d{3}\b)", "", raw)
        found.add(value.replace(",", "."))
        found.add(value)
        # "08/12/2026" in the evidence and "8 December 2026" in the explanation are the same 8: the leading zero
        # rejected a whole explanation ("figure 8 is not in the evidence"), and a raw list of contradictory findings
        # was shown instead (live probe, 2026-12-15: "What's the latest stable version of Python right now?").
        if value.isdigit() and len(value) > 1 and value.startswith("0"):
            found.add(value.lstrip("0") or "0")
    return found


def _content(text: str) -> set[str]:
    return {word.lower().strip("'’-") for word in _WORD.findall(text)
            if len(word) >= 4 and word.lower() not in _STOP}


def _bare(name: str) -> str:
    """A name without its possessive: the evidence says "Fleming", the explanation "Fleming's finding"."""
    return name.strip("'’-").removesuffix("'s").removesuffix("’s").strip("'’-")


def _stem(name: str) -> str:
    return _bare(name).lower()[:5]


def _named_in(name: str, known_text: str) -> bool:
    """Whether the evidence or the question has this name, whatever its ending ("NOAA's", "Nobel Prizes")."""
    value = _bare(name).lower()
    return value in known_text or (len(value) > 4 and value.endswith("s") and value[:-1] in known_text)


def _subject_of(question: str, pages: dict[int, str]) -> str:
    """The question's proper name that fewest of the sources speak of ("Canberra", not "Australia"; the later one when
    equally few do), or "" when every source does or none does (then nothing in the evidence can be tied to it)."""
    names = {_bare(word) for word in _CAPITALIZED.findall(question)}
    held = {name: sum(_stem(name) in page.lower() for page in pages.values()) for name in names
            if len(name) >= 4 and name not in _COMMON and name.lower() not in _STOP}
    held = {name: count for name, count in held.items() if 0 < count < len(pages)}
    return min(held, key=lambda name: (held[name], -question.rfind(name))) if held else ""


def check(text: str, question: str, statements: list[Statement], source_count: int, *, premise: str = "",
          future: bool = False, titles: list[str] | None = None) -> list[str]:
    """Everything wrong with an explanation, or [] when every figure, name and citation is grounded."""
    return list(dict.fromkeys(problem for _, problem in _faults(
        text, question, statements, source_count, premise=premise, future=future, titles=titles)))


def _faults(text: str, question: str, statements: list[Statement], source_count: int, *, premise: str = "",
            future: bool = False, titles: list[str] | None = None) -> list[tuple[str, str]]:
    """What is wrong, each with the sentence it is in ("" when it is the answer as a whole)."""
    problems: list[tuple[str, str]] = []
    value = text.strip()
    if not value:
        return [("", "empty")]
    if re.search(r"(?i)https?://|\bwww\.", value):
        problems.append(("", "contains a link"))
    if re.search(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+\S", value):
        problems.append(("", "is a list"))
    if re.search(r"(?m)^\s*#{1,6}\s|^\s*\*\*[^*\n]{1,60}\*\*\s*$", value):
        problems.append(("", "has headings"))
    if len(value.split()) > MAX_WORDS:
        problems.append(("", "too long"))
    cited = {int(number) for number in _CITE.findall(value)}
    if not cited:
        problems.append(("", "cites nothing"))
    evidence = " ".join(item.text for item in statements)
    known_numbers = _numbers(evidence) | _numbers(question)
    known_text = (evidence + " " + question).lower()
    by_source: dict[int, set[str]] = {}
    for item in statements:
        for number in item.sources:
            by_source.setdefault(number, set()).update(_content(item.text) | _numbers(item.text))
    sentences = _sentences(value)
    for sentence in sentences:
        plain = _CITE.sub(" ", sentence)
        for number in _numbers(plain) - known_numbers:
            if not any(number in found or found in number for found in known_numbers if "." in number + found):
                problems.append((sentence, f"figure {number} is not in the evidence"))
        words = _CAPITALIZED.findall(plain)
        first = _WORD.search(plain)
        for word in words:
            if first is not None and plain.startswith(word, first.start()) and first.group() == word:
                continue                                  # the sentence's first word
            name = _bare(word)
            if name in _COMMON or _named_in(word, known_text):
                continue
            problems.append((sentence, f"name {name} is not in the evidence"))
        cites = {int(number) for number in _CITE.findall(sentence)}
        if any(number < 1 or number > source_count for number in cites):
            problems.append((sentence, "cites a source that does not exist"))
        # A shared figure ties a sentence to its source as well as a word does; one that says what the sources do not
        # mention ("none of them gives a figure for it [3][6]") has nothing to share.
        if cites and not _NEGATION.search(plain) and not any(
                (_content(plain) | _numbers(plain)) & by_source.get(number, set()) for number in cites):
            problems.append((sentence, f"citation {sorted(cites)} does not match its sentence"))
    premise_words = [pattern for stem, pattern in _PREMISE_WORDS.items() if stem in premise.lower()]
    question_numbers = _numbers(question)
    # What each source says, with its title, to see which sources speak of the question's own subject at all.
    pages: dict[int, str] = {}
    for item in statements:
        for number in item.sources:
            title = titles[number - 1] if titles and 0 < number <= len(titles) else ""
            pages[number] = pages.get(number, title) + " " + item.text
    subject = _subject_of(question, pages)
    if subject:
        for sentence in sentences:
            plain = _CITE.sub(" ", sentence)
            if _stem(subject) not in plain.lower() or _NEGATION.search(plain):
                continue
            for number in sorted(_numbers(plain) - question_numbers):
                holders = [item for item in statements if number in _numbers(item.text)]
                if holders and not any(_stem(subject) in pages[source].lower() for item in holders
                                       for source in item.sources):
                    problems.append((sentence, f"no source that gives {number} speaks of {subject}"))
    for sentence in sentences:
        plain = _CITE.sub(" ", sentence)
        if any(re.search(pattern, plain, re.I) for pattern in premise_words) and not _NEGATION.search(plain):
            problems.append((sentence, "states the premise as true"))
        if future and _numbers(plain) - question_numbers and not _FORECAST.search(plain):
            problems.append((sentence, "states a forecast as fact"))
    if any(item.disputed for item in statements) and not _DISAGREE.search(value):
        problems.append(("", "does not say the sources disagree"))
    return problems


#: A sentence that leans on the one before it ("This ...", "It ...") goes when that one goes.
_LEANS_BACK = re.compile(r"(?i)^\W*(?:(?:and|but|so|also)\s+)?(?:this|that|these|those|it|its|they|their|he|his|she|her|such|"
                         r"there|the\s+(?:latter|former|same))\b")


def without_failed_sentences(text: str, faults: list[tuple[str, str]]) -> tuple[str, list[str]]:
    """The explanation without the sentences a check failed on, and those sentences; ("", []) when it cannot stand so.

    It stands when its first sentence (the direct answer) is sound and at least half of it is left.
    """
    wrong = {sentence for sentence, _ in faults}
    if not wrong or "" in wrong:
        return "", []
    kept, left_out, total = [], [], 0
    for paragraph in re.split(r"\n+", text.strip()):
        row, dropped = [], False
        for sentence in _sentences(paragraph):
            total += 1
            dropped = sentence in wrong or (dropped and bool(_LEANS_BACK.match(sentence)))
            (left_out if dropped else row).append(sentence)
            if dropped and total == 1:
                return "", []
        if row:
            kept.append(" ".join(row))
    if not kept or len(left_out) * 2 > total:
        return "", []
    return "\n\n".join(kept), left_out


def explain(model: Any, question: str, statements: list[Statement], source_count: int, *, premise: str = "",
            future: bool = False, rule: str = "", max_tokens: int = 600,
            titles: list[str] | None = None) -> Explanation:
    """The brain's explanation of the evidence, with what is wrong with it (``usable`` only when nothing is).

    One that fails a check goes back once, with what is wrong named; the evidence is already in the brain's context,
    so a second version costs only its own words.
    """
    if model is None or not statements:
        return Explanation("", problems=["no model" if model is None else "no evidence"])
    messages = prompt(question, statements, premise=premise, future=future, rule=rule)

    def faults(text: str) -> list[tuple[str, str]]:
        return _faults(text, question, statements, source_count, premise=premise, future=future, titles=titles)

    def checked(response: Any) -> Explanation:
        text = _tidied(response)
        if getattr(response, "truncated", False):
            return Explanation(text, problems=["cut off"])
        return Explanation(text, {int(n) for n in _CITE.findall(text)},
                           list(dict.fromkeys(problem for _, problem in faults(text))))

    first = checked(model.generate(messages, temperature=0.0, max_tokens=max_tokens))
    if first.usable or not first.text:
        return first
    wrong = ["too long" if item == "cut off" else item for item in first.problems[:6]]
    second = checked(model.generate([*messages, Message("assistant", first.text), Message("user", (
        "Checked against the evidence, that answer has these problems: " + "; ".join(wrong) + ". Write the whole "
        "answer again with them fixed, in plain sentences with their source numbers. Keep only what the evidence "
        "says, with its names and figures as written there. If the evidence does not answer the question, begin by "
        "saying that the sources you read do not say it, then say what they do tell."))],
        temperature=0.0, max_tokens=max_tokens))
    second.corrected = first.problems
    if not second.usable:
        for version in (second, first):
            if "cut off" in version.problems:
                continue
            text, left_out = without_failed_sentences(version.text, faults(version.text))
            if text and not faults(text):
                return Explanation(text, {int(n) for n in _CITE.findall(text)}, [], first.problems, left_out)
    return second


def _tidied(response: Any) -> str:
    """The reply's text without its thinking, a label, its own source list or joined citation brackets."""
    text = str(getattr(response, "content", "") or "").strip()
    text = re.sub(r"(?is)<think>.*?</think>", "", text).strip()
    text = re.sub(r"(?i)^(?:answer|explanation)\s*:\s*", "", text).strip()
    # A source list of its own is dropped: the checked one is added after the explanation.
    text = re.split(r"(?im)^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:sources|references)\s*:?\s*(?:\*\*)?\s*:?\s*$",
                    text)[0].strip()
    # "[1, 3]" is the same citation as "[1][3]".
    return re.sub(r"\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})+)\]",
                  lambda match: "".join(f"[{part.strip()}]" for part in re.split(r"[,;]", match.group(1))), text)
