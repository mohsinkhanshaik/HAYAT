"""A reply told from memory is gone over once more, statement by statement, before it is said.

A brain writes a wrong year, name or side detail in the same voice as a right one. "Who was prime minister of Norway in
1955?" was answered rightly, and then "he served his third term from 1951 to 1955, then returned after the 1953 election",
which is nonsense; "Who scored the winning goal in the 1978 FA Cup Final?" was answered with a replay that never took place
(2026-12-22). Asked about its own finished sentences, "is every name, number, date and place in it right?", the same brain
tells most of these from the true ones (docs/facts-from-memory.md has the figures).

This reads a finished reply to a question about the world for the sentences that state a name, a figure or a date which
neither the question nor anything HAYAT read for it gave, and asks about all of them in one short question of one to two
seconds. What follows depends on what was asked:

* one fact ("who won ...?"): a side detail the brain does not stand by is left out; when it does not stand by the answer
  itself, that is said, and the assistant looks the question up instead where it may (app/assistant.py);
* an account of something ("tell me about Gotland"): when it is not sure of one of the sentences, the reply is compared with
  a few pages and put right (app/research/details.py). Offline the sentence is left out.

Talk, code, advice, stories and what came from pages, files or the owner is left alone and costs nothing.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from app.logging import log_swallowed
from app.research.sentences import split_sentences

if TYPE_CHECKING:
    from app.research.details import Told

_log = logging.getLogger(__name__)

#: Asked about at most this many statements of one reply, from the top.
MOST = 8
#: An account whose opening has a lower probability of "true", or most of whose sentences have, is doubted as a whole.
WRONG_BELOW = .3
#: A side detail below this is left out: of the ones measured, two in three were wrong, and a true one is missed less than a wrong one hurts.
LEAVE_OUT_BELOW = .5
#: The answer to a question for one fact is looked up below this.
DOUBT_BELOW = .5
#: An account is compared with pages when one of its sentences is below this, and in the Deep setting below the second figure.
COMPARE_BELOW, COMPARE_DEEP = .6, .9
#: A sentence it is this sure of stays out of the comparison: of 28 compared ones the six above it were all right as they stood.
SURE_ENOUGH = .95

_SYSTEM = "You check facts. Every name, number, date and place in a statement has to be right. You answer in JSON on one line."

#: What is asked is a fact, an account of a thing or a person, or whether something is so.
_ASKED = re.compile(r"""(?ix)^(?:
    (?:(?:tell|teach|remind)\s+(?:me|us)\s+)?(?:(?:a\s+(?:bit|little)|more|something|everything|briefly|all)\s+)?about\s |
    (?:explain|describe|name|list|summari[sz]e|define)\s |
    (?:who|whose|whom|what|when|where|which|why)(?:['’](?:s|re|d))?\s |
    (?:in|on|at|by|from|of|for|to|under|during)\s+(?:which|what|whom|whose)\s |
    how\s+(?:many|much|old|long|far|high|tall|big|large|deep|wide|fast|heavy|hot|cold|often|late|early|did|does|was|were|is|are|has|have|come)\s |
    (?:is|are|was|were|did|does|do|has|have|had)\s |
    (?:give\s+(?:me|us)\s+)?(?:(?:a|an|the|some|\d+|two|three|five|ten)\s+)?(?:[\w-]+\s+){0,2}(?:facts?|overview|summary|history|background|rundown|origins?|founders?|author|capital|population)\s+(?:of|about|on|behind)\s
)""")
#: Advice, opinions, wishes and pieces of writing are not facts told from memory.
_NOT_FACTS = re.compile(
    r"(?i)\b(?:should|shall|recommend\w*|suggest\w*|ideas?|advice|tips?|opinions?|favou?rites?|think|feel|imagine|pretend|suppose|assume|what\s+if|if|let['’]?s|"
    r"write|compose|draft|poems?|haikus?|jokes?|riddles?|lyrics|slogans?|taglines?|translate\w*|rewrite|rephrase|paraphrase|spell|rhymes?|recipes?|itinerary|"
    r"calculate|compute|solve|equation|puzzle|plan|schedule|script|function|regex|command)\b|\b(?:source|some|my|the|python|java\w*|html|sql)\s+code\b|\bcode\s+(?:for|to|that|which)\b|\bbest\s+(?:way|time|place|thing|option|choice)s?\b|\bstory\s+about\b")
#: The first sentence of the reply to these is the answer itself, also when it is one word ("RIX.").
_FOR_ONE_ANSWER = re.compile(r"(?i)^(?:who|whose|whom|what|which|when|where|(?:in|on|at|by|from|of|for|to|under|during)\s+(?:which|what|whom|whose)|how\s+(?:many|much|old|long|far|high|tall|big|large|deep|wide|fast|heavy|hot|cold|often))\b")
#: "What is a bloom filter?" is told in the brain's own words: only a name or a figure in it is worth asking about.
#: One of these wants a value, not an account: what the brain doubts is looked up, not put right sentence by sentence.
_FOR_A_VALUE = re.compile(r"(?i)^(?:when|where|which(?!\s+(?:\w+[^\Ws]s|\w*men|people|children|of)\b)|whose|whom|(?:in|on|at|by|from|of|for|to|under|during)\s+(?:which|what|whom|whose)|"
                          r"what\s+(?:year|date|day|time|month|age|size|number|colou?r|language|country|city)|how\s+(?:many|much|old|long|far|high|tall|big|large|"
                          r"deep|wide|fast|heavy|hot|cold|often))\b")
_FOR_A_MEANING = re.compile(r"(?i)^what(?:['’]s|\s+(?:is|are|was|were))\s+an?\s|\bmean(?:s|ing)?\b")
_LEAD = re.compile(r"(?i)^(?:tell|teach|give|show|remind)\s+(?:me|us)\s+")
#: The owner, HAYAT and what lies in front of them ("what is in this file?") are not the world's facts.
_OWN = re.compile(r"(?i)\b(?:i|my|mine|me|we|our|ours|you|your|yours|yourself|this|these|here|hayat)\b|(?<!\bthe\s)(?<!\bin\s)(?-i:\bus\b)")

_ABOUT_HAYAT = re.compile(r"(?i)\b(?:made|makes?|creat\w+|buil[dt]s?|develop\w*|invent\w*|wrote|owns?|runs?|is|about|by|of|for|with|behind|named|does|can|did|has|was)\s+hayat\b|"
                          r"\bhayat(?:['’]s|\s+(?:is|was|does|can|has|uses?|using|runs?|made|works?|knows?))\b")
#: "The oldest in the world", "won it three times": wrong as easily as a year.
_CLAIMS = re.compile(r"(?i)\b(?:first|second|third|last|only|largest|biggest|smallest|oldest|youngest|longest|shortest|tallest|highest|lowest|deepest|fastest|richest|"
                     r"number\s+one|once|twice|(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)(?:\s+times)?|dozens?|hundreds?|thousands?|millions?|billions?|half|one\s+of\s+the\s+\w+est)\b")

_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_MARKS = re.compile(r"\*\*|__|`|(?<!\w)[*_](?=\w)|(?<=\w)[*_](?!\w)")
#: "This made him ...": says nothing once the sentence before it is gone.
_RESTS_ON_IT = re.compile(r"(?i)^\W*(?:(?:and|but|so|also)\s+)?(?:this|that|these|those|such)\b")
_ASIDE = re.compile(r"^\s*\(.*\)\s*$")

UNSURE = "I'm not certain of that: it's from memory, and when I went over it again it didn't hold up."
OFFER = "Want me to look it up?"
#: In place of the offer, where nothing may be looked up or nothing was found.
CANT_LOOK = "I can't look it up while I'm offline, so check it before you rely on it."
NOTHING_FOUND = "I looked, but found no page that settles it, so check it before you rely on it."
LOOKING = "I'm looking it up now and will tell you what I find."


@dataclass
class Statement:
    text: str
    line: int
    spot: int
    item: bool = False                                                   # of a list that was asked for: marked, never taken out
    sure: float | None = None


@dataclass
class FactsCheck:
    """What going over one reply found."""
    text: str
    statements: list[Statement] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    #: The answer itself, when the brain does not stand by it: it is looked up.
    doubted: str = ""
    #: The word somebody had asked for in place of a guess was said (said_when_unsure).
    said_unsure: bool = False
    #: Items of a list the brain does not stand by. The list stays, with a note and an offer to look them up.
    marked: list[str] = field(default_factory=list)
    #: The account of something the brain is not sure of in places: what is taken to the pages, and how it is put together again.
    compare: "Told | None" = field(default=None, repr=False)
    milliseconds: float = 0.0

    @property
    def changed(self) -> bool:
        return bool(self.left_out or self.doubted or self.marked or self.said_unsure)

    @property
    def search(self) -> str:
        """What a "yes" to the offer looks up, when that is not the whole question again."""
        return self.marked[0] if len(self.marked) == 1 else ""

    @property
    def lowest(self) -> float | None:
        """How sure the brain is of the statement it is least sure of, of those that stayed."""
        kept = [item.sure for item in self.statements if item.sure is not None and item.text not in self.left_out]
        return min(kept) if kept else None

    def record(self) -> dict[str, object]:
        return {"checked": len(self.statements), "lowest": None if self.lowest is None else round(self.lowest, 2), "left_out": self.left_out,
                "doubted": self.doubted, "marked": self.marked, "ms": round(self.milliseconds, 1)}


#: "If you're not sure, say so", "if you don't know, answer UNKNOWN": what somebody wants to hear instead of a guess.
_IF_UNSURE = re.compile(
    r"(?i)\b(?:if|when(?:ever)?)\s+(?:you(?:['’]re|\s+are)\s+not\s+(?:\w+\s+)?(?:sure|certain)|you\s+are(?:n['’]?t)\s+(?:sure|certain)|you\s+(?:don['’]?t|do\s+not|can['’]?t|cannot)\s+"
    r"(?:really\s+|actually\s+)?(?:know|tell|be\s+sure)|unsure|in\s+doubt)\b[^.?!\n]*?\b(?:answer|reply|respond|say|write|put|tell\s+me|return)\s+(?:with\s+|just\s+|only\s+|simply\s+)*"
    r"(?P<word>[\"“‘'][^\"”’'\n]{2,40}[\"”’']|(?-i:[A-Z][A-Z' ]{1,30}[A-Z])|so|that|it|i\s+don['’]?t\s+know|not\s+sure|unknown|nothing)(?!\w)")
#: Sentences about how to answer, beside the question itself.
_BESIDE_IT = re.compile(
    r"(?i)^\W*(?:(?:please\s+)?(?:answer|reply|respond)\b(?!\s+(?:me\s+)?(?:who|what|when|where|which|why|how)\b)|(?:please\s+)?(?:do\s+not|don['’]?t|never)\s+(?:guess|make|invent|search|look|use)\b|"
    r"(?:just\s+)?be\s+(?:honest|careful|exact|precise|brief|sure)\b|(?:a\s+)?(?:wrong|false)\s+answers?\b|(?:if|when(?:ever)?)\s+(?:you|unsure|in\s+doubt)\b|when\s+you\s+are\s+done\b|"
    r"no\s+(?:guess\w*|tools?|explanations?)\b|(?:without|from)\s+(?:any\s+|your\s+)?(?:own\s+)?(?:tools?|memory|knowledge|searching|guessing)\b|(?:thanks?|thank\s+you|please)\W*$)")


def question_itself(question: str) -> str:
    """The question without what is said beside it about the answer: how sure, how long, in which form.

    "Who won the Tour de France in 1980? If you're not sure, say so." was gone over less carefully than the question alone (found on 28 December 2026)."""
    from app.answers import closing_lines

    text = str(question or "").strip()
    if closing_lines(text):
        text = re.split(r"(?i)\n\s*\n(?=[^\n]*\b(?:end|finish|close|conclude)\s+(?:(?:your|the)\s+)?\w*\s*with\b)", text)[0]
    parts = [part.strip() for line in text.splitlines() for part in split_sentences(line) if part.strip()]
    kept = [re.sub(r"(?i)^question\s*:\s*", "", part) for part in parts if not _BESIDE_IT.match(part)]
    return " ".join(kept) if kept and len(kept) < len(parts) or len(kept) == 1 else text


def said_when_unsure(question: str) -> str | None:
    """The word somebody wants to hear instead of a guess: "UNKNOWN"; "" for "say so"; None when they said nothing about it."""
    found = _IF_UNSURE.search(str(question or ""))
    if found is None:
        return None
    word = found["word"].strip("\"“”‘’'").strip()
    return "" if word.casefold() in {"so", "that", "it", "nothing"} else word


def _in_their_word(answer: str, word: str, question: str, sure: float | None) -> str:
    """The reply that says the word they asked for, with the closing lines they asked for."""
    from app.answers import closing_line, closing_lines

    lines = []
    for line in closing_lines(question):
        name = line.split(":", 1)[0].strip()
        if re.search(r"(?i)confidence|certain|sure", name):
            lines.append(f"{name}: {round(100 * (1 - (sure or 0)))}")
        else:
            lines.append(f"{name}: {word}" if re.search(r"(?i)answer|result", name) else closing_line(line, answer) or f"{name}: {word}")
    return "\n".join(lines) or word


def asks_facts(question: str) -> bool:
    """Whether the question asks for facts about the world, which a page could state."""
    from app.answers import asks_how_it_goes
    from app.research.quick_fact import plainly

    question = question_itself(question)
    text = plainly(question)
    if _ABOUT_HAYAT.search(str(question)) or asks_how_it_goes(question):
        return False
    return (2 <= len(text.split()) <= 30 and "\n" not in str(question).strip() and not re.search(r"https?://|[{}<>`=\\]", text)
            and bool(_ASKED.match(f"{text} ")) and not _NOT_FACTS.search(text) and not _OWN.search(_LEAD.sub("", text)))


def _details(sentence: str, question: str) -> set[str]:
    """The figures and names a sentence states that the question didn't have, and "the oldest" or "three times"."""
    from app.research.quick_fact import values_in

    figures, names = values_in(sentence, question)
    asked = question.casefold()
    return figures | names | {said for match in _CLAIMS.finditer(sentence) if (said := match.group().casefold()) not in asked}


#: A figure somebody gives, not the year something happened in ("the World Cup in 1966").
_FIGURE = re.compile(r"(?<![\w.])(?!(?<![£$€¥₹])(?:1[4-9]|20)\d\d(?![\d,.]\d|\s*(?:[%£$€]|(?:pounds?|euros?|dollars?|rupees?|[gmkt]b|km|kg|m|miles?|met(?:re|er)s?|calories|kcal|watts?|k?wh|hours?|minutes?|people|per|a\s+(?:month|year|week))\b)))\d[\d,]*(?:\.\d+)?")
#: Months to years, weeks to days, hours to minutes, parts to per cent.
_FACTORS = (2.0, 4.0, 7.0, 12.0, 24.0, 30.0, 52.0, 60.0, 100.0, 365.0, 1000.0)


def worked_out(figures: set[str], said: Sequence[str]) -> set[str]:
    """Those of ``figures`` that are the sum, difference, product, quotient or share of figures in what the owner has just said.

    "Lumo is $10.65 a month for 5 GB ... how much does each one cost per GB?" was answered $2.13, rightly. Nothing in the
    talk says 2.13, so it was taken for a figure from memory, doubted, and the whole question went to a web search, which
    came back with the price of storage (field exam, 23 December 2026).
    """
    given = {float(number.replace(",", "")) for text in list(said)[-4:] for number in _FIGURE.findall(text)}
    if not given or len(given) > 12:
        return set()
    left, found = {figure: figure.replace(",", "") for figure in figures if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", figure)}, set()
    for _again in range(3):                                                # what was worked out a sentence earlier is worked with in the next
        results = {result for one in given for other in given if one != other for result in (one + other, abs(one - other), one * other, *((one / other, one / other * 100, abs(one - other) / other * 100) if other else ()))}
        results |= {result for one in given for factor in _FACTORS for result in (one * factor, one / factor)}
        # Rounded as it is written; a figure of one digit has to come out exactly, or anything would give it.
        new = {figure for figure, plain in left.items() if any(abs(result - float(plain)) <= (.5001 * 10 ** -len(plain.partition(".")[2]) if len(plain) > 1 else 1e-9) for result in results)}
        if not new:
            break
        found |= new
        given |= {float(left.pop(figure)) for figure in new}
    return found


def _given(details: set[str], known: str) -> bool:
    return bool(known) and all(re.search(rf"(?<![\w.]){re.escape(detail.casefold())}(?!\w)", known) for detail in details)


def calculated_in(figures: set[str], printed: str) -> set[str]:
    """Those of ``figures`` that a program printed for this answer, as it printed them or rounded.

    "What is 2155922 to the power 3350410, modulo 357553?" was calculated, 290473, and rightly told. Then the figure was taken for one from memory, doubted,
    looked up on the web and told with "I'm not certain of that" (sealed exam, 28 December 2026)."""
    results = {float(number.replace(",", "")) for number in _FIGURE.findall(str(printed or "")[-20_000:])}
    found = set()
    for figure in figures:
        plain = figure.replace(",", "").rstrip("%")
        if results and re.fullmatch(r"\d+(?:\.\d+)?", plain):
            step = .5001 * 10 ** -len(plain.partition(".")[2])
            if any(abs(result - float(plain)) <= step or abs(result * 100 - float(plain)) <= step for result in results):
                found.add(figure)
    return found


#: How one figure stands to another, and words that point at one of the things spoken of.
_TIMES = {"twice": 2, "half": 2, **{f"{word} times": number for number, word in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}}
_POINTS = frozenset({"first", "second", "third", "last"})


def compared_in(claims: set[str], figures: set[float]) -> set[str]:
    """Those of ``claims`` that say how two of these figures stand to each other: "nearly twice as much", after 1.29 and 2.46.

    That sentence was taken for one from memory, although a program had printed both prices, and "how much does each one cost per GB?" went to a web search
    that came back with the price of cloud storage (28 December 2026)."""
    return {claim for claim in claims if (times := _TIMES.get(" ".join(claim.split()))) and any(
        other and .8 <= one / other / times <= 1.25 for one in figures for other in figures)}


def _numbers(texts: Iterable[str]) -> set[float]:
    return {float(number.replace(",", "")) for text in texts for number in _FIGURE.findall(str(text))}


def _read(answer: str, question: str, context: str, *, one_answer: bool, leave: Sequence[str] = (), said: Sequence[str] = (), printed: str = "") -> tuple[list[tuple[str, list[str]]], list[Statement]]:
    """The reply's lines as (mark of a list item, sentences), and the statements to ask about."""
    lines: list[tuple[str, list[str]]] = []
    found: list[Statement] = []
    known = f"{question}\n{context}".casefold()
    details = _details(" ".join(str(answer or "").split()), question)
    follows = (worked_out(details, [*said, question]) if said else set()) | (calculated_in(details, printed) if printed else set())
    if follows:
        follows |= compared_in(details, _numbers(follows) | _numbers([str(answer or "")]) & _numbers([*said, question]))
    fenced = False
    for number, raw in enumerate(str(answer or "").split("\n")):
        if raw.strip().startswith("```"):
            fenced = not fenced
        if fenced or not raw.strip() or raw.strip().startswith(("```", "|", "#", ">")) or any(raw.strip() in note for note in leave):
            lines.append((raw, []))
            continue
        bullet = _BULLET.match(raw)
        lead = bullet.group() if bullet else ""
        sentences = [part.strip() for part in split_sentences(raw[len(lead):]) if part.strip()]
        lines.append((lead, sentences))
        for spot, sentence in enumerate(sentences):
            bare = " ".join(_MARKS.sub("", sentence).split())
            details = _details(bare, question)
            if details & follows:
                details -= _POINTS                                           # "the first costs 1.29, the second 2.46": of the two they named
            answers = one_answer and not any(sentences for _, sentences in lines[:-1]) and spot == 0 and not lead and len(bare.split()) <= 30
            if bare.endswith("?") or _ASIDE.match(bare) or not (details or answers) or details and context and _given(details - follows, known):
                continue
            found.append(Statement(bare, number, spot, item=bool(lead)))
    return lines, found[:MOST]


def judged(model: Any, question: str, statements: list[str], *, before: str = "") -> list[float | None]:
    """How sure the brain is that every detail of each statement is right, 0 to 1; None for a model that cannot be asked."""
    ask = getattr(model, "sure_of", None)
    if not callable(ask) or not statements:
        return [None] * len(statements)
    from app.models.base import Message

    asked = f"Someone asked: {before}\nThen they asked: {question}" if before else f"Someone asked: {question}"
    keys = [str(number) for number in range(1, len(statements) + 1)]
    if len(statements) == 1:
        text = (f"{asked}\nThe reply said: {statements[0][:500]}\nCheck each name, number, date and place in the reply against what you know. Is every one of them right? "
                'Answer on one line as JSON: {"1": true} or {"1": false}.')
    else:
        shown = "\n".join(f"{key}. {statement[:500]}" for key, statement in zip(keys, statements))
        text = (f"{asked}\nThe reply said:\n{shown}\nCheck each name, number, date and place in every numbered sentence against what you know. For each sentence: is every one of them right? "
                "Answer on one line as JSON: {" + ", ".join(f'"{key}": true or false' for key in keys) + "}")
    said = ask([Message("system", _SYSTEM), Message("user", text)], keys)
    return [said.get(key) for key in keys]


def check(answer: str, question: str, model: Any, *, context: str = "", before: str = "", leave: Sequence[str] = (), said: Sequence[str] = (), printed: str = "") -> FactsCheck:
    """``answer`` without the side details its writer does not stand by, and whether it stands by the answer itself.

    ``context`` is what the owner said and gave and what HAYAT read for this answer: a statement made of that is not told
    from memory. ``before`` is the question before this one, for one that leans on it ("and when did he die?"). ``leave``: what
    HAYAT itself added to the reply ("I can't confirm that ... exists"), which is not the brain's to judge. ``said``: the owner's last
    messages, whose figures the reply may have worked with (worked_out). ``printed``: what programs printed for this answer (calculated_in).
    """
    started = time.perf_counter()
    result = FactsCheck(answer)
    if not answer or not callable(getattr(model, "sure_of", None)) or not asks_facts(question):
        return result
    from app.research.quick_fact import plainly, single_fact

    from app.answers import closing_line, closing_lines

    # "CONFIDENCE: 95", at the end because it was asked for, is no fact of the world: it was left out as a figure nobody stands by (found on 29 December 2026).
    leave = [*leave, *(line for wish in closing_lines(question) if re.search(r"(?i)confidence|certain|sure", wish.split(":", 1)[0]) and (line := closing_line(wish, answer)))]
    whole, question = question, question_itself(question)
    bare = _LEAD.sub("", plainly(question))
    one = bool(single_fact(question)) or bool(_FOR_A_VALUE.match(bare))
    lines, statements = _read(answer, question, context, one_answer=one or bool(_FOR_ONE_ANSWER.match(bare)) and not _FOR_A_MEANING.search(bare), leave=leave, said=said, printed=printed)
    if not statements:
        return result
    try:
        sure = judged(model, question, [item.text for item in statements], before=before)
    except Exception:
        log_swallowed(_log, "going over the facts of a reply once more")
        return result
    for item, value in zip(statements, sure):
        item.sure = value
    result.statements = statements
    low = [item for item in statements if item.sure is not None and item.sure < WRONG_BELOW]
    main = statements[0]
    opens = not main.item and main.line == next((number for number, (_, sentences) in enumerate(lines) if sentences), -1) and main.spot <= 1
    if main.sure is not None and opens and (main.sure < (DOUBT_BELOW if one else WRONG_BELOW)) or len(low) * 2 > len(statements) and len(low) > 1:
        result.doubted = main.text if main.sure is not None and main.sure < DOUBT_BELOW else low[0].text
        if word := said_when_unsure(whole):                                  # they named what they want to hear then: no guess, no search, no offer
            result.doubted, result.said_unsure = "", True
            result.text = _in_their_word(answer, word, whole, main.sure)
            result.milliseconds = (time.perf_counter() - started) * 1000
            return result
    # Beside the answer to a question for one fact the items of a list are side details too: "Chan Chan Tunnel, Peru - 106 km" stood under the
    # Gotthard Base Tunnel (22 December 2026). Where a list is the answer, it stays, with a note.
    side = [item for item in statements if item.sure is not None and item.sure < LEAVE_OUT_BELOW and (not item.item or one and opens) and not (item is main and opens)]
    if side:
        result.left_out = [item.text for item in side]
        result.text = _rewritten(lines, {(item.line, item.spot): "" for item in side}) or answer
    if not one and not any(item.item for item in statements) and any(item.sure is not None and item.sure < COMPARE_DEEP for item in statements):
        result.compare = _to_the_pages(question, lines, statements)
    if result.doubted:
        result.text = f"{result.text.rstrip()}\n\n{UNSURE} {OFFER}"
    elif marked := [item.text for item in low if item.item and item.text not in result.left_out]:
        result.marked = marked
        result.text = (f"{result.text.rstrip()}\n\nI'm not certain of {'this one' if len(marked) == 1 else 'these'}: "
                       f"{'; '.join(text.rstrip('.') for text in marked)}. {OFFER if len(marked) == 1 else OFFER.replace(' it ', ' them ')}")
    result.milliseconds = (time.perf_counter() - started) * 1000
    return result


def _to_the_pages(question: str, lines: list[tuple[str, list[str]]], statements: Sequence[Statement]) -> Told:
    """The sentences that are compared: the opening and those the brain is least sure of, in the order they were said."""
    from app.research.details import MOST as COMPARED, Told, subject_of

    judged_ones = [item for item in statements if item.sure is not None]
    least = sorted((item for item in judged_ones[1:] if (item.sure or 0) < SURE_ENOUGH), key=lambda item: item.sure or 0)[:COMPARED - 1]
    chosen = [item for item in judged_ones if item is judged_ones[0] or item in least]
    # One too many to compare, and not stood by either: it doesn't come back with the reply.
    gone = {(item.line, item.spot): "" for item in judged_ones if item not in chosen and (item.sure or 0) < LEAVE_OUT_BELOW}
    places = {(item.line, item.spot) for item in chosen} | set(gone)
    others = tuple(" ".join(_MARKS.sub("", sentence).split()) for number, (_, sentences) in enumerate(lines)
                   for spot, sentence in enumerate(sentences) if (number, spot) not in places)

    def rebuilt(changes: Mapping[int, str]) -> str:
        return _rewritten(lines, gone | {(chosen[place].line, chosen[place].spot): text for place, text in changes.items()})

    return Told(question, subject_of(question), tuple(item.text for item in chosen), tuple(float(item.sure or 0) for item in chosen), rebuilt, others)


def _rewritten(lines: list[tuple[str, list[str]]], changes: Mapping[tuple[int, int], str]) -> str:
    """The reply with other sentences at these places; "" takes one out, and with it what only rested on it."""
    out: list[str | None] = []
    for number, (lead, sentences) in enumerate(lines):
        if not sentences:
            out.append(lead)
            continue
        kept, leaning = [], False
        for spot, sentence in enumerate(sentences):
            sentence = changes.get((number, spot), sentence)
            if not sentence or leaning and _RESTS_ON_IT.match(sentence):
                leaning = True
                continue
            leaning = False
            kept.append(sentence)
        out.append(lead + " ".join(kept) if kept else None)
    _close_ranks(lines, out)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in out if line is not None)).strip()


def _close_ranks(lines: list[tuple[str, list[str]]], out: list[str | None]) -> None:
    """What stands around the items that went: the line that led to a list with nothing left goes too, a numbered list counts on."""
    leads = 0
    before = None                                                          # the last line with words that is no item
    items: list[int] = []
    for number in range(len(lines) + 1):
        lead, sentences = lines[number] if number < len(lines) else ("", ["end"])
        if not sentences and not lead.strip():
            continue
        if lead and sentences:
            items.append(number)
            continue
        if items and all(out[item] is None for item in items) and before is not None and str(out[before] or "").rstrip(" *_").endswith(":"):
            text = str(out[before])
            last = split_sentences(text)[-1]
            out[before] = text[:text.rfind(last)].rstrip() or None         # "It is 57 km long. A few others:" keeps its first sentence
        numbered = [item for item in items if re.match(r"\s*\d+[.)]", lines[item][0])]
        if numbered and any(out[item] is None for item in numbered):
            leads = int(re.search(r"\d+", lines[numbered[0]][0])[0])
            for item in numbered:
                if out[item] is not None:
                    out[item] = re.sub(r"\d+", str(leads), str(out[item]), count=1)
                    leads += 1
        before, items = number, []


def remembered(model: Any, question: str) -> str:
    """One or two sentences from memory for a question no page answered, or "" when the brain does not stand by them."""
    if not callable(getattr(model, "sure_of", None)):
        return ""
    from app.models.base import Message

    try:
        said = model.generate([Message("system", "You answer from memory in one or two short sentences, with only what you are certain of. If you don't know it, write only NOT KNOWN."),
                               Message("user", question)], temperature=0.0, max_tokens=120).content.strip()
        if not said or re.search(r"\bNOT KNOWN\b|(?i:\bi(?:'m| am) not (?:sure|certain)|\bi don['’]t (?:know|have))", said):
            return ""
        parts = [" ".join(_MARKS.sub("", part).split()) for part in split_sentences(said) if part.strip()][:3]
        sure = judged(model, question, parts)
    except Exception:
        log_swallowed(_log, "asking what the brain itself knows after a search that found nothing")
        return ""
    if not parts or sure[0] is None or sure[0] < .8:
        return ""
    return " ".join(part for part, value in zip(parts, sure) if value is not None and value >= .8)
