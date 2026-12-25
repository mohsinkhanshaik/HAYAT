"""What published studies found, told from the studies themselves.

"Which studies show that taking notes by hand is better than typing?" was answered from memory (23 December 2026): one study under a
title it doesn't have, three with findings nobody could check, and the best-known one of all left out as doubtful. OpenAlex, the open
catalogue of scholarly works (CC0, no key), has the summary the authors wrote of their own work. The brain writes the searches and
chooses the works that speak to the question; what they found is told from their summaries with the checks of every other research
answer (app/research/explain.py), so a name, a year or a figure that stands in no summary doesn't get through.

Only summaries are read, not the papers, and the answer says so. A work its journal withdrew is never evidence.
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

WORKS = "https://api.openalex.org/works"
#: Works taken from each search, and how many the brain chooses from.
A_SEARCH, ON_THE_TABLE = 15, 24
#: Works the answer is written from.
MOST = 5
#: Words of a summary the brain reads: its results and its conclusion.
WORDS_OF_A_SUMMARY = 120
_KINDS = frozenset({"article", "review", "preprint", "book-chapter", "dissertation", "conference-paper", "proceedings-article", "report", "book", "posted-content"})

_PAPERS = r"(?:stud(?:y|ies)|papers?|trials?|meta-?analys[ie]s|experiments|(?:scientific\s+|academic\s+)?(?:articles|literature)|research)"
_ASKS = re.compile(r"""(?ix)
    \b(?:which|what|any|some|several|recent|latest|newest|new|best|top|key|important|famous|seminal|good|scientific|academic|published|peer.?reviewed|(?:\d+|two|three|four|five|six|ten))
        \s+(?:\w+\s+){0,3}?(?:studies|papers|trials|meta-?analyses|experiments)\b
  | \b(?:find|show|give|name|list|cite|recommend|suggest|get|read|summari[sz]e|search\s+for|look\s+for|look\s+up)\s+(?:me\s+|us\s+)?(?:\w+\s+){0,3}?(?:studies|papers|research)\s+(?:on|about|into|of|showing|that)\b
  | \b(?:latest|recent|current|new)\s+research\s+(?:on|about|into|in)\b
  | \bwhat\s+(?:does|do|did|has|have)\s+(?:the\s+|current\s+|recent\s+)?(?:research|science|studies|scientists|researchers|literature|evidence)\s+(?:actually\s+)?(?:say|show|find|found|shown|tell|suggest|think|know)
  | \b(?:do|does|have|has|did)\s+(?:the\s+|any\s+|scientific\s+)?(?:research|science|studies|scientists|researchers)\s+(?:actually\s+|really\s+)?(?:show|shown|prove|proven|proved|support|find|found|say|suggest|agree|confirm|confirmed)\b
  | \b(?:are|were|have)\s+there\s+(?:been\s+)?(?:any\s+|good\s+|scientific\s+)*(?:studies|papers|trials|research)\b | \bis\s+there\s+(?:any\s+|good\s+|scientific\s+)*research\b
  | \bscientific\s+(?:evidence|proof|consensus)\b | \bscientifically\s+(?:proven|proved|supported|sound|valid|backed)\b
  | \b(?:backed|supported|proven|proved|confirmed)\s+(?:up\s+)?by\s+(?:the\s+|any\s+|good\s+)?(?:science|evidence|research|studies)\b
  | \baccording\s+to\s+(?:science|research|studies|scientists|the\s+(?:science|evidence|research|studies))\b
  | \b(?:is|was|isn't)\s+there\s+(?:any\s+|good\s+|real\s+|solid\s+|strong\s+|much\s+)*(?:evidence|proof)\s+(?:that|for|behind)\b
  | \b(?:what|how\s+(?:good|strong|solid|much))(?:\s+is|'s)?\s+(?:the\s+)?evidence\s+(?:is\s+there\s+)?(?:that|for|behind|on)\b | ^\W*(?:any|some)\s+(?:good\s+|real\s+)?evidence\s+(?:that|for)\b
  | \b(?:who|has\s+(?:anyone|anybody|someone|somebody))\s+(?:ever\s+)?(?:studied|researched|investigated)\s+(?:the\s+)?(?:effects?|links?|relationships?|impacts?|connections?|whether|how|if)\b
""")
#: Papers of another sort, somebody's own, or no question about what was found.
_NOT = re.compile(r"""(?ix)
    \b(?:my|our|your|his|her|their|this|that|these|those)\s+(?:\w+\s+)?(?:stud(?:y|ies)|papers?|research|trials?|evidence|articles?|experiments?)\b
  | \b(?:case|feasibility|social|media|religious|islamic|business|gender|cultural|bible|film|legal|past|exam|question|white|wall|news|toilet|official|identity|travel|immigration|divorce|adoption|court)[\s-]*(?:studies|papers)\b
  | \b(?:market|keyword|user|customer|academic\s+job)\s+research\b | \bresearch\s+(?:paper|assistant|job|position|grant|proposal|question|topic|center|centre|institute)s?\b
  | \b(?:do|doing|start|conduct|run|carry\s+out)\s+(?:some\s+|a\s+bit\s+of\s+|more\s+|deep\s+|an?\s+)?(?:\w+\s+)?(?:research|stud(?:y|ies)|experiments?|trials?)\b(?!\s+(?:actually\s+|really\s+)?(?:show|prove|support|find|say|suggest|agree|confirm))
  | \b(?:say|show|shown|find|found|suggest|tell(?:\s+us)?|think|know)\W*$
  | \b(?:how|where)\s+(?:do|can|should|to|would)\s+(?:i|we|you)?\s*(?:write|find|publish|cite|join|get)\b | \b(?:write|publish|submit|grade|proofread|print|translate|sign)\s+(?:\w+\s+){0,3}(?:papers?|stud(?:y|ies))\b
  | \b(?:recruiting|take\s+part|participate|sign\s+up|in\s+the\s+news|on\s+the\s+news|news\s+about|police|court|jury|crime|murder|alibi|documents?\s+folder|desktop|downloads|\.pdf|pdfs?)\b
  | \bstudied\s+at\b | \bstudy\s+(?:tips|plan|guide|group|abroad)\b | \bcolou?red\s+papers?\b
""")
#: "Is there evidence that King Arthur existed?" is history, answered from pages; one that asks what helps, harms, works or causes is science.
_EVIDENCE_OF = re.compile(r"(?i)\b(?:evidence|proof)\s+(?:that|for|behind|on)\s+(?P<claim>.+)")
_HAPPENED = re.compile(r"(?i)\b(?:existed|was|were|had|did|killed|lied|stole|wrote|built|died|lived|landed|invented|met|knew|happened|won|cheated)\b|\b(?:god|afterlife|heaven|ghosts?|aliens?|atlantis|jesus|moses|noah)\b")
_LATEST = re.compile(r"(?i)\b(?:latest|newest|recent|current|this\s+year|new)\b")
_COUNT = re.compile(r"(?i)\b(?P<count>\d{1,2}|two|three|four|five|six)\s+(?:\w+\s+){0,2}?(?:studies|papers|trials|articles|experiments)\b")
_COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def asks_for_studies(text: str) -> bool:
    """Whether the question wants what published studies found, not a fact and not somebody's own paper."""
    value = " ".join(str(text or "").split())
    if not 3 <= len(value.split()) <= 60 or not _ASKS.search(value) or _NOT.search(value):
        return False
    claim = _EVIDENCE_OF.search(value)
    return not (claim and _HAPPENED.search(claim["claim"]) and not re.search(r"(?i)\bscientific", value))


# ------------------------------------------------------------------------------------------------------- the works


@dataclass(slots=True)
class Work:
    """One published work: who, when, where, and what its own summary says it found."""
    title: str
    authors: list[str]
    year: int
    url: str
    summary: str
    kind: str = "article"
    place: str = ""
    cited: int = 0
    withdrawn: bool = False
    asked: list[int] = field(default_factory=list)

    @property
    def who(self) -> str:
        names = [surname(name) for name in self.authors if surname(name)]
        if not names:
            return "Unnamed authors"
        return names[0] if len(names) == 1 else f"{names[0]} and {names[1]}" if len(names) == 2 else f"{names[0]} and others"

    @property
    def called(self) -> str:
        return f"{self.who} ({self.year})"

    @property
    def sort(self) -> str:
        """What weighs: many studies taken together, one study, or one nobody has reviewed yet."""
        if re.search(r"(?i)\bmeta-?analy", self.title):
            return "a meta-analysis"
        if self.kind == "review" or re.search(r"(?i)\b(?:systematic|scoping|umbrella|narrative)\s+review\b|\ba\s+review\b|\bsurvey\s+of\b", self.title):
            return "a review of other studies"
        return {"preprint": "a preprint, not yet reviewed", "posted-content": "a preprint, not yet reviewed", "dissertation": "a dissertation", "book": "a book"}.get(self.kind, "one study")


_PARTICLES = frozenset("van von der den de la le du da di del della dos das bin ibn al el ter ten zu zum zur af av".split())


def surname(name: str) -> str:
    """The name a study goes by: "Audrey L. H. van der Meer" is van der Meer."""
    words = [word for word in str(name or "").replace(",", " ").split() if not re.fullmatch(r"(?i)(?:jr|sr|ii|iii|iv|phd|md)\.?", word)]
    if not words:
        return ""
    first = len(words) - 1
    while first > 1 and words[first - 1].casefold() in _PARTICLES:
        first -= 1
    return " ".join(words[first:])


def _summary(inverted: Any) -> str:
    """OpenAlex keeps a summary as {word: [places]}."""
    if not isinstance(inverted, dict):
        return ""
    places = {place: str(word) for word, found in inverted.items() for place in found or () if isinstance(place, int) and 0 <= place < 4000}
    text = " ".join(places[place] for place in sorted(places))
    return re.sub(r"^\s*(?:abstract|summary)\b[\s:.]*", "", re.sub(r"<[^>]{1,40}>", " ", text), flags=re.I).strip()


def works_in(data: Any) -> list[Work]:
    """The works of one answer of the catalogue that can be told about: with a title, a year and a summary."""
    found = []
    for row in (data or {}).get("results", []) if isinstance(data, dict) else []:
        title, year = " ".join(re.sub(r"<[^>]{1,40}>", " ", str(row.get("display_name") or "")).split()), row.get("publication_year")
        summary = _summary(row.get("abstract_inverted_index"))
        withdrawn = bool(row.get("is_retracted")) or bool(re.match(r"(?i)retracted\b", title))
        if (row.get("type") not in _KINDS or not title or not isinstance(year, int) or not row.get("authorships") or len(summary.split()) < 25 and not withdrawn
                or re.match(r"(?i)(?:corrigendum|erratum|correction|author correction|comment on|reply to|editorial)\b", title)):
            continue
        authors = [str(((person or {}).get("author") or {}).get("display_name") or "") for person in row.get("authorships") or []]
        source = ((row.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        found.append(Work(title[:300], [name for name in authors if name], year, str(row.get("doi") or row.get("id") or ""), summary, str(row.get("type")), str(source)[:120],
                          int(row.get("cited_by_count") or 0), withdrawn))
    return found


def _same(title: str) -> str:
    return re.sub(r"[\W_]+", "", title.casefold())[:80]


def together(answers: list[list[Work]]) -> list[Work]:
    """The searches' works in turn, each once: the first of every search, then the second, a preprint and its article as one."""
    kept: dict[str, Work] = {}
    for place in range(max((len(answer) for answer in answers), default=0)):
        for number, answer in enumerate(answers):
            if place >= len(answer):
                continue
            work, key = answer[place], _same(answer[place].title)
            if key not in kept or work.cited > kept[key].cited:
                work.asked = kept[key].asked if key in kept else []
                kept[key] = work                                      # a dict keeps the place of the first one found
            kept[key].asked.append(number)
    return list(kept.values())[:ON_THE_TABLE]


# --------------------------------------------------------------------------------------------------- what was found


_FOUND = re.compile(r"(?i)\b(?:results?|found|finds?|findings?|show(?:s|ed|n)?|conclu\w+|suggest\w*|indicat\w+|reveal\w*|demonstrat\w+|significant\w*|associat\w+|reduc\w+|increas\w+|improv\w+|"
                    r"higher|lower|better|worse|greater|no\s+(?:difference|effect|evidence)|did\s+not|propose|introduce|achiev\w+|outperform\w*)\b")


def telling(summary: str, most: int = WORDS_OF_A_SUMMARY) -> str:
    """The sentences of a summary that say what came out: its end first, then the others that report a result, in their order."""
    from app.research.sentences import split_sentences

    sentences = [" ".join(sentence.split()) for sentence in split_sentences(summary) if len(sentence.split()) >= 5]
    if not sentences:
        return " ".join(summary.split()[:most])
    order = [len(sentences) - 1, *(place for place in range(len(sentences) - 2, -1, -1) if _FOUND.search(sentences[place])), 0]
    chosen: set[int] = set()
    words = 0
    for place in dict.fromkeys(order):
        length = len(sentences[place].split())
        if chosen and words + length > most:
            continue
        chosen.add(place)
        words += length
    return " ".join(sentence if len(sentence.split()) <= most else " ".join(sentence.split()[:most]) + " …" for place, sentence in enumerate(sentences) if place in chosen)


# -------------------------------------------------------------------------------------------------------- the brain


_SEARCHES = ("You search a catalogue of scientific papers. For the question, write three searches, one on each line. The first two are 3 to 7 words that stand in the titles of studies on it, "
             "each with both things the question relates: for “Does coffee raise blood pressure?” these are “coffee consumption blood pressure” and “caffeine intake hypertension meta-analysis”. "
             "The third is the title of the best-known paper on it when you are sure of one, else one more search. No quotation marks, no numbering, nothing else.")
_CHOOSE = ("Which of these works speak to the question? Give the numbers of up to {most}, the most telling first. Prefer meta-analyses and reviews, then studies much cited or recent, and take in "
           "works that found the opposite. Leave out works on something else, even when they share words with the question; an empty list when none speaks to it.\n\nQuestion: {question}\n\n{rows}")
RULE = ("The owner asks what published studies say. The evidence is each study's own summary. Name every study you use by its authors and year as given, like “Luo and others (2018)”, and say what it "
        "compared or looked at and what it found. Reviews and meta-analyses count for more than one study, and larger studies for more than small ones. Say plainly where studies disagree, found nothing or "
        "looked at something narrower than the question; when the question takes for granted what the studies do not bear out, say so first. Speak of “the studies”, never of “the evidence provided”. Leave out odds ratios, p-values and other statistics a reader would have to look up: say in words how large the effect was, if at all.")


LAST_WORD = "Answer in at most 150 words: one sentence on what the studies show together, then one short sentence for each study with its number, then one closing sentence."


def searches(model: Any, question: str) -> list[str]:
    from app.models.base import Message
    from app.research.search_words import read

    reply = model.generate([Message("system", _SEARCHES), Message("user", f"Question: {question}")], temperature=0.0, max_tokens=80)
    lines = [re.sub(r"[?!:;,.“”\"]+", " ", line) for line in str(getattr(reply, "content", "") or "").splitlines()]
    return read("\n".join(" ".join(line.split()[:12]) for line in lines), 3, most_words=12)


def chosen(model: Any, question: str, works: list[Work], most: int) -> list[Work]:
    """The works that speak to the question, by the brain's choice; the catalogue's own order when it gives none that can be read."""
    import json

    from app.models.base import HELPER, Message

    rows = "\n".join(f"{number}. {work.title[:150]} ({work.year}, {'WITHDRAWN by its journal' if work.withdrawn else work.sort}, cited {work.cited} times)" for number, work in enumerate(works, 1))
    schema = {"type": "object", "properties": {"works": {"type": "array", "items": {"type": "integer"}, "maxItems": most}}, "required": ["works"]}
    reply = model.generate([HELPER, Message("user", _CHOOSE.format(most=most, question=question, rows=rows) + "\n\nAnswer on one line.")], temperature=0.0, response_schema=schema, max_tokens=60)
    try:
        numbers = [int(number) for number in json.loads(reply.content)["works"]]
    except (ValueError, KeyError, TypeError):
        return works[:most]
    return [works[number - 1] for number in dict.fromkeys(numbers) if 0 < number <= len(works)][:most]


# ------------------------------------------------------------------------------------------------------- the answer


_NAMED = re.compile(r"(?P<who>[^\W\d_][\w'’-]*(?:\s+(?:van|von|der|den|de|la|le|di|da|al|el|bin)\s+[^\W\d_][\w'’-]*)?)(?:(?:'s|’s)?\s+(?:and|&)\s+[^\W\d_][\w'’-]*|\s+et\s+al\.?)?(?:'s|’s)?,?\s*\(?(?P<year>(?:19|20)\d\d)\)")


def strangers(text: str, evidence: str) -> list[tuple[str, str]]:
    """Studies the answer names that no summary knows. A sentence often begins with one, where the usual check looks past the first word."""
    from app.research.explain import _named_in, _sentences, folded

    known = folded(evidence)
    return [(sentence, f"study {found['who']} ({found['year']}) is not in the evidence") for sentence in _sentences(text) for found in _NAMED.finditer(sentence)
            if found["who"][:1].isupper() and not _named_in(found["who"].split()[-1], known)]

class NoStudies(Exception):
    """The catalogue doesn't settle it; the ordinary research takes over."""


@dataclass(slots=True)
class Read:
    text: str
    works: list[Work]
    searches: list[dict[str, Any]]
    considered: list[Work]
    problems: list[str] = field(default_factory=list)
    corrected: list[str] = field(default_factory=list)


def look(model: Any, question: str, get_json: Any, metrics: Any = None, *, today: date | None = None) -> Read:
    """The studies on the question and what they found; raises NoStudies when the catalogue has none that speak to it."""
    from app.concurrency import CALLER, Pool
    from app.models.streaming import check_cancelled
    from app.research.explain import Statement, explain

    today = today or date.today()
    began = time.perf_counter()
    phrases = searches(model, question)
    if not phrases:
        raise NoStudies("the brain wrote no search")
    newest = f"&filter=publication_year:{today.year - 2}-{today.year}" if _LATEST.search(question) else ""

    def search(phrase: str) -> tuple[list[Work], str]:
        try:
            return works_in(get_json(f"{WORKS}?search={quote(phrase)}&per-page={A_SEARCH}{newest}&select=id,doi,display_name,publication_year,cited_by_count,abstract_inverted_index,"
                                     "type,authorships,primary_location,is_retracted")), ""
        except Exception as error:
            log_swallowed(_log, "searching OpenAlex for studies")
            return [], f"{type(error).__name__}: {str(error)[:200]}"

    with Pool(len(phrases), context=CALLER, thread_name_prefix="hayat-studies") as pool:
        answers = list(pool.map(search, phrases))
    check_cancelled()
    table = together([works for works, _ in answers])
    rounds = [{"query": phrase, "cache_hit": False, "usable_results": len(works), "indexes": ["OpenAlex"], **({"error": wrong} if wrong else {})} for phrase, (works, wrong) in zip(phrases, answers)]
    if metrics is not None:
        metrics.searches, metrics.search_ms, metrics.queries_generated = len(phrases), int((time.perf_counter() - began) * 1000), len(phrases)
    if len(table) < 2:
        raise NoStudies("; ".join(wrong for _, wrong in answers if wrong) or "the catalogue has nothing on it")
    count = _COUNT.search(question)
    most = min(max(int(count["count"]) if count["count"].isdigit() else _COUNTS[count["count"].casefold()], 2), 8) if count else MOST
    works = chosen(model, question, table, most)
    check_cancelled()
    if not works or all(work.withdrawn for work in works):
        raise NoStudies("no work speaks to the question")
    statements = [Statement(f"{work.called}, {work.sort}, cited {work.cited} times: " + ("WITHDRAWN by its journal, so what it reported does not count." if work.withdrawn else telling(work.summary)), [number])
                  for number, work in enumerate(works, 1)]
    began = time.perf_counter()
    evidence = " ".join(f"{work.title} {statement.text}" for work, statement in zip(works, statements))
    answer = explain(model, question, statements, len(works), rule=RULE, max_tokens=650, titles=[work.title for work in works], today=today, also=lambda text: strangers(text, evidence),
                     last_word=LAST_WORD)
    if metrics is not None:
        metrics.synthesis_ms, metrics.model_calls = int((time.perf_counter() - began) * 1000), 3 + bool(answer.corrected or answer.problems)
    if not answer.usable:
        raise NoStudies("the answer failed its check: " + "; ".join(answer.problems[:3]))
    return Read(answer.text, works, rounds, table, answer.problems, answer.corrected)


#: Said once under the answer, because a summary is the authors' own view of their work.
READ_WHAT = "I read the summaries the authors published, not the full papers."


def _document(work: Work, read_at: str) -> Any:
    from app.research.models import SourceDocument

    title = work.title if len(work.title) <= 150 else work.title[:149].rsplit(" ", 1)[0] + "…"
    shown = f"{work.called}: {title}" + (f" ({work.place})" if work.place and len(work.place) <= 60 else "")
    text = f"{work.title}\n{work.summary}"
    return SourceDocument(work.url, work.url, shown, "doi.org" if "doi.org" in work.url else "openalex.org", text, read_at, 200, "application/json",
                          hashlib.sha256(text.encode()).hexdigest(), len(text.encode()), source_type="scholarly_work", primary=True, quality=.9 if "review" in work.sort or "meta" in work.sort else .8,
                          quality_reasons=[work.sort, f"cited {work.cited} times"], independence_group=work.url, description=work.sort, author=work.who,
                          metadata={"year": work.year, "cited_by": work.cited, "journal": work.place, "catalogue": "OpenAlex (CC0)", "read": "summary only", "withdrawn": work.withdrawn})


def studies_result(manager: Any, query: str, question: str, budget: Any, metrics: Any, errors: list[str], trace: dict[str, Any], *, run_id: str, started: float, mode: str,
                   remember: bool = True) -> Any:
    """What the studies found as a finished research run, or None (with the reason in the trace) when the web has to do it."""
    from app.research.citations import citation_list, markdown_sources
    from app.research.models import ClaimStatus, ResearchResult, SupportType
    from app.research.quick_fact import written_here

    if not written_here(manager):
        return None
    try:
        read = look(manager.model, question, manager.fetcher.get_json, metrics)
    except NoStudies as why:
        trace["studies"] = {"question": question, "settled": False, "why": str(why), "milliseconds": int((time.perf_counter() - started) * 1000)}
        _log.info("no answer from the catalogue of studies: %s", why)
        return None
    documents = [_document(work, datetime.now(UTC).isoformat()) for work in read.works]
    cited = {int(number) for number in re.findall(r"\[(\d{1,3})\]", read.text) if 0 < int(number) <= len(documents)}
    claims = [manager.claim_extractor.claim_from(question, documents[number - 1], telling(read.works[number - 1].summary, 45), documents[number - 1].text) for number in sorted(cited) if not read.works[number - 1].withdrawn]
    claims, confidence, validation = manager.verifier.verify_claims(claims, documents)
    metrics.validation_ms = int(validation["validation_ms"])
    metrics.pages_attempted = metrics.pages_retrieved = len(documents)
    metrics.independent_sources = len(cited)
    metrics.claims_supported = sum(claim.status == ClaimStatus.SUPPORTED for claim in claims)
    metrics.claims_disputed = sum(claim.status == ClaimStatus.DISPUTED for claim in claims)
    metrics.claims_unsupported = sum(claim.status == ClaimStatus.UNVERIFIED for claim in claims)
    trace.update({
        "queries": [{"text": item["query"], "intent": "primary", "priority": 1.0, "rationale": "A catalogue of published studies"} for item in read.searches],
        "search_rounds": read.searches,
        "sources_considered": [{"url": work.url, "title": f"{work.called}: {work.title}", "quality": 0.0, "query_intent": "primary"} for work in read.considered],
        "studies": {"question": question, "settled": True, "works": len(documents), "considered": len(read.considered)},
        "explanation": {"used": True, "problems": read.problems, "corrected": read.corrected, "left_out": []},
        "sources_used": [{"url": source.final_url, "hash": source.content_hash, "type": source.source_type, "primary": True, "independence_group": source.independence_group} for source in documents],
        "claims": [{"id": claim.claim_id, "text": claim.text, "status": claim.status.value, "citations": manager.citations.citations_for_claim(claim, documents),
                    "supporting_evidence": [item.evidence_id for item in claim.evidence if item.support_type == SupportType.DIRECT],
                    "contradicting_evidence": [item.evidence_id for item in claim.contradictions]} for claim in claims],
        "score_kind": "uncalibrated evidence ranking", "stop_reason": "published_studies",
    })
    metrics.total_ms = int((time.perf_counter() - started) * 1000)
    result = ResearchResult(run_id, query, f"{read.text}\n\n{READ_WHAT}\n\nSources\n{markdown_sources(documents, cited)}", documents, claims, citation_list(documents, cited), confidence, True,
                            "published_studies", metrics, [], errors[-20:], mode, trace)
    if remember:
        from app.research.request_budget import active

        requests = active.get()
        if requests is not None:
            manager._record_request_counts(result, requests.counts)
        manager.knowledge.store_result(result, mode)
    return result
