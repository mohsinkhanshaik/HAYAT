"""Court cases, studies and titles in a reply stay only when the brain knows them when it is asked about each one alone.

A brain that is asked for a source writes one of the right form, whether or not it exists: "Giancanzi v. Borgata", "a 2016
study by Hartwell et al.", "The Surveillance Playbook by Dennis Corrigan". The sentence around such a name reads like every
other. Asked about one name by itself ("do you know this exact court case?"), the same brain tells the works it knows from
those that only sound right, and the probability it puts on "true" says so more steadily than one answer would
(docs/cited-works.md has the figures).

This reads a finished reply for the works it names, leaves alone those the owner brought up or that stand in what HAYAT
read for the answer, asks about the rest, and takes out the ones the brain does not know: a reference in brackets, an item
of a list, the sentence that only rests on it. One closing line says what was left out and offers the search that would
find real ones. A reply's first sentence stays and says that the work is unconfirmed. Replies that name no work, which is
nearly all of them, cost nothing.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from app.logging import log_swallowed
from app.research.sentences import split_sentences

_log = logging.getLogger(__name__)

#: Asked about at most this many works of one reply: a longer list of titles is checked from the top.
MOST = 8
#: Below this probability of "true" a work counts as one the brain does not know.
KNOWN_FROM = .35

_WORD = r"[A-Z][\w'’&-]*(?:\.(?=[\s,;)]))?"
#: Inside a party's name: "Commissioner of Internal Revenue", "Ex rel. Smith"; an "and" that leads to the next case is not.
_SMALL = r"(?:(?:of|the|for|de|la|le|del|van|von|der|den|bin|al|ex|rel\.?|on)(?=\s+(?:the\s+)?[A-Z])|(?:and|&)(?=\s+[A-Z])(?!(?:\s+[\w'’&.-]+){1,6}?\s+v(?:s|ersus)?\.?\s))"
_PARTY = rf"(?:(?:In\s+re|Ex\s+parte)\s+)?{_WORD}(?:\s+(?:{_WORD}|{_SMALL}))*(?:,?\s+(?:Inc|Co|Corp|Ltd|LLC|plc)\b\.?)*"
#: "Uston v. Resorts International Hotel", "R v Brown", "Roe vs. Wade".
_CASE = re.compile(rf"(?<![\w-])(?P<first>{_PARTY})\s+(?:v|vs|versus)(?P<dot>\.?)\s+(?P<second>{_PARTY})")
#: What stands before the first party without being part of it: "In Uston v. ...", "See also Roe v. ...".
_BEFORE_NAME = re.compile(r"(?:(?:In|With|See|Also|Under|Like|From|After|Before|Since|Although|But|The|As|And|While|For|By|At|On|Both|When|Case|Cases|Court|Landmark|Compare|Citing|Cf\.?|Per|Then|Later|Until|Through|Where|Because|"
                          r"If|Unlike|Even|So|Yes|No|Read|Take|Consider|Famously|Example|Examples|Source|Cite|Citation)\b[.,:]?\s+)+")
#: Without one of these words near it, "India v Pakistan" is a match and "Batman v Superman" a film.
_LEGAL = re.compile(r"(?i)\b(?:court|cases?|rul(?:ed|ing|es)|held|holding|judge?ments?|decisions?|decided|judges?|justices?|appeals?|plaintiffs?|defendants?|lawsuits?|sued|suing|statut\w*|precedents?|doctrines?|"
                    r"constitution\w*|supreme|jurisdictions?|legal\w*|unlawful|illegal\w*|law|laws|liabilit\w+|liable|tort|tribunal|litigation|amendment|circuit|lords)\b")

_DATES = r"(?!(?:January|February|March|April|May|June|July|August|September|October|November|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Spring|Summer|Autumn|Winter|Fall|World|Olympic)\b)"
_SURNAME = rf"{_DATES}(?:(?:van|von|de|der|den|del|la|le|al-|O['’]|Mc|Mac)\s?)*[A-Z][a-zA-ZÀ-ɏ'’-]+[a-zÀ-ɏ]"
_YEAR = r"(?:1[89]|20)\d\d[a-z]?"
#: "Vaswani et al. (2017)", "Dunning and Kruger, 1999", "Ophir, Nass and Wagner (2009)".
_AUTHORS = rf"(?:{_SURNAME}(?:\s+et\s+al\.?|(?:,\s+{_SURNAME})*,?\s+(?:and|&)\s+(?:{_SURNAME}|colleagues|others)))"
_STUDY = re.compile(rf"(?<![\w-])(?P<authors>{_AUTHORS})(?:['’]s)?,?\s+(?:\((?P<y1>{_YEAR})\)|(?P<y2>{_YEAR}))(?!\d)")
#: "Milgram (1963)": one name and a year is a work only where a study is spoken of.
_ONE_AUTHOR = re.compile(rf"(?<![\w-])(?P<authors>{_SURNAME})(?:['’]s)?\s+\((?P<year>{_YEAR})\)")
_OF_STUDIES = re.compile(r"(?i)\b(?:stud(?:y|ies|ied)|research\w*|papers?|experiments?|findings?|found|showed|shows|demonstrat\w+|meta-analys\w+|reported|published|journal|trial|survey(?:ed)?|evidence|literature|theor\w+|argued|proposed|tested|measured|examined|"
                         r"described|coined|introduced|psycholog\w+|replicat\w+|work)\b")
#: "a 2016 study by Princeton researchers in Nature", "research published in The Lancet in 2019".
_REPORT = re.compile(
    rf"(?i:\b(?:a|an|the|one|another)\s+)(?:(?P<year>{_YEAR})\s+)?(?:(?!(?i:that|which|this)\b)[\w'’&.-]+\s+){{0,5}}?(?i:study|meta-analysis|paper|experiment|trial|survey|review)\s+"
    rf"(?:(?i:by|from|at|in|conducted\s+(?:by|at)|published\s+(?:by|in)|led\s+by|of)\s+)(?:(?i:the|researchers?\s+(?:at|from)|scientists?\s+(?:at|from)|a\s+team\s+(?:at|from))\s+)*[A-Z][^.;:()\n]{{2,110}}?(?=\s+(?i:found|finds|showed|shows|suggest\w*|report\w*|demonstrat\w*|"
    rf"conclud\w*|reveal\w*|that|which|estimat\w*|compared|tracked|followed|examin\w*|observ\w*|measur\w*|indicat\w*|confirm\w*|discover\w*|and\s+found)\b|[.;:(),\n]|$)")

_NAME = r"(?:(?:[A-Z][\w'’-]*\.?|[A-Z]\.(?:\s?[A-Z]\.)*)\s+)(?:(?:[A-Z][\w'’-]*\.?|[A-Z]\.|van|von|de|der|den|del|la|le|bin|al|ibn)\s+){0,3}[A-Z][\w'’-]+"
_WRITERS = rf"(?P<writers>{_NAME}(?:(?:,\s+|,?\s+(?:and|&)\s+){_NAME}){{0,3}})"
_MARKED_TITLE = r"(?:\*\*\*?(?P<t1>[^*\n]{2,110}?)\*\*\*?|(?<![\w*])[*_](?P<t2>[^*_\n]{2,110}?)[*_](?![\w*])|[\"“](?P<t3>[^\"”\n]{2,110}?)[\"”,.]{1,2})"
#: "*Deep Work* by Cal Newport", "“Make It Stick” (Peter C. Brown, 2014)", "**Peopleware** – Tom DeMarco and Timothy Lister".
_TITLE = re.compile(rf"{_MARKED_TITLE}\*{{0,2}},?\s*(?:\((?:{_YEAR})\)\s*)?(?P<how>\*{{0,2}}by\s+|[—–-]\s+(?:by\s+)?|\(\s*(?:by\s+)?){_WRITERS}(?=[\s,.;:)*—–-]|$)")
#: "1. Deep Work by Cal Newport - ...": an item of a list needs no marks around its title.
_ITEM_TITLE = re.compile(rf"^(?P<t4>[A-Z0-9][^*\"“\n()]{{1,100}}?)(?<!published)(?<!written)(?<!led)(?<!made)(?<!founded)(?<!owned)(?<!created)(?<!run)(?<!built)(?<!used)(?<!hosted)(?<!reported)(?<!designed)(?<!played)(?<!caused)"
                         rf"(?<!edited)(?<!directed)(?<!produced)(?<!discovered)(?<!invented)(?<!developed)(?<!painted)(?<!composed)\s+by\s+{_WRITERS}(?=[\s,.;:)(—–-]|$)")

#: A title in capitals without marks around it: "The Mathematics of Gambling", "Hyderabad: A History".
_TITLE_RUN = r"[A-Z][\w'’-]*(?:[:,]?\s+(?:[A-Z0-9][\w'’-]*|(?:of|the|and|in|on|for|to|a|an|with|from|at|or|into|vs\.?)(?=\s+(?:(?:of|the|and|in|on|for|to|a|an|with|from|at)\s+)?[A-Z0-9])))*"
_NOT_A_TITLE = r"(?!(?:Published|Written|Edited|Translated|Narrated|Directed|Illustrated|Created|Produced|Founded|Led|Made|Run|Owned|Built|Designed|Inspired|Recommended|Reviewed|Starting|Try|Read|See|Also|And|Or|But|Works?|Books?|Papers?|Anything|Everything|Something)\b)"
#: Where works were asked for: "Casino Surveillance: The Eye in the Sky by Frank J. Selby is a practical guide".
_PLAIN_TITLE = re.compile(rf"(?:(?<=[.!?;:,—–(]\s)|(?<=\band\s)|(?<=\bor\s)|(?<=\bis\s)|(?<=\bare\s)|(?<=\b[Tt]ry\s)|(?<=\b[Rr]ead\s)|(?<=\b[Ww]ith\s)|^){_NOT_A_TITLE}(?P<t5>{_TITLE_RUN})\s+by\s+{_WRITERS}(?=[\s,.;:)(—–-]|$)")
#: "Cal Newport's *Deep Work*", and without marks where works were asked for: "Vasudha Srinivas's Hyderabad: A History".
_WRITERS_OWN = re.compile(rf"(?<![\w-])(?!(?:Read|Try|See|Both|And|Or|But|In|From|With|Like|The|An?|Start|Then|Also|Get|Pick|Check|Consider|After|Before|By|Of|For|Is|Was|On|As)\b){_WRITERS}['’]s\s+(?:(?:classic|book|paper|novel|essay|study|memoir|famous|influential|seminal|excellent|great|recent|{_YEAR})\s+)*(?:{_MARKED_TITLE.replace('t1', 'u1').replace('t2', 'u2').replace('t3', 'u3')}|(?P<u4>{_TITLE_RUN.replace('[:,]?', ':?')}))")

_BULLET = re.compile(r"^(?P<lead>\s*(?:[-*•]|\d{1,2}[.)])\s+)")
_MARKS = re.compile(r"\*\*|__|`")
#: Titles of these kinds are asked for by name; the reply is then a list of works and an unknown one leaves the list.
_ASKS_FOR_WORKS = re.compile(r"(?i)\b(?:books?|novels?|papers?|stud(?:y|ies)|articles?|court\s+cases?|cases?|precedents?|sources?|references?|citations?|cite|films?|movies?|songs?|albums?|poems?|podcasts?|documentar\w+|read(?:ing)?|literature|textbooks?)\b")

_WHAT = {"case": "court case", "study": "study", "report": "study", "title": "work (a book, paper, film, song or other title)"}
_SAID = {"case": ("a court case", "court cases"), "study": ("a study", "studies"), "report": ("a study", "studies"), "title": ("a title", "titles")}

#: [("court case", "Uston v. Resorts International Hotel"), ...] -> how sure the brain is that it knows each, 0 to 1 (None: not said).
Certainty = Callable[[list[tuple[str, str]]], list[float | None]]


_ASKING = "You say which works you know, from what you have learned. Many invented ones sound right."
#: Asked about several at once, no invented work reached this (0 of 260 answers); below it each one is asked about alone.
SURE_TOGETHER = .9


def certainty_of(model: Any) -> Certainty | None:
    """The brain's own word on the works it names, or None for a model that cannot be asked this way.

    Up to two works are asked about one by one, about a second each. More are first asked about together, which settles most
    of the real ones in about two seconds, and only the rest alone.
    """
    ask = getattr(model, "sure_of", None)
    if not callable(ask):
        return None
    from app.models.base import Message

    def alone(kind: str, name: str) -> float | None:
        return ask([Message("system", _ASKING), Message("user", f"Do you know this exact {kind}: {name}? Names that only sound right don't count. Answer on one line as JSON: "
                                                                '{"1": true} or {"1": false}.')], ["1"]).get("1")

    def certainty(works: list[tuple[str, str]]) -> list[float | None]:
        if len(works) <= 2:
            return [alone(kind, name) for kind, name in works]
        keys = [str(number) for number in range(1, len(works) + 1)]
        lines = "\n".join(f"{key}. {kind}: {name}" for key, (kind, name) in zip(keys, works))
        together = ask([Message("system", _ASKING), Message("user", f"Do you know each of these exact works? Names that only sound right don't count.\n{lines}\nAnswer on one line as JSON, true for each one you "
                                                                    "know and false for each one you don't: {" + ", ".join(f'"{key}": ...' for key in keys) + "}")], keys)
        return [sure if (sure := together.get(key)) is not None and sure >= SURE_TOGETHER else alone(kind, name) for key, (kind, name) in zip(keys, works)]

    return certainty


@dataclass
class Work:
    kind: str
    #: As the brain is asked about it: "Deep Work by Cal Newport".
    name: str
    start: int
    end: int
    #: Every word that has to stand in something the owner said or HAYAT read for the work to count as given.
    words: tuple[str, ...]
    sure: float | None = None


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[*_`]+", "", str(text or "")).split()).strip(" ,.;:")


def _keys(*names: str) -> tuple[str, ...]:
    found = [word.casefold() for name in names for word in re.findall(r"[^\W\d_][\w'’-]{2,}", name)]
    return tuple(dict.fromkeys(word for word in found if word not in {"the", "and", "inc", "ltd", "corp", "llc", "plc", "for", "study", "united", "states", "state", "people", "city", "researchers", "university", "journal"}))


def works_in(sentence: str, *, about_law: bool = False, about_works: bool = False, item: bool = False) -> list[Work]:
    """The works one sentence names. ``about_law``: the question speaks of law. ``about_works``: it asks for books, papers or the like.
    ``item``: the sentence opens an item of a list."""
    found: list[Work] = []
    legal = about_law or bool(_LEGAL.search(sentence))

    def add(kind: str, name: str, start: int, end: int, words: tuple[str, ...]) -> None:
        if words and not any(start < other.end and other.start < end for other in found):
            found.append(Work(kind, name, start, end, words))

    for match in _CASE.finditer(sentence):
        if legal or match["dot"] and re.match(rf"[*_]{{0,2}},?\s*\((?:[^()]*\b)?{_YEAR}\)", sentence[match.end():]):
            before = _BEFORE_NAME.match(match["first"])
            first = match["first"][before.end():] if before else match["first"]
            if first:
                add("case", f"{_plain(first)} v. {_plain(match['second'])}", match.end("first") - len(first), match.end(), _keys(first, match["second"]))
    for match in _TITLE.finditer(sentence):
        title = next(match[name] for name in ("t1", "t2", "t3") if match[name])
        # "**Day 1** – Tower Bridge": a dash or a bracket leads to a writer only where works are asked for.
        if re.match(r"[A-Z0-9¿¡]", title) and not title.rstrip().endswith(":") and ("by" in match["how"] or about_works):
            add("title", f"{_plain(title)} by {_plain(match['writers'])}", match.start(), match.end(), _keys(title, match["writers"]))
    for match in _WRITERS_OWN.finditer(sentence):
        title = next((match[name] for name in ("u1", "u2", "u3") if match[name]), "") or (match["u4"] if about_works else "")
        if title and re.match(r"[A-Z0-9]", title):
            add("title", f"{_plain(title)} by {_plain(match['writers'])}", match.start(), match.end(), _keys(title, match["writers"]))
    if about_works:
        for match in _PLAIN_TITLE.finditer(sentence):
            add("title", f"{_plain(match['t5'])} by {_plain(match['writers'])}", match.start(), match.end(), _keys(match["t5"], match["writers"]))
    if item and (match := _ITEM_TITLE.match(sentence)):
        add("title", f"{_plain(match['t4'])} by {_plain(match['writers'])}", match.start(), match.end(), _keys(match["t4"], match["writers"]))
    of_studies = bool(_OF_STUDIES.search(sentence))
    for match in _STUDY.finditer(sentence):
        # "Rates and Thresholds (2027)" is a heading; "(Brennan and Osei, 2012)" and "Dunning and Kruger (1999) tested ..." are works.
        cited = "et al" in match["authors"] or re.search(r"\([^()]*$", sentence[:match.start()]) and match["y2"]
        if not cited and not of_studies and not about_works:
            continue
        add("study", f"{_plain(match['authors'])}{'.' if match['authors'].rstrip('.').endswith(' al') else ''} ({match['y1'] or match['y2']})", match.start(), match.end(), _keys(match["authors"].replace("et al", "")))
    if of_studies:
        for match in _ONE_AUTHOR.finditer(sentence):
            add("study", f"{match['authors']} ({match['year']})", match.start(), match.end(), _keys(match["authors"]))
        for match in _REPORT.finditer(sentence):
            said = _plain(match[0])
            if match["year"] or re.search(rf"\b{_YEAR}\b", said):                                        # without a year there is nothing exact to know
                add("report", said, match.start(), match.end(), _keys(re.sub(r"^\w+\s+", "", said)))
    return sorted(found, key=lambda work: work.start)


# ------------------------------------------------------------------------------------------------- reading a reply


#: What follows an unknown work and only speaks of it: "It argues ...", "In that case, the court held ...".
_RESTS_ON_IT = re.compile(
    r"(?i)^\W*(?:(?:and|but|so|also)\s+)?(?:this|that|these|those|it|its|they|their|he|his|she|her|such|there|"
    r"in\s+(?:that|this|it|the)\s*(?:case|ruling|decision|study|paper|book|experiment)?|"
    r"the\s+(?:latter|former|same|court|judges?|justices?|ruling|decision|case|opinion|plaintiff|defendant|authors?|stud(?:y|ies)|researchers?|team|paper|findings?|results?|experiment|participants|book|author|writer))\b")
_COUNTS = {word: number for number, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}


@dataclass
class _Line:
    text: str
    lead: str = ""                      # the bullet's mark, kept when the line's text changes
    heading: bool = False
    sentences: list[str] = field(default_factory=list)
    works: dict[int, list[Work]] = field(default_factory=dict)


def _is_heading(line: str) -> bool:
    plain = _MARKS.sub("", line).strip()
    if not plain or _BULLET.match(line) or plain.startswith("|"):
        return False
    return bool(re.match(r"#{1,6}\s", plain) or plain.endswith(":") or re.fullmatch(r"\s*\*\*[^*]+\*\*[.:]?\s*", line)
                or (len(plain.split()) <= 8 and not re.search(r"[.!?;,]$", plain) and plain[:1].isupper()))


def _read(answer: str, *, about_law: bool, about_works: bool) -> list[_Line]:
    lines = [_Line(text) for text in str(answer or "").split("\n")]
    fenced = False
    for line in lines:
        raw = line.text
        if raw.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or not raw.strip():
            continue
        bullet = _BULLET.match(raw)
        line.lead = bullet["lead"] if bullet else ""
        line.heading = _is_heading(raw)
        body = raw[len(line.lead):]
        line.sentences = [body] if line.heading or raw.strip().startswith("|") else [part.strip() for part in split_sentences(body) if part.strip()]
        for index, sentence in enumerate(line.sentences):
            found = works_in(sentence, about_law=about_law, about_works=about_works, item=index == 0 and (bool(bullet) or line.heading))
            if found:
                line.works[index] = found
    return lines


def _without(sentence: str, unknown: list[Work], known: list[Work]) -> str | None:
    """The sentence without its unknown works, or None when it goes whole: it only rests on them."""
    text = sentence
    for work in sorted(unknown, key=lambda item: item.start, reverse=True):
        start, end = work.start, work.end
        opened = max(text.rfind("(", 0, start + 1), text.rfind("[", 0, start + 1))
        closes = [spot for spot in (text.find(")", end), text.find("]", end)) if spot >= 0]
        if opened >= 0 and closes and not re.search(r"[)\]]", text[opened + 1:start]):
            inside = text[opened + 1:min(closes)]
            parts = re.split(r"\s*;\s*", inside)
            name = text[start:end]
            kept = [part for part in parts if name not in part]
            text = (text[:opened + 1] + "; ".join(kept) + text[min(closes):]) if kept else text[:opened].rstrip() + text[min(closes) + 1:]
            continue
        if not known:
            return None
        # One of several in a row ("... by Cal Newport and *The Quiet Desk* by Dana Holt"): only it goes, with its comma or "and".
        before, after = text[:start].rstrip(" *_\"“"), text[end:].lstrip("*_\"”")
        if joined := re.search(r"(?:,\s*(?:and|or)|,|\s(?:and|or|&))$", before):
            text = before[:joined.start()] + after
        elif joined := re.match(r"\s*(?:,\s*(?:and|or)|,|(?:and|or|&)\b)\s*", after):
            text = text[:start] + after[joined.end():]
        else:
            return None
    text = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", text)).strip()
    return text if re.search(r"\w", text) else None


def _taken_out(lines: list[_Line], unknown: set[str]) -> tuple[str, set[str]]:
    """The reply without the unknown works and what only rests on them, and the names that went."""
    out: list[str | None] = [line.text for line in lines]
    removed: set[str] = set()
    first = next((index for index, line in enumerate(lines) if line.sentences and not line.heading), -1)
    dropped_from: int | None = None                                      # an item or a section that goes with what stands under it
    section = False
    for index, line in enumerate(lines):
        indent = len(line.text) - len(line.text.lstrip())
        if dropped_from is not None and line.text.strip():
            if section and not line.heading or not section and indent > dropped_from and (line.lead or indent > dropped_from + 1):
                out[index] = None
                continue
            dropped_from = None
        if not line.works:
            continue
        gone = {spot: [work for work in works if work.name in unknown] for spot, works in line.works.items()}
        if not any(gone.values()):
            continue
        names = {work.name for works in gone.values() for work in works}
        opens = gone.get(0, [])
        # "Mueller & Oppenheimer (2014)" on a line of its own, and "- Published in Psychological Science" under it: the line went, the bullet stayed.
        below = next((later for later in lines[index + 1:] if later.text.strip()), None)
        heads_a_list = not line.lead and len(line.sentences) == 1 and below is not None and bool(below.lead) and not re.match(r"\s*(?:#|\*\*)|.*:\s*$", line.text)
        if opens and (line.heading or heads_a_list or line.lead) and index != first and len(line.works[0]) == len(opens):
            if line.heading or opens[0].start <= 12:                     # the item or the section is about this work
                out[index], removed = None, removed | names
                dropped_from, section = (indent - 1 if heads_a_list else indent), line.heading and not heads_a_list
                continue
        kept: list[str] = []
        leaning = False
        for spot, sentence in enumerate(line.sentences):
            if leaning and _RESTS_ON_IT.match(sentence):
                continue
            leaning = False
            if not gone.get(spot):
                kept.append(sentence)
                continue
            new = _without(sentence, gone[spot], [work for work in line.works[spot] if work.name not in unknown])
            if new is None and index == first and spot == 0:
                kept.append(sentence)                                    # the direct answer stays; the note says it is unconfirmed
                continue
            removed |= {work.name for work in gone[spot]}
            if new is None:
                leaning = True
            else:
                kept.append(new)
        out[index] = (line.lead + " ".join(kept)) if kept else None
    _close_ranks(lines, out)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(text for text in out if text is not None)).strip(), removed


def _close_ranks(lines: list[_Line], out: list[str | None]) -> None:
    """A heading or lead line whose whole list went goes too, a list counts on without gaps, "five books" is made to fit."""
    for index, line in enumerate(lines):
        if out[index] is None or not line.heading and not line.text.rstrip().endswith(":"):
            continue
        below = []
        for later in range(index + 1, len(lines)):
            if lines[later].heading or below and lines[later].text.strip() and not lines[later].lead and line.text.rstrip().endswith(":"):
                break
            if lines[later].text.strip():
                below.append(later)
        if below and all(out[later] is None for later in below):
            out[index] = None
    numbered = [index for index, line in enumerate(lines) if re.match(r"\d", line.lead)]
    runs: list[list[int]] = []
    for index in numbered:
        start = int(re.match(r"\d+", lines[index].lead)[0])
        if runs and start == int(re.match(r"\d+", lines[runs[-1][-1]].lead)[0]) + 1:
            runs[-1].append(index)
        else:
            runs.append([index])
    for run in runs:
        left = [index for index in run if out[index] is not None]
        if len(left) == len(run) or not left:
            continue
        count = int(re.match(r"\d+", lines[run[0]].lead)[0])
        for place, index in enumerate(left):
            out[index] = re.sub(r"^\d+", str(count + place), out[index])
        for index in range(run[0] - 1, -1, -1):
            if not lines[index].text.strip():
                continue
            said = out[index]
            if said is not None:
                number = next((word for word, value in _COUNTS.items() if value == len(run)), str(len(run)))
                fewer = next((word for word, value in _COUNTS.items() if value == len(left)), str(len(left)))
                out[index] = re.sub(rf"\b(?:{number}|{len(run)})\b(?=\s+\w)", lambda match: (fewer.capitalize() if match[0][0].isupper() else fewer) if match[0].isalpha() else str(len(left)), said, count=1, flags=re.I)
            break


# ------------------------------------------------------------------------------------------------------------ check


@dataclass
class WorksCheck:
    """What the check did to one reply."""
    text: str
    known: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    marked: list[str] = field(default_factory=list)
    #: The search that would find real ones when the owner says "yes".
    search: str = ""
    #: The owner asked for works by name, and at least half of those the brain named don't stand.
    wanted: bool = False
    milliseconds: float = 0.0

    @property
    def changed(self) -> bool:
        return bool(self.left_out or self.marked)

    def record(self) -> dict[str, object]:
        return {"known": self.known, "left_out": self.left_out, "marked": self.marked, "ms": round(self.milliseconds, 1)}


#: Ends the note, so that "yes" starts the search (assistant._note_search_offer reads the offer).
OFFER = "Want me to search for one?"
OFFER_MORE = "Want me to search for them?"


def note(kinds: list[str], left_out: list[str], marked: list[str]) -> str:
    """What was left out or stays unconfirmed, in a line or two."""
    said = []
    if len(marked) == 1:
        said.append(f"I can't confirm that {marked[0]} exists, so check it before you rely on it.")
    elif marked:
        said.append(f"I can't confirm that these exist, so check them before you rely on them: {'; '.join(marked)}.")
    if left_out:
        one, more = _SAID[kinds[0]] if len(set(kinds)) == 1 else ("a source", "sources")
        named = "; ".join(left_out[:3]) + ("; and others" if len(left_out) > 3 else "")
        said.append(f"I left out {one} I would have named, because I'm not sure it exists: {named}." if len(left_out) == 1
                    else f"I left out {len(left_out)} {more} I would have named, because I'm not sure they exist: {named}.")
    said.append(OFFER if len(left_out) + len(marked) == 1 else OFFER_MORE)
    return " ".join(said)


def _given(work: Work, text: str) -> bool:
    """The work stands in ``text``: every telling word of its name does."""
    return bool(text) and all(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) for word in work.words)


def check(answer: str, question: str, certainty: Certainty | None, *, context: str = "") -> WorksCheck:
    """``answer`` without the works its writer does not know when asked about each one alone.

    ``certainty`` gives, for a list of (kind, name), how sure the brain is of each; ``context`` is what the owner said
    and gave and what HAYAT read for this answer: a work named there is not the brain's own.
    """
    started = time.perf_counter()
    result = WorksCheck(answer)
    if certainty is None or not answer:
        return result
    lines = _read(answer, about_law=bool(_LEGAL.search(question)), about_works=bool(_ASKS_FOR_WORKS.search(question)))
    known_text = f"{question}\n{context}".casefold()
    works: dict[str, Work] = {}
    for line in lines:
        for found in line.works.values():
            for work in found:
                if work.name not in works and not _given(work, known_text):
                    works[work.name] = work
    asked = list(works.values())[:MOST]
    if not asked:
        return result
    try:
        sure = certainty([(_WHAT[work.kind], work.name) for work in asked])
    except Exception:
        log_swallowed(_log, "asking the brain which of the works it named it knows")
        return result
    for work, value in zip(asked, sure):
        work.sure = value
    unknown = [work for work in asked if work.sure is not None and work.sure < KNOWN_FROM]
    result.known = [work.name for work in asked if work.sure is not None and work.sure >= KNOWN_FROM]
    if unknown:
        names = {work.name for work in unknown}
        text, removed = _taken_out(lines, names)
        result.left_out = [work.name for work in unknown if work.name in removed]
        result.marked = [work.name for work in unknown if work.name not in removed]
        result.search = question
        result.wanted = bool(_ASKS_FOR_WORKS.search(question)) and len(result.known) <= len(asked) / 2
        if not text:                                                     # nothing would be left: said plainly instead
            text, result.marked, result.left_out = answer.rstrip(), [work.name for work in unknown], []
        kinds = [work.kind for work in unknown if work.name in removed] or [unknown[0].kind]
        result.text = f"{text}\n\n{note(kinds, result.left_out, result.marked)}"
    result.milliseconds = (time.perf_counter() - started) * 1000
    return result
