"""The doubtful details of a reply told from memory are compared with pages and put right.

"Tell me about Jan Kodeš, the tennis player." was answered from memory with a sound outline and wrong details: the French Open "in 1973 and
1974" (it was 1970 and 1971), two Australian finals that were American ones. Going over its own reply (app/from_memory.py) the brain was not
sure of exactly these sentences. Looking the whole question up instead gave a worse answer than its memory: of a dozen pages about the
Antikythera mechanism the research kept one sentence, that it had thirty gears (2026-12-22).

So the reply stays, and only the sentences in doubt are taken to the pages:

1. the subject, and the subject with the words of these sentences, are searched at the same time;
2. of three or four pages the lines that speak of these sentences are taken;
3. the brain writes each sentence again as the pages have it, with the numbers of the pages, or says that they don't have it;
4. code checks that every name and figure of the new sentence stands in the lines;
5. the brain checks that none of them was moved from one thing to another, and what fails is written once more.

What the pages confirm or correct goes back to its place with its sources; what no page has is left out (app/assistant.py).
"""
from __future__ import annotations

import logging
import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from app.from_memory import WRONG_BELOW
from app.models.base import Message
from app.research.models import Claim, ClaimStatus, ResearchResult, SupportType
from app.research.quick_fact import NOT_THERE, Page, _CITE, _FILLER, _read, _search, _stems, pages_to_read, plainly, written_here
from app.research.sentences import split_sentences

_log = logging.getLogger(__name__)

#: How many pages the brain is given, and how much of each.
SHOWN = 4
LINES_OF_A_PAGE = 620
#: At most this many sentences are compared at once.
MOST = 5
#: A new sentence is written once more below this certainty that it says of nothing what the pages say of something else. Of 21 sentences
#: with such a mix-up 19 came below it, of 36 right ones 2 (docs/facts-from-memory.md).
OF_THE_SAME = .7
#: A sentence no page has stays when the brain is this sure of it, and is left out otherwise.
STAYS_FROM = .8

_ASKS_ABOUT = re.compile(
    r"(?i)^(?:(?:tell|teach|remind)\s+(?:me|us)\s+)?(?:(?:a\s+(?:bit|little)|more|something|everything|briefly|all)\s+)?about\s+|"
    r"^(?:explain|describe|define|summari[sz]e)\s+(?:to\s+me\s+)?|"
    r"^(?:who|what)(?:['’]s|\s+(?:is|are|was|were))\s+|"
    r"^(?:give\s+(?:me|us)\s+)?(?:(?:a|an|the|some)\s+)?(?:[\w-]+\s+)?(?:facts?|overview|summary|history|background|rundown)\s+(?:of|about|on)\s+")


@dataclass(frozen=True)
class Told:
    """A reply told from memory that is taken to the pages."""
    question: str
    subject: str
    #: Its sentences that state a fact, the opening first, and how sure the brain is of each.
    sentences: tuple[str, ...]
    sure: tuple[float, ...]
    #: The whole reply with other sentences at these places; "" leaves one out.
    rebuilt: Callable[[Mapping[int, str]], str] = field(repr=False, compare=False)
    #: Its other sentences, which stay as they are.
    others: tuple[str, ...] = ()


def subject_of(question: str) -> str:
    """What a question asks about, as it is searched: "Jan Kodeš, the tennis player" for "Tell me about Jan Kodeš, the tennis player."."""
    text = plainly(question)
    text = _ASKS_ABOUT.sub("", text, count=1)
    return re.sub(r"(?i)^(?:the|an?)\s+", "", text).strip(" ,.;:?!") or plainly(question)


def _searches(subject: str, statements: Sequence[str]) -> list[str]:
    """The subject alone, and with the words the sentences in doubt are about, without their figures: these may be wrong."""
    from app.identity import IDENTITY

    known = _stems(subject) | _stems(f"{IDENTITY.owner} {IDENTITY.owner_short}")                  # a reply that says somebody's name is not about them
    counted: Counter[str] = Counter()
    for statement in statements:
        for word in dict.fromkeys(re.findall(r"[^\W\d_][\w'’-]{3,}", statement)):
            if word.lower() not in _FILLER and not (_stems(word) & known) and _stems(word):
                counted[word] += 1 + (word[0].isupper())
    words = [word for word, _ in counted.most_common(5)]
    return [subject, f"{subject} {' '.join(words)}"] if words else [subject]


def lines_for(text: str, title: str, subject: str, statements: Sequence[str], most: int = LINES_OF_A_PAGE) -> list[str]:
    """The lines of a page that speak of these statements, a share for each, in the page's order, and how the page introduces its subject."""
    parts: list[str] = []
    for line in str(text or "").splitlines():
        line = " ".join(line.split())
        if line:
            parts.extend(piece.strip() for piece in split_sentences(line)) if len(line) > 240 else parts.append(line)
    if not parts:
        return []
    stems = [_stems(part) for part in parts]
    seen = Counter(stem for words in stems for stem in words)
    known = _stems(subject)
    taken: dict[int, None] = {}
    first = next((place for place, words in enumerate(stems[:60]) if len(words & known) >= max(1, len(known) // 2) and len(parts[place].split()) >= 9), None)
    if first is not None:
        taken[first] = None
    share = max(220, most // max(1, len(statements)))
    for statement in statements:
        wanted = _stems(statement) - known
        figures = set(re.findall(r"\d[\d,.]*\d|\d", statement))
        scored = []
        for place, words in enumerate(stems):
            shared = wanted & words
            if not shared:
                continue
            # A word that stands on every line of the page says little about which line is meant.
            score = sum(1 / (1 + .25 * (seen[stem] - 1)) for stem in shared)
            score += .4 * bool(figures and re.search(r"\d", parts[place])) + .3 * bool(words & known) - max(0, len(parts[place]) - 350) / 350
            scored.append((score, place))
        length = 0
        for score, place in sorted(scored, key=lambda item: (-item[0], item[1])):
            if length >= share or score < .6:
                break
            if place not in taken:
                taken[place] = None
                length += len(parts[place])
                if len(parts[place]) < 60 and place + 1 < len(parts) and place + 1 not in taken:          # a heading or a row's name: what follows belongs to it
                    taken[place + 1] = None
                    length += len(parts[place + 1])
    lines, last = [], None
    for place in sorted(taken):
        if last is not None and place > last + 1:
            lines.append("…")
        lines.append(parts[place][:420])
        last = place
    return lines


@dataclass
class Details:
    """The statements as the pages have them: by their place in the list that was asked about, "" for one no page has."""
    said: dict[int, str] = field(default_factory=dict)
    pages: list[Page] = field(default_factory=list)
    searches: list[dict[str, Any]] = field(default_factory=list)
    considered: list[Any] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def prompt(question: str, statements: Sequence[str], pages: Sequence[Page], today: date, *, rule: str = "", others: Sequence[str] = ()) -> list[Message]:
    from app.research.explain import spoken_date

    system = (f"{rule} You put the sentences of a reply right with pages that were read a moment ago. Today is {spoken_date(today)}. "
              "For every numbered sentence write one line: its number, the sentence as it is true by the pages, and the numbers of the pages it stands on, like [2] or [1][3]. "
              "What is right stays as it was worded. What the pages say otherwise is replaced by what they say. A detail they don't have is dropped, and the rest of the sentence stays. "
              "A name, year or deed the pages give for something else never takes the place of a wrong one: the wrong one is dropped. "
              "The new sentence is not longer than the old one, is never copied from a page, and never speaks of the pages, of the old sentence or of a correction. "
              "Example: with pages that say “born in Lyon in 1901” [1] and “the author of 14 novels” [2], “She was born in Paris in 1901, wrote forty novels and died in Rome.” "
              "becomes “1. She was born in Lyon in 1901 and wrote 14 novels [1][2].” "
              f"Only when the pages have nothing at all about what a sentence tells, write its number and {NOT_THERE}. Write nothing besides these lines.").strip()
    shown = "\n\n".join(f"[{number}] {page.source.title[:120]} ({page.site})\n" + "\n".join(page.lines) for number, page in enumerate(pages, 1))
    said = "\n".join(f"{number}. {statement}" for number, statement in enumerate(statements, 1))
    rest = "\n".join(f"- {sentence}" for sentence in _within(others, 900))
    rest = f"\n\nThe rest of the reply, which stays (never say again what it says):\n{rest}" if rest else ""
    return [Message("system", system), Message("user", f"The question was: {question}\n\nPages:\n{shown}{rest}\n\nSentences to check:\n{said}")]


def _within(sentences: Sequence[str], most: int) -> list[str]:
    """The first of these that fit into so many characters."""
    taken: list[str] = []
    for sentence in sentences:
        if sum(map(len, taken)) + len(sentence) > most:
            break
        taken.append(sentence)
    return taken


#: A name of two words or more: "European Capital of Culture", "French Open".
_NAME = re.compile(r"\b[A-ZÀ-Þ][\w'’-]*(?:\s+(?:(?:of|the|de|la|du|von|van|and|for|in)\s+){0,2}[A-ZÀ-Þ][\w'’-]*)+")


def said_already(new: str, old: str, others: Sequence[str], subject: str = "") -> str:
    """What a new sentence tells that another sentence of the reply tells too, or "".

    "... and served as European Capital of Culture 2019" was written for a sentence about Plovdiv's economy; two sentences on, the reply had
    "Plovdiv was the European Capital of Culture in 2019" (22 December 2026)."""
    figures = set(re.findall(r"\d[\d,.]*\d|\d", _CITE.sub("", new))) - set(re.findall(r"\d[\d,.]*\d|\d", old))
    known = _stems(subject)
    for name in dict.fromkeys(_NAME.findall(new)):
        if name in old or _stems(name) <= known:
            continue
        for sentence in others:
            if name in sentence and any(re.search(rf"(?<![\d,.]){re.escape(figure)}(?![\d]|[,.]\d)", sentence) for figure in figures):
                return name
    return ""


_LINE = re.compile(r"^\W*(\d{1,2})[.):]\s*(.+)$")
_HALF_A_SPAN = re.compile(r"\s*\(\s*(?:[–—-]\s*[^()\d]{0,20}\d{3,4}|[^()\d]{0,20}\d{3,4}\s*[–—-])\s*\)")
_EDITOR = ("Another editor checks your sentences against the pages: is every name, figure, date and deed in it said of the very same person, thing or year on the pages? "
           'Answer for every sentence with one JSON object on one line, true when it is, like {"1": true}.')
_MIXED_UP = "the pages say part of it of another person, thing, place or year"


def _mixed_up(model: Any, talk: list[Message], places: Sequence[int]) -> set[int]:
    """The sentences just written that give to one thing what the pages say of another.

    "The Bartered Bride, which was a notable success at its premiere in 1866": every name and figure stands on the page, of another opera
    (22 December 2026). The pages are in this conversation already, so the question takes about a second."""
    ask = getattr(model, "sure_of", None)
    if ask is None or not places:
        return set()
    sure = ask([*talk, Message("user", _EDITOR)], [str(place + 1) for place in places])
    talk += [Message("user", _EDITOR), Message("assistant", "{" + ", ".join(f'"{number}": {str(value >= .5).lower()}' for number, value in sure.items()) + "}")]
    return {place for place in places if sure.get(str(place + 1), 1.0) < OF_THE_SAME}


def compared(model: Any, question: str, statements: Sequence[str], pages: Sequence[Page], today: date, *, rule: str = "",
             others: Sequence[str] = ()) -> tuple[dict[int, str], list[str]]:
    """Each statement as the pages have it, and why one of them was not taken."""
    from app.research.explain import Statement, _faults, _tidied, spoken_date

    evidence = [Statement(" ".join([page.source.title, *page.lines]), [number]) for number, page in enumerate(pages, 1)]
    titles = [page.source.title for page in pages]
    said: dict[int, str] = {}
    problems: list[str] = []

    def read(response: Any) -> dict[int, str]:
        """Takes the usable lines; the others are given back with what is wrong with them."""
        refused: dict[int, str] = {}
        for line in _tidied(response).splitlines():
            match = _LINE.match(line.strip())
            if match is None or not 1 <= int(match[1]) <= len(statements) or said.get(int(match[1]) - 1) or int(match[1]) - 1 in refused:
                continue
            place, text = int(match[1]) - 1, " ".join(match[2].replace("**", "").split())
            if NOT_THERE in text.upper():
                said[place] = ""
                continue
            text = re.sub(r"\s*([.!?])\s*((?:\[\d+\])+)$", r" \2\1", text)
            for half in _HALF_A_SPAN.findall(text):                                             # "Sophie Germain (–1831)": the year of birth was dropped
                if half not in statements[place]:
                    text = text.replace(half, "")
            text = text if text.endswith((".", "!", "?")) else text + "."
            wrong = list(dict.fromkeys(problem for _, problem in _faults(text, question, evidence, len(pages), titles=titles, known=spoken_date(today))))
            if len(text.split()) > 2 * len(statements[place].split()) + 12:
                wrong.append("it is much longer than the old sentence")
            if again := said_already(text, statements[place], others, subject_of(question)):
                wrong.append(f"the reply tells of “{again}” in another sentence already")
            if wrong:
                problems.append(f"{text} -- {'; '.join(wrong)}")
                refused[place], said[place] = "; ".join(wrong), ""
            else:
                said[place] = text
        return refused

    def refuse(places: set[int]) -> dict[int, str]:
        for place in places:
            problems.append(f"{said[place]} -- {_MIXED_UP}")
            said[place] = ""
        return dict.fromkeys(sorted(places), _MIXED_UP)

    talk = prompt(question, statements, pages, today, rule=rule, others=others)
    response = model.generate(list(talk), temperature=0.0, max_tokens=60 + 90 * len(statements))
    refused = read(response)
    talk.append(Message("assistant", str(getattr(response, "content", "") or "")))
    refused |= refuse(_mixed_up(model, talk, [place for place, text in said.items() if text]))
    if refused:
        # One name too many is no reason to lose a sentence. The conversation only grows, so the server reads no more than these few words.
        again = " ".join(f"Sentence {place + 1}: {why}." for place, why in sorted(refused.items()))
        talk.append(Message("user", f"These can't be used yet. {again} Write only these sentences again, each on its line with its number and its pages, "
                                    f"without what the pages don't have or say of something else, or {NOT_THERE} when nothing is left."))
        response = model.generate(list(talk), temperature=0.0, max_tokens=60 + 90 * len(refused))
        read(response)
        talk.append(Message("assistant", str(getattr(response, "content", "") or "")))
        refuse(_mixed_up(model, talk, [place for place in refused if said.get(place)]))
    return said, problems


def look(manager: Any, question: str, subject: str, statements: Sequence[str], budget: Any, metrics: Any, errors: list[str], notes: list[Any], *,
         others: Sequence[str] = (), today: date | None = None) -> Details:
    """The searches, the pages and what they say of the statements; an empty ``said`` when no page could be read."""
    from app.models.streaming import check_cancelled
    from app.research.manager import EXTERNAL_DATA_RULE

    today, statements = today or date.today(), list(statements)[:MOST]
    found = Details()
    lists, found.searches = _search(manager, _searches(subject, statements), replace(budget, pages=max(5, budget.pages)), metrics, errors)
    check_cancelled()
    chosen = pages_to_read(lists, subject, today, refused=lambda url: manager.access.remembered(url) is not None, failures=manager.knowledge.route_failure_count)
    found.considered = chosen
    pages = []
    for page in _read(manager, chosen, subject, today, metrics, errors, notes):
        page.lines = lines_for(page.source.text, page.source.title, subject, statements)
        if sum(map(len, page.lines)) >= 80:                                                     # "Municipality of Plovdiv" alone tells nothing
            pages.append(page)
    pages = pages[:SHOWN]
    if not pages:
        return found
    for page, document in zip(pages, manager.independence.annotate([page.source for page in pages]), strict=True):
        page.source = document
    check_cancelled()
    writing = time.perf_counter()
    found.pages = pages
    found.said, found.problems = compared(manager.model, question, statements, pages, today, rule=EXTERNAL_DATA_RULE, others=others)
    metrics.model_calls += 1
    metrics.synthesis_ms += int((time.perf_counter() - writing) * 1000)
    return found


def details_result(manager: Any, query: str, told: Told, budget: Any, metrics: Any, errors: list[str], trace: dict[str, Any], *,
                   run_id: str, started: float, mode: str, remember: bool = True) -> ResearchResult:
    """The reply as the pages have it, as a finished research run; incomplete when they don't have what it opens with."""
    from app.research.citations import citation_list, markdown_sources

    notes: list[Any] = []
    found = look(manager, told.question, told.subject, told.sentences, budget, metrics, errors, notes, others=told.others) if written_here(manager) else Details()
    documents = [page.source for page in found.pages]
    changes = {place: found.said.get(place, "") for place, sure in enumerate(told.sure[:MOST]) if found.said.get(place) or sure < STAYS_FROM}
    if changes.get(0) == "" and told.sure[0] >= WRONG_BELOW:                                    # what the reply is about is not taken out for want of a page
        del changes[0]
    right = {place: text for place, text in changes.items() if text}
    whole = bool(right) and changes.get(0) != ""
    text = told.rebuilt(changes).strip() if whole else ""
    claims: list[Claim] = []
    for sentence in right.values():
        words = _stems(sentence)
        for number in dict.fromkeys(int(number) for number in _CITE.findall(sentence)):
            page = found.pages[number - 1]
            line = max((line for line in page.lines if line != "…"), key=lambda line: len(words & _stems(line)), default="")
            if line:
                claims.append(manager.claim_extractor.claim_from(told.question, page.source, line, "\n".join(page.lines)))
    confidence = 0.0
    if claims:
        claims, confidence, validation = manager.verifier.verify_claims(claims, documents)
        metrics.validation_ms = int(validation["validation_ms"])
    cited = {int(number) for number in _CITE.findall(text) if 0 < int(number) <= len(documents)}
    metrics.claims_supported = sum(claim.status == ClaimStatus.SUPPORTED for claim in claims)
    metrics.independent_sources = len({page.source.independence_group or page.site for number, page in enumerate(found.pages, 1) if number in cited})
    trace.update({
        "queries": [{"text": item["query"], "intent": "primary", "priority": 1.0, "rationale": "A reply from memory, compared with pages"} for item in found.searches],
        "search_rounds": found.searches,
        "sources_considered": [{"url": item.url, "title": item.title, "quality": item.quality, "query_intent": item.query_intent} for item in found.considered],
        "access": [note.to_dict() for note in notes],
        "compared": {"sentences": list(told.sentences), "sure": [round(value, 2) for value in told.sure], "now": {str(place): text for place, text in changes.items()},
                     "refused": found.problems},
        "sources_used": [{"url": source.final_url, "hash": source.content_hash, "type": source.source_type, "primary": source.primary,
                          "independence_group": source.independence_group} for source in documents],
        "claims": [{"id": claim.claim_id, "text": claim.text, "status": claim.status.value, "citations": manager.citations.citations_for_claim(claim, documents),
                    "supporting_evidence": [item.evidence_id for item in claim.evidence if item.support_type == SupportType.DIRECT],
                    "contradicting_evidence": [item.evidence_id for item in claim.contradictions]} for claim in claims],
        "score_kind": "uncalibrated evidence ranking", "stop_reason": "compared_with_pages",
    })
    metrics.total_ms = int((time.perf_counter() - started) * 1000)
    result = ResearchResult(run_id, query, f"{text}\n\nSources\n{markdown_sources(documents, cited)}" if cited else "", documents, claims, citation_list(documents, cited),
                            confidence, bool(cited), "compared_with_pages", metrics, [], errors[-20:], mode, trace)
    if remember and result.complete:
        from app.research.request_budget import active

        requests = active.get()
        if requests is not None:
            manager._record_request_counts(result, requests.counts)
        manager.knowledge.store_result(result, mode)
    return result
