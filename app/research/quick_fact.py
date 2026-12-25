"""One fact, looked up the way a person does it: a search or two, the few pages that say it, one or two sentences.

"Who is the CEO of Nestlé now?" went through the same run as "What is known about microplastics in the blood?": six searches one after the
other, twenty pages, three paragraphs, 26 seconds. Of 24 such everyday questions (22 December 2026, 716 seconds together) eight were not
answered or answered wrongly: the brain was not told what day it is, so "this year" was another year's winner; the prices of a page's table
were no "statements" and were dropped; and with twenty pages of many years before it, it told all of them.

``single_fact`` says whether a question asks for one value, name, date or place; everything else keeps the full research. For such a question:

1. the question as it was asked and its bare words with the year are searched at the same time;
2. the pages that promise most are read side by side, and one that is still loading when enough others are there is left behind;
3. of each page only the lines around the question's words are taken, first of all those that hold the kind of thing asked for (an amount for
   "how much", a name for "who"), tables and lists included;
4. the brain answers in one or two sentences from these lines, knowing today's date;
5. code checks that every figure and name stands in the lines, that the pages it names exist, and counts how many publishers say it.

"How old is the current Pope?" takes two such looks: who that is, then how old he is.

An answer that is not in the pages or fails the check is no answer: the full research runs as it did before. The pages go through the same
checks as in the full research (robots rules, refusals, hidden instructions), and what is stored are the pages' own lines.
"""
from __future__ import annotations

import concurrent.futures
import ctypes
import logging
import re
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from app import concurrency
from app.logging import log_swallowed
from app.models.base import Message
from app.pointing_words import without_false_pointers
from app.research.freshness import comes_next, is_over
from app.research.models import Claim, ClaimStatus, ResearchResult, SearchResult, SourceDocument, SupportType
from app.research.sentences import split_sentences
from app.research.text import folded

_log = logging.getLogger(__name__)

PAGES = 6
#: Further ones that take the place of pages that refuse or hold nothing.
SPARE = 5
#: How many pages the brain is given, and how much of each.
SHOWN = 4
LINES_OF_A_PAGE = 850
PAGE_BYTES = 3 * 1024 * 1024
#: When enough pages are there: (seconds since the reading began, pages with the kind of thing asked for).
ENOUGH = ((0.0, 5), (1.5, 4), (2.5, 3), (4.0, 2), (6.0, 1))
PATIENCE = 8.0

# ----------------------------------------------------------------------------------------------- which questions
_OPENING = re.compile(
    r"(?i)^\W*(?:(?:hey|hi|hello|ok|okay|so|and|well|please|hayat)\b[\s,!.]*)*"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:tell\s+me|find\s+out|look\s+up|check)\s+|"
    r"(?:tell\s+me|find\s+out|look\s+up|check|search\s+(?:the\s+(?:web|internet)\s+)?for|google|do\s+you\s+know|"
    r"i\s+(?:want|need|would\s+like|'d\s+like)\s+to\s+know)\s+)?")
_ATTRIBUTE = (
    r"(?:name|age|height|length|size|area|population|capital|currency|price|cost|fee|fare|rate|rates|salary|wage|wages|tax|vat|version|release|"
    r"date|year|number|score|result|record|speed|distance|weight|depth|width|temperature|value|worth|revenue|turnover|profit|market\s+cap|gdp|"
    r"debt|inflation|unemployment|percentage|share|limit|minimum|maximum|average|nationality|language|address|location|headquarters|postcode|"
    r"zip\s+code|phone\s+number|opening\s+hours|deadline|title|winner|champion|president|prime\s+minister|chancellor|king|queen|monarch|pope|"
    r"ceo|chief\s+executive|chairman|chair|mayor|governor|minister|secretary|head|leader|captain|coach|manager|owner|founder|author|director|"
    r"host|capacity|range|duration|budget|penalty|fine|allowance|threshold|lifespan|boiling\s+point|melting\s+point|chemical\s+symbol|motto|"
    r"anthem|slogan)")
_POST = (
    r"(?:pope|king|queen|monarch|emperor|sultan|emir|(?:vice[\s-]+)?president|prime\s+minister|chancellor|ceo|chief\s+executive(?:\s+officer)?|"
    r"chair(?:man|woman|person)?|head|leader|mayor|governor|captain|(?:head\s+)?coach|manager|founder|co-?founder|owner|first\s+lady|"
    r"(?:foreign|finance|defen[cs]e|home|health|education)\s+(?:minister|secretary)|director|editor|host|presenter)")
_ASKS = re.compile(rf"""(?ix)^(?:
    who(?:'s|\s+(?:is|was|are|were|will\s+be|won|wins|wrote|sang|sings|made|makes|invented|discovered|founded|owns|owned|runs|leads|led|plays|
        played|directed|painted|built|designed|created|composed|hosts|hosted|scored|beat|defeated|holds|held|became|came\s+(?:first|second|third)|
        currently\s+\w+|now\s+\w+|manages|coaches|presents|produced|developed))\b
  | (?:what|which)(?:'s|\s+(?:is|was|are|were|will\s+be))\s+
        (?=.*\b(?:{_ATTRIBUTE}s?|\w{{3,}}est|most\s+\w+|least\s+\w+|latest|newest|next|last|current|first|only)\b)
  | how\s+(?:much|many|old|tall|high|long|far|big|large|deep|wide|fast|heavy|hot|cold|expensive|often|late|early|thick|loud|bright)\b
  | when(?:'s|\s+(?:is|was|are|were|did|does|do|will))\b
  | where(?:'s|\s+(?:is|was|are|were|did|does|do|will))\b
  | (?:(?:in|on|at|for|to)\s+)?(?:what|which)\s+(?:country|city|town|team|company|year|day|date|month|time|player|person|actor|actress|singer|
        band|film|movie|song|album|book|party|club|state|county|version|airline|airport|language|currency|colou?r|channel|number|age|percentage|
        share|percent|brand|model|planet|ocean|river|mountain|continent|president|king|queen|author|university|school|museum|street|station)\b
)""")
#: A short group of words that names one value without a question word: "current Bank of England base rate", "Lisbon population".
_NAMES_A_VALUE = re.compile(
    rf"(?i)\b(?:current|latest|newest|today'?s)\b.*\b{_ATTRIBUTE}\b"
    rf"|\b{_ATTRIBUTE}\b.*\b(?:now|today|currently|right\s+now|at\s+the\s+moment)\b"
    r"|\blatest\s+(?:stable\s+)?(?:version|release)\b"
    rf"|^(?:[\w'’&.-]+\s+){{1,5}}{_ATTRIBUTE}(?:\s+(?:in\s+)?(?-i:[A-Z])[\w.]*){{0,3}}(?:\s+(?:19|20)\d\d)?$"
    rf"|^{_ATTRIBUTE}\s+of\s+")
#: Words that ask for more than one fact, for a judgement, or for something where one quick look would not do.
_MORE = re.compile(r"""(?ix)\b(?:
    why|how\s+come|how\s+(?:do|does|did|can|could|should|would|to)|explain\w*|compar\w+|difference|differ|vs|versus|better|best|worst|
    worth\s+(?:it|buying|getting)|should|pros|cons|advantages?|disadvantages?|reviews?|recommend\w*|opinions?|controvers\w*|evidence|
    stud(?:y|ies)|research\w*|papers?|news|happen(?:ed|ing|s)?|histor(?:y|ical)|overview|summar\w+|details?|guide|tutorial|causes?|effects?|
    impact|safe(?:ty|ly)?|danger\w*|risks?|symptoms?|treatments?|cure[sd]?|dos(?:e|es|age)|overdose|pills?|tablets?|medicines?|medications?|
    pregnan\w*|examples?|everything|in\s+depth|deeply|cite|citation\w*|sources?|rumou?r\w*|alleged\w*|is\s+it\s+true|myths?|conspirac\w*|
    lists?|all\s+(?:the|of|known)|each\s+of|legal(?:ly)?(?!\s+(?:age|limit|minimum|maximum|drinking|voting|driving|smoking|working)\b)|allowed|lawsuit|for\s+me|to\s+me|
    situation|status|outlook|trends?|cris[ie]s|relationship|polic(?:y|ies)|stance|strateg\w+|meaning|purpose|importance|
    benefits?|problems?|issues?|plans?|future|ways?|methods?|approach\w*|ideas?|reasons?|things?|tips|steps?|weather|forecast|
    latest\s+(?:on|in|from|about|with|developments?|updates?)|most\s+(?:important|beautiful|effective|useful|interesting|common))\b""")
#: "US" is a country, "us" is not, except in "the us".
_OWN = re.compile(r"(?i)\b(?:my|mine|our|ours|i|me|we|your|yours|you|yourself)\b|(?<!\bthe\s)(?<!\bin\s)(?-i:\bus\b)")
_TWO = re.compile(r"(?i)\b(?:and|or|but|then)\s+(?:who|what|when|where|which|how|why|is|are|was|were|does|do|did|also)\b|\?.*\w.*\?")
_WHO_BY_ROLE = re.compile(rf"(?i)\b(?:the|an?)\b|['’]s\s+\w|\bof\b|\b{_POST}\b|\bin\s+charge\b|\bbehind\b")
#: Words that take their meaning from what was said before: then the question is what they were read as.
_LEANS = re.compile(r"(?i)\b(?:it|its|he|him|his|she|her|hers|they|them|their|theirs|that|those|these|this|ones?|same|others?|another)\b"
                    r"|(?<!are\s)(?<!is\s)(?<!was\s)(?<!were\s)\bthere\b")
#: "this year", "does it take to …", "is it from … to …": no thing named before is meant.
_NO_THING = re.compile(r"(?i)\b(?:does|did|will|would)\s+it\s+(?:take|cost)\s+(?=to\b|for\b|from\b)|\bis\s+it\s+(?=from\b|to\b|between\b)")


_WHEN_AND_WHERE = re.compile(r"(?i)^(?:when\s+and\s+where|where\s+and\s+when)\b")
_AND_WHERE = re.compile(r"(?i)^((?:when|where)\b.*?),?\s+and\s+(?:when|where)$")
#: Where one was won, "best actress" is a prize: no judgement is asked for.
_A_PRIZE = re.compile(r"(?i)\b(?:won|win|wins|winner|oscars?|academy\s+awards?|baftas?|emmys?|grammys?|golden\s+globes?|awards?|prize)\b")


def _time_and_place(text: str) -> str:
    """"When and where is the next expo", "when are the next Olympics and where": one question, a page says both in one line."""
    return _AND_WHERE.sub(r"\1", _WHEN_AND_WHERE.sub("when", text))


def plainly(question: str) -> str:
    """The question without "can you tell me", its last marks and a "please"."""
    text = " ".join(str(question or "").split())
    text = _OPENING.sub("", text, count=1)
    return re.sub(r"(?i)[\s,]*\b(?:please|thanks|thank\s+you|hayat)\b[\s.!?]*$", "", text).strip(" \t.,;:!?")


def one_fact(question: str) -> bool:
    """Whether the question asks for one value, name, date or place that a page states."""
    text = plainly(question)
    if not 2 <= len(text.split()) <= 18 or re.search(r"https?://|www\.|[\\{}<>`]|\n", str(question)):
        return False
    judged = _time_and_place(re.sub(r"(?i)\bbest\b", " ", text) if _A_PRIZE.search(text) else text)
    if any(pattern.search(judged) for pattern in (_MORE, _OWN, _TWO)):
        return False
    if re.match(r"(?i)who(?:'s|\s+(?:is|was|are|were))\b", text) and not _WHO_BY_ROLE.search(text):
        return False                                                 # "who is Sadiq Khan?" asks about a person, not for a name
    return bool(_ASKS.match(judged) or (len(text.split()) <= 9 and _NAMES_A_VALUE.search(text)))


def single_fact(asked: str, searched: str = "") -> str:
    """The question a quick look can settle: the owner's own words or, when these lean on the conversation ("how old is he?"), what
    they were read as; "" when it is not a question for one fact."""
    for text in (asked, searched):
        if text and one_fact(text) and not _LEANS.search(_NO_THING.sub(" ", without_false_pointers(plainly(text)))):
            return plainly(text)
    return ""


# ----------------------------------------------------------------------------------------------- what is asked for
_MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
_MONEY = (r"(?:[$€£¥₹₩₺]\s?\d|\b(?:usd|eur|gbp|inr|aed|jpy|chf|cad|aud|sek|nok|dkk|pln|sar|pkr|sgd|hkd|cny|krw|try|zar|brl|mxn|rs\.?)\s?\d|"
          r"\d[\d.,]*\s?(?:dollars?|euros?|pounds?|pence|cents?|p\b|usd|eur|gbp|inr|aed|rupees?|dirhams?|yen|yuan|won|francs?|"
          r"(?:million|billion|trillion|bn|m)\s+(?:dollars?|euros?|pounds?)))")
#: In this order: the words that ask for a kind of thing.
_ASKED_FOR = tuple((kind, re.compile(rf"(?i){words}")) for kind, words in (
    ("age", r"^how\s+old\b|(?<!retirement\s)(?<!pension\s)(?<!voting\s)(?<!drinking\s)(?<!minimum\s)(?<!legal\s)(?<!average\s)(?<!median\s)(?<!driving\s)\bage\b"),
    ("name", r"^who(?:se|m|'s)?\b"),
    ("date", r"^when\b|\b(?:what|which)\s+(?:date|day|year|month|time)\b|\bdate\b|\bdeadline\b"),
    ("share", r"\b(?:percentage|percent|per\s+cent|share\s+of|vat|inflation|unemployment)\b|\b(?:interest|base|tax|mortgage|growth|literacy|birth|"
              r"approval|divorce|crime|success|funds|repo|deposit)\s+rates?\b|\b(?:corporation|income|sales)\s+tax\b"),
    ("money", r"^how\s+(?:much|expensive)\b(?!\s+(?:water|time|sugar|salt|protein|energy|power|oil|gas|food|rain|snow|land|space|memory|"
              r"caffeine|sleep|does\s+\S+(?:\s+\S+)?\s+weigh))|"
              r"\b(?:price|cost|fee|fare|salary|wages?|revenue|turnover|profit|market\s+cap|gdp|debt|allowance|fine|budget|net\s+worth)\b"),
    ("version", r"\b(?:version|release)\b"),
    ("number", r"^how\s+(?:many|tall|high|long|far|big|large|deep|wide|fast|heavy|hot|cold|thick|loud|much)\b|\b(?:population|number|height|"
               r"length|size|area|age|speed|distance|weight|depth|width|temperature|score|capacity|record)\b"),
    ("name", rf"\b(?:{_POST}|author|winner|champion)\b"),
))
#: What such a thing looks like in a line of a page.
_SHAPES: dict[str, re.Pattern[str]] = {
    "age": re.compile(r"(?i)\b(?:1[0-9]|20)\d\d\b|\byears?[\s-]old\b|\baged?:?\s\d"),
    "money": re.compile(rf"(?i){_MONEY}"),
    "share": re.compile(r"(?i)\d\s?(?:%|per\s?cent\b|percent)"),
    "date": re.compile(rf"(?i)\b(?:{_MONTHS})\b|\b(?:1[0-9]|20)\d\d\b|\b\d{{1,2}}[:.]\d{{2}}\b"),
    "version": re.compile(r"\b[vV]?\d+(?:\.\d+)+\b|\bversion\s+\d"),
    "name": re.compile(r"\b[A-ZÀ-Þ][\w'’.-]+\s+(?:(?:de|da|van|von|al|el|bin|ibn|di|la|le)\s+)?[A-ZÀ-Þ][\w'’-]+"),
    "number": re.compile(r"\d"),
}


def kind_of(question: str) -> str:
    """What is asked for: "age", "name", "date", "share", "money", "version", "number" or "" (anything)."""
    text = _time_and_place(plainly(question))
    return next((kind for kind, words in _ASKED_FOR if words.search(text)), "")


#: Values that are other ones next year. The brain gave the ECB's rate, a cut and its month from memory, all three wrong (22 December 2026).
_RATE = re.compile(
    r"(?i)\b(?:interest|base|bank|policy|key|deposit|refinancing|repo|lending|mortgage|prime|savings|inflation|unemployment|exchange|funds|vat|"
    r"income\s+tax|corporation\s+tax|corporate\s+tax|sales\s+tax|national\s+insurance|social\s+security)\s+(?:tax\s+)?rates?\b|"
    r"\b(?:minimum|living)\s+wage\b|\b(?:tv|television)\s+licen[cs]e\b|\bcongestion\s+charge\b|\btuition\s+fees?\b|\bpersonal\s+allowance\b|"
    r"\b(?:retirement|pension)\s+age\b|\b(?:national|public|government)\s+debt\b|\bmarket\s+cap\b|\bnet\s+worth\b|"
    # What a law allows is looked up too: France's motorways were given 110 km/h, the limit in rain (it is 130).
    r"\bspeed\s+limits?\b(?!\s+of\s+(?:light|sound))|\b(?:drink(?:ing)?[\s-]+driv\w+|blood[\s-]+alcohol|alcohol)\s+(?:content\s+)?limits?\b|"
    r"\b(?:drinking|voting|driving|smoking|gambling)\s+age\b|\bage\s+of\s+consent\b|\b(?:duty[\s-]free|baggage|luggage)\s+(?:allowances?|limits?)\b")
#: Records of what people build and do: the longest tunnel was told from memory with one in the list that doesn't exist (2026-12-22). The
#: highest mountain and the longest river stay what they are.
_A_RECORD = re.compile(
    r"(?i)\b(?:(?:tall|long|larg|bigg|fast|high|old|young|deep|heavi|small|rich|strong|short|wid|expensiv|busi|wealthi)est|most\s+(?:expensive|valuable|powerful|"
    r"visited|watched|followed|subscribed|streamed|populous|decorated|successful))\s+(?:[\w'’-]+\s+){0,3}?(?:tunnels?|bridges?|buildings?|skyscrapers?|towers?|"
    r"statues?|stadiums?|airports?|ports?|ships?|boats?|yachts?|planes?|airplanes?|aircraft|jets?|helicopters?|cars?|motor(?:cycle|bike)s?|trains?|railways?|metros?|"
    r"dams?|hotels?|malls?|(?:super)?computers?|telescopes?|(?:ferris\s+|observation\s+)?wheels?|(?:roller\s*)?coasters?|elevators?|escalators?|cranes?|rockets?|"
    r"satellites?|wind\s+turbines?|solar\s+(?:farm|park|plant)s?|power\s+(?:plant|station)s?|batter(?:y|ies)|compan(?:y|ies)|banks?|employers?|person|people|man|"
    r"woman|men|women|human|billionaires?|athletes?|sprinters?|footballers?|youtubers?|channels?|museums?|flights?|cit(?:y|ies)|paintings?|films?|movies?)\b")
#: "The last" of these is the one before the next; the last tsar and the last battle of a war stay what they are.
_COMES_AGAIN = re.compile(
    r"(?i)\b(?:last|latest|most\s+recent|previous)\s+(?:[\w'’-]+\s+){0,2}?(?:olympics?|games|world\s+cup|expo|elections?|referendum|census|super\s+bowl|eurovision|"
    r"championships?|tournament|final|grand\s+prix|season|series|album|film|movie|book|single|launch|landing|summit|budget|conclave|eruption|earthquake)\b|"
    r"\blast\s+time\b|\b(?:did|has|have|was|were)\b.{2,60}\blast\s+(?:win|won|happen(?:ed)?|erupt(?:ed)?|play(?:ed)?|me[et]t|host(?:ed)?|visit(?:ed)?|scored?|los[et]|"
    r"qualif(?:y|ied)|released?|held|seen|changed?|champions)\b")
_HOLDER = re.compile(rf"(?i)^who(?:'s|\s+(?:is|are))\s+(?:the\s+)?(?:(?:current|new|present|sitting|acting)\s+)?(?:[\w.&'’-]+\s+){{0,3}}?{_POST}\b"
                     r"|^who\s+(?:runs|leads|owns|manages|coaches|heads|chairs|captains|hosts|presents)\b")
_THEN = re.compile(r"(?i)\b(?:was|were|did|had|former|first|original|ever|invented|founded|founder)\b|\b(?:in|during|of|from|since|before|after|until)\s+(?:the\s+)?1\d\d\d\b|\b1\d\d\d\b")


def asks_what_changes(question: str) -> bool:
    """Whether the one fact asked for is likely another one than the brain learnt: who holds a post, a rate, a wage, the latest version,
    what comes next."""
    text = plainly(question)
    if re.search(r"\b1\d\d\d\b", text) is None and one_fact(question) and (
            # "Where was the last world expo?" is told in the past, and changes; so does "the most expensive car ever made".
            _COMES_AGAIN.search(text) or _A_RECORD.search(text) and not re.search(r"(?i)\b(?:was|were|did|had)\b", text)):
        return True
    if not one_fact(question) or _THEN.search(text) or _LEANS.search(_NO_THING.sub(" ", without_false_pointers(text))):
        return False
    return bool(_HOLDER.search(text) or person_meant(text) or _RATE.search(text) or kind_of(text) == "version" or re.search(r"(?i)\bnow$", text)
                or comes_next(text))


# ----------------------------------------------------------------------------------------------- the searches
_FILLER = frozenset("""a an the is are was were be been being do does did will would can could has have had who whom whose what which when where how much many
 there here it its this that these those now currently current right moment today please exactly about approximately in on at of for to by from with and or
 as so just only really actually still usually normally typically s""".split())


_LATEST = re.compile(r"(?i)\b(?:latest|newest|last|most\s+recent)\b")


def _in_the_present(text: str) -> bool:
    if re.search(r"(?i)\b(?:now|current(?:ly)?|latest|newest|today|this\s+(?:year|month|week|season)|at\s+the\s+moment|right\s+now)\b", text):
        return True
    past = r"(?i)\b(?:was|were|did|won|wrote|invented|born|died|built|founded|discovered)\b|\b(?:1\d|20)\d\d\b"
    return bool(re.search(r"(?i)\b(?:is|are|does|do|costs?|has|have|live[sd]?)\b|'s\b", text) and not re.search(past, text))


def with_the_date(text: str, today: date) -> str:
    """"this year", "last month" and "yesterday" as the dates they are today: a search engine matches the words, not the day."""
    from app.research.freshness import dated_query

    return dated_query(text, today) or text


def asked_year(question: str, today: date) -> tuple[int, bool]:
    """The year an answer has to be from, and whether the question names it: (2026, True) for "who won Wimbledon this year?", last year for
    what is so now, 0 when the day makes no difference."""
    years = [int(year) for year in re.findall(r"\b(20\d\d)\b", with_the_date(plainly(question), today))]
    return (max(years), True) if years else (today.year - 1 if _in_the_present(plainly(question)) else 0, False)


def searches(question: str, today: date, meant: str = "") -> list[str]:
    """What is searched for: the question as it was asked, and its bare words with the year when it is about now.

    ``meant`` is the same question with the meaning of an ambiguous word added ("jaguar animal"), for the searches only."""
    asked = with_the_date(plainly(meant or question), today)
    asked = re.sub(r"(?i)[\s,]*\b(?:right\s+now|now|currently|at\s+the\s+moment|today)$", "", asked).strip()
    words = [word for word in re.findall(r"[^\s?!,;:]+", asked) if word.lower().strip("'’.") not in _FILLER]
    if re.search(r"(?i)^who\s+(?:has\s+)?w[io]ns?\b", asked):             # "winner Wimbledon 2026" finds it, "won Wimbledon 2026" old stories
        words = ["winner", *(word for word in words if word.lower() not in {"won", "win", "wins"})]
    elif re.search(r"(?i)^how\s+old\b", asked):
        words = [*(word for word in words if word.lower() != "old"), "born", "age"]
    elif re.search(r"(?i)^how\s+(?:tall|high)\b", asked):
        words = ["height", *(word for word in words if word.lower() not in {"tall", "high"})]
    elif re.search(r"(?i)^how\s+many\s+people\s+live\b", asked):
        words = ["population", *(word for word in words if word.lower() not in {"people", "live"})]
    elif re.search(r"(?i)^how\s+much\b", asked) and kind_of(question) == "money" and not re.search(
            r"(?i)\b(?:costs?|price|worth|earns?|paid|pays?|weighs?)\b", asked):
        words.append("price")
    bare = " ".join(words)
    if (_in_the_present(plainly(question)) or _LATEST.search(asked)) and not re.search(r"\b(?:1\d|20)\d\d\b", bare):
        # Late in a year what comes next is mostly in the following one: "next world expo 2026" finds none, "2027" its own site.
        bare = f"{bare} {today.year + (comes_next(asked) and today.month > 6)}"
    return list(dict.fromkeys(text for text in (asked, bare) if len(text.split()) >= 2))[:2]


# ----------------------------------------------------------------------------------------------- a person named by what they are
_OF_A_PERSON = r"(?:age|height|birthday|date\s+of\s+birth|birthplace|net\s+worth|nationality|real\s+name|full\s+name)"
_ABOUT_A_PERSON = re.compile(rf"(?i)^how\s+(?:old|tall|rich)\s+is\b|\bborn\b|\b{_OF_A_PERSON}\b")
_FIRST_WORDS = re.compile(rf"(?i)^(?:how\s+(?:old|tall|rich)\s+is|(?:when|where)\s+(?:was|is)|what(?:'s|\s+is)(?:\s+the\s+{_OF_A_PERSON}\s+of)?)\s+")
_WHOSE = re.compile(
    rf"(?i)(?:the\s+)?(?:(?:current|new|present|sitting)\s+)?(?:"
    rf"{_POST}\s+of\s+(?:the\s+)?[\w&.-]+(?:\s+(?!born\b|now\b|today\b|from\b|married\b|live\b)[\w&.-]+){{0,3}}?"
    rf"|(?:[\w&.-]+(?:['’]s)?\s+){{0,2}}?{_POST})(?=['’]s\s|\s+(?:born|now|today|from|married|live|die[ds]?)\b|$)")
_NAME_RUN = re.compile(r"[A-ZÀ-Þ][\w'’.-]*(?:\s+(?:(?:de|da|van|von|al|el|bin|ibn|di|la|le)\s+)?[A-ZÀ-Þ][\w'’.-]*)*")


def person_meant(question: str) -> str:
    """The person an age or a birthplace is asked of when only what they are is said ("the current Pope"), or ""."""
    text = plainly(question)
    if not _ABOUT_A_PERSON.search(text):
        return ""
    found = _WHOSE.match(_FIRST_WORDS.sub("", text, count=1))
    return found.group(0).strip() if found else ""


def name_said(sentence: str, who: str) -> str:
    """The name in "The current Pope is Leo XIV, elected in May 2025", with "Pope", "King" or "Queen" before it; "" when there is none."""
    known = {word.lower() for word in re.findall(r"[\w'’]+", who)}
    known |= {"the", "a", "an", "since", "as", "in", "on", "his", "her", "sir", "mr", "mrs", "ms", "dr", "president", "pope", "king", "queen"}
    title = re.search(r"(?i)\b(?:pope|king|queen)\b", who)
    for run in _NAME_RUN.finditer(_CITE.sub(" ", sentence)):
        words = run.group().split()
        while words and words[0].lower().strip("'’.") in known:
            words.pop(0)
        name = " ".join(words).strip(" .,'’")
        if len(words) >= 2 and not re.match(rf"(?i)(?:{_MONTHS})\b", name):
            return f"{title.group().title()} {name}" if title else name
    return ""


# ----------------------------------------------------------------------------------------------- the lines of a page
def _stems(text: str) -> set[str]:
    from app.research.subject import _stems as stems

    return set(stems(text))


#: How pages say what a question asks in one word.
_ALSO_SAID = tuple((re.compile(rf"(?i)\b(?:{asked})\b"), said) for asked, said in (
    ("won|wins?|winner|champions?", "won winner champion beat defeated title victory"), ("ceo|chief executive", "ceo chief executive"),
    ("prime minister", "premier"), ("population|people live", "population inhabitants residents people"), ("how old|age|born", "born birth aged old"),
    ("cost|costs|price|how much", "costs price"), ("tall|high|height", "height tall high"), ("owns?|owner", "owned owner owns"),
))


def _also(question: str) -> set[str]:
    """The words pages use for what is asked, beside the question's own."""
    return set().union(*(_stems(said) for asked, said in _ALSO_SAID if asked.search(question)))


@dataclass
class Page:
    source: SourceDocument
    lines: list[str] = field(default_factory=list)
    #: Whether its lines hold the kind of thing asked for next to the question's words, and how well the best of them fits.
    holds: bool = False
    fits: float = 0.0

    @property
    def site(self) -> str:
        return _host(self.source.final_url)


_FIRST_PLACE = re.compile(r"(?i)^\W*(?:1\s*[.)|]|1st\b|winners?\s*[|:]|gold\b|champions?\s*[|:])")


def lines_about(text: str, title: str, question: str, today: date, most: int = LINES_OF_A_PAGE) -> tuple[list[str], bool, float]:
    """The lines of a page that speak of the question, in the page's order, whether one of them holds the kind of thing asked for, and how
    well the best fits."""
    wanted, shape = _stems(with_the_date(plainly(question), today)), _SHAPES.get(kind_of(question))
    about_title = len(wanted & _stems(title)) / max(1, len(wanted))
    wanted |= _also(question)
    # "1980 | Joop Zoetemelk | Netherlands" and "1. | Joop ZOETEMELK" are the answer, and share the fewest words with the question.
    years = re.findall(r"\b(?:1\d|20)\d\d\b", with_the_date(plainly(question), today))
    won = re.search(r"(?i)^(?:who|which|what)\b.*\bw[io]ns?\b", plainly(question))
    parts: list[str] = []
    for line in str(text or "").splitlines():
        line = " ".join(line.split())
        if line:
            parts.extend(piece.strip() for piece in split_sentences(line)) if len(line) > 320 else parts.append(line)
    scored: list[tuple[float, int, bool]] = []
    for place, line in enumerate(parts):
        words = _stems(line)
        near = _stems(" ".join(parts[max(0, place - 2):place]))                  # the heading or the row's name above a figure
        shared = len(wanted & words) + .5 * len((wanted & near) - words)
        fits = bool(shape.search(line)) if shape is not None else False
        if not shared and not (fits and about_title >= .5):
            continue
        score = (shared + (1.3 if fits else 0) + (.5 if str(today.year) in line else 0) + (.3 if place < len(parts) * .15 else 0)
                 + about_title * .5 - max(0, len(line) - 400) / 400 + (2.6 if any(year in line for year in years) else 0)
                 + (1.5 if won and _FIRST_PLACE.match(line) else 0))
        scored.append((score, place, fits))
    taken: set[int] = set()
    length, holds = 0, False
    for score, place, fits in sorted(scored, key=lambda item: (-item[0], item[1])):
        if length >= most or (taken and score < 1.0):
            break
        short = len(parts[place]) < 90                       # a heading or a table's row: what stands next to it belongs to it
        for near in range(place - (1 if short else 0), place + (3 if short else 1)):
            if 0 <= near < len(parts) and near not in taken and (near == place or len(parts[near]) < 160):
                taken.add(near)
                length += len(parts[near])
        holds = holds or fits
    lines: list[str] = []
    last = None
    for place in sorted(taken):
        if last is not None and place > last + 1:
            lines.append("…")
        lines.append(parts[place][:600])
        last = place
    return lines, holds or (shape is None and bool(lines)), max((score for score, _, _ in scored), default=0.0)


_BIRTH = re.compile(r"(?i)\b(?:born|birth(?:day|date)?)\b")


def ages(lines: Sequence[str], today: date) -> list[str]:
    """How old someone born on a day a page gives is today: of a birthday in 1936 the brain made 86, then 90."""
    from app.research.freshness import mentioned_dates

    said = []
    for line in lines:
        for found in _BIRTH.finditer(line):
            for day in mentioned_dates(line[found.start():found.start() + 120])[:1]:
                years = today.year - day.year - ((today.month, today.day) < (day.month, day.day))
                if 0 <= years <= 120:
                    said.append(f"Someone born on {day.day} {day:%B %Y} who is alive is {years} years old today.")
    return list(dict.fromkeys(said))[:6]


# ----------------------------------------------------------------------------------------------- the pages
_NO_TEXT = re.compile(r"(?i)(?:^|\.)(?:duckduckgo\.com|tumblr\.com|youtube\.com|youtu\.be|facebook\.com|instagram\.com|tiktok\.com|pinterest\.[a-z.]+|x\.com|"
                      r"twitter\.com|threads\.net|linkedin\.com|reddit\.com|quora\.com|spotify\.com|vimeo\.com)$")


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


_STATE = re.compile(r"(?i)(?:^|\.)(?:gov|mil|(?:gov|gouv|gob|gub|go|govt|gc|admin)\.[a-z]{2}|europa\.eu|bund\.de|who\.int|un\.org|imf\.org|worldbank\.org|oecd\.org)$")


@lru_cache(maxsize=1)
def _town_names() -> frozenset[str]:
    import zoneinfo

    from app.intelligence.gazetteer import CITIES

    names = [*CITIES, *(zone.rsplit("/", 1)[-1] for zone in zoneinfo.available_timezones())]
    return frozenset(re.sub(r"[^a-z]", "", name.lower()) for name in names)


def official(url: str, title: str, question: str) -> bool:
    """Whether a page is by a state, or by the one the question is about: python.org for Python, bankofengland.co.uk for its base rate."""
    from app.research.ranking import classify_source

    host = _host(url)
    if _STATE.search(host) or classify_source(url, title, question)[1]:
        return True
    plain = "".join(char for char in unicodedata.normalize("NFKD", question.lower()) if not unicodedata.combining(char))
    words = [re.sub(r"[^a-z0-9]", "", word) for word in plain.split()]
    names = {"".join(words[start:end]) for start in range(len(words)) for end in range(start + 1, min(len(words), start + 5) + 1)}
    labels = host.split(".")[:-1]
    if len(labels) > 1 and len(labels[-1]) <= 3:                          # "co" of "bankofengland.co.uk"
        labels = labels[:-1]
    label = labels[-1].replace("-", "") if labels else ""
    if len(label) < 4 or label not in names or label in _FILLER or re.fullmatch(rf"(?i){_ATTRIBUTE}s?", label):
        return False
    from app.country_figures import place_named

    return label not in _town_names() and not place_named(label)                           # lisbon.com is nobody's office


def _promise(result: SearchResult, question: str, today: date, place: int, failures: int) -> float:
    wanted, shape = _stems(with_the_date(plainly(question), today)), _SHAPES.get(kind_of(question))
    said = f"{result.title} {result.snippet}"
    words = _stems(said)
    # "The day Andy Murray won Wimbledon" and "/2021/06/29/who-won-wimbledon-in-2019" were read for this year's winner.
    year, named = asked_year(question, today)
    years = {int(found) for found in re.findall(r"(?<!\d)(20[0-3]\d)(?!\d)", f"{said} {urlsplit(result.url).path}")}
    old = .7 if year and (max(years) < year if years else named) else 0
    return (2 * min(1.0, (len(wanted & words) + .5 * bool((_also(question) - wanted) & words)) / max(1, len(wanted))) + (.5 if shape is not None and shape.search(result.snippet or "") else 0)
            + (.4 if str(today.year) in said else 0) + (.4 if official(result.url, result.title, question) else 0) - .12 * place - .3 * min(3, failures) - old)


def pages_to_read(lists: Sequence[Sequence[SearchResult]], question: str, today: date, *, refused: Callable[[str], bool] = lambda url: False,
                  failures: Callable[[str], int] = lambda url: 0) -> list[SearchResult]:
    """The pages that promise most, best first, one of a site (two when nothing else is left), without sites that hold no text."""
    best: dict[str, tuple[float, SearchResult]] = {}
    for hits in lists:
        for place, hit in enumerate(hits):
            host = _host(hit.url)
            if not host or _NO_TEXT.search(host) or urlsplit(hit.url).scheme not in {"http", "https"} or refused(hit.url):
                continue
            score = _promise(hit, question, today, place, failures(hit.url)) + (.4 if hit.url in best else 0)       # both searches bring it
            if hit.url not in best or score > best[hit.url][0]:
                best[hit.url] = (score, hit)
    ranked = [hit for _, hit in sorted(best.values(), key=lambda item: -item[0])]
    chosen: list[SearchResult] = []
    for most in (1, 2):
        for hit in ranked:
            if len(chosen) < PAGES + SPARE and hit not in chosen and sum(_host(other.url) == _host(hit.url) for other in chosen) < most:
                chosen.append(hit)
    return chosen


# ----------------------------------------------------------------------------------------------- the answer
@lru_cache(maxsize=1)
def computer_country() -> str:
    """The country this computer is set to, for questions such as "how much is a stamp?". It stays on this computer."""
    try:
        code = ctypes.create_unicode_buffer(16)
        if not ctypes.windll.kernel32.GetUserDefaultGeoName(code, 16):
            return ""
        import importlib.resources

        table = importlib.resources.files("tzdata").joinpath("zoneinfo", "iso3166.tab").read_text(encoding="utf-8")
        name = next((line.split("\t")[1] for line in table.splitlines() if line.startswith(code.value + "\t")), "").strip()
        return {"Britain (UK)": "the United Kingdom", "United States": "the United States"}.get(name, name)
    except (OSError, AttributeError, ImportError, IndexError):
        log_swallowed(_log, "reading the computer's country")
        return ""


NOT_THERE = "NOT THERE"
_CITE = re.compile(r"\[(\d{1,3})\]")


def prompt(question: str, pages: Sequence[Page], today: date, country: str, *, known: str = "", rule: str = "", brief: bool = False) -> list[Message]:
    from app.research.explain import spoken_date

    # A page that calls a phone of December 2025 "the newest" stood beside one about July 2026, and its word was taken for it.
    newest = (" Compare the dates in the pages: the latest is the one that came out last before today, whatever a page calls it."
              if _LATEST.search(question) else "")
    # A governor elected in November was told to be the governor in December; the oath was in January.
    coming = (" “Next” means the first one that comes after today. One whose dates are over is not it, even where a page still calls it the next. "
              "Say when it is; where a smaller or special one of its kind comes before the main one, name both with their dates."
              if comes_next(question) else "")
    holder = (" Someone who has only been elected or named for an office does not hold it yet: name who holds it today, then who follows and when."
              if _HOLDER.search(plainly(question)) else "")
    where = f" When the answer depends on the country and the question names none, give it for {country} and say so." if country else ""
    system = (
        f"{rule} You are HAYAT, answering one question from pages that were read a moment ago. Today is {spoken_date(today)}. "
        + ("Answer in one short sentence with the name. " if brief else
           "Begin with the answer itself, in one sentence. Add one more sentence only for what is needed to use it: since when it is so, or what "
           "it is for (the plan, the size, the country). When the answer is a few values that belong together, such as the prices of the plans, "
           "give them all in the first sentence. ") +
        "“Now”, “latest” and “this year” are meant from today: of an older and a newer state give the "
        "newer one, and never tell a plan or a forecast as if it had happened. When the pages differ, give the newest and most official one's "
        "value first and name the other in the second sentence. When the question fits two things of one name (two sports, two towns), say which one the "
        f"answer is about and give the other's in the second sentence.{newest}{coming}{holder}{where} Copy names and figures as the pages write them and use nothing else; "
        "say only the outcome, never how you worked it out. Put the numbers of the pages a sentence stands on at its end, like [2] or [1][3]. "
        f"If the pages don't say it, write only {NOT_THERE}. {'One sentence' if brief else 'Two sentences at most'}: no list, no heading, no link. "
        "Answer in English.").strip()
    shown = []
    for number, page in enumerate(pages, 1):
        dated = str(page.source.updated_at or page.source.published_at or "")[:10]
        dated = f", {dated}" if re.match(r"20\d\d-", dated) else ""
        whose = ", official" if official(page.source.final_url, page.source.title, question) else ""
        shown.append(f"[{number}] {page.source.title[:120]} ({page.site}{whose}{dated})\n" + "\n".join(page.lines))
    if kind_of(question) == "age" and (worked := ages([line for page in pages for line in page.lines], today)):
        shown.append("Worked out: " + " ".join(worked))
    known = f"Known from a search a moment ago: {known}\n" if known else ""
    return [Message("system", system), Message("user", f"Question: {question}\n{known}\n" + "\n\n".join(shown))]


_CLAUSE = re.compile(r"(?i),\s(?!\d{4}\b)|\s\(|\s+[–—-]\s+|:\s|\b(?:since|after|who|which|where|having|as\s+of|following|defeating|beating|"
                     r"although|while|but)\b")


def values_in(text: str, question: str) -> tuple[set[str], set[str]]:
    """The figures and the names an answer gives that the question didn't have."""
    from app.research.explain import _CAPITALIZED, _COMMON, _STOP, _bare, _numbers

    plain, known = _CITE.sub(" ", text), folded(question)
    first = re.search(r"[^\W\d_][\w'’-]*", plain)
    a_name = kind_of(question) == "name"
    names = set()
    for found in _CAPITALIZED.finditer(plain):
        name = _bare(found.group())
        # A sentence's first word is capital anyway; in the answer to "who won?" it is the name ("Spain won the last …").
        opening = first is not None and found.start() == first.start() and not re.match(r"\s+[A-Z]", plain[found.end():])
        if name in _COMMON or folded(name) in known or (opening and (not a_name or name.lower() in _STOP)):
            continue
        names.add(name)
    return _numbers(plain) - _numbers(question), names


def core_values(sentence: str, question: str) -> tuple[set[str], set[str]]:
    """The figures and names that are the answer itself: "13.90" of "The minimum wage is €13.90 an hour since 1 January 2026"."""
    kind, plain = kind_of(question), _CITE.sub(" ", sentence)
    figures, names = values_in(_CLAUSE.split(plain, maxsplit=1)[0], question)
    # "In the United States, Spotify Premium costs $12.99": the answer comes after the first comma.
    if not (names if kind == "name" else figures if kind else figures or names):
        figures, names = values_in(plain, question)
    if kind != "date":
        figures = {figure for figure in figures if not re.fullmatch(r"(?:19|20)\d\d", figure)} or figures
    if kind == "name" and names:
        return set(), names
    if kind and kind != "name" and figures:
        return figures, set()
    return figures, names


def says(page: Page, core: tuple[set[str], set[str]], every: tuple[set[str], set[str]], dated: bool = False) -> str:
    """The page's own line that holds the answer, the fullest one; "" when none does."""
    from app.research.explain import _numbers

    def held(line: str, values: tuple[set[str], set[str]]) -> int:
        low = folded(line)
        return len(values[0] & _numbers(line)) + sum(folded(name) in low for name in values[1])

    needed = max(1, round((len(core[0]) + len(core[1])) * (.6 if dated else .34)))
    lines = [line for line in page.lines if line != "…" and held(line, core) >= needed]
    return max(lines, key=lambda line: (held(line, core), held(line, every), -len(line)), default="")


_WHEN = rf"(?:(?:{_MONTHS})\s+(?:\d{{1,2}},?\s+)?20\d\d|\d{{1,2}}\s+(?:{_MONTHS})\s+20\d\d)"
_OUT_ON = re.compile(rf"(?i)\b(?:launch|releas|unveil|announc|introduc|debut|reveal|arriv|came\s+out|w[eo]nt\s+on\s+sale|won|took\s+place|held)\w*\b"
                     rf"[^.;]{{0,60}}?\b({_WHEN})")


def _months(text: str) -> list[int]:
    """The months of the dates in a text, counted from the year 0: "July 2026" and "12 December 2025"."""
    names = _MONTHS.split("|")
    found = re.finditer(rf"(?i)\b(?:(?P<month>{_MONTHS})\s+(?:\d{{1,2}},?\s+)?(?P<year>20\d\d))\b", text)
    return [int(match["year"]) * 12 + names.index(match["month"].lower()) for match in found]


def later_ones(sentence: str, lines: Sequence[str], today: date) -> list[str]:
    """The lines in which something came out after what an answer calls the latest, and not after today.

    A page of December 2026 calls a phone of December 2025 "Samsung's newest", and says further down what was unveiled in July 2026."""
    said = _months(sentence)
    if not said:
        return []
    now = today.year * 12 + today.month - 1
    later = []
    for line in lines:
        if any(max(said) < month <= now for found in _OUT_ON.finditer(line) for month in _months(found[1])) and line not in later:
            later.append(line)
    return later[:3]


_ADDED = re.compile(r"^name (?P<name>.+) is not in the evidence$")


def without_added_places(text: str, problems: Sequence[tuple[str, str]]) -> str:
    """The text without what the brain set behind a name on its own: ", Oregon" and "(Italy)" stood in no page, and the whole answer fell."""
    added = {found["name"] for _, problem in problems if (found := _ADDED.match(problem))}
    if not added:
        return text
    one = rf"(?:{'|'.join(re.escape(name) for name in sorted(added, key=len, reverse=True))})"
    place = rf"{one}(?:\s+{one})*"                                                    # "Riyadh, Saudi Arabia" became "Riyadh Arabia" word by word
    text = re.sub(rf"\s*\({place}\)", "", text)
    text = re.sub(rf",\s*{place},(?=\s+[A-Z])", ",", text)                             # "In Portland, Oregon, Keith Wilson is ..."
    text = re.sub(rf",\s*{place}\b,?(?=[\s.;:)\[]|$)", "", text)
    return re.sub(rf"\s*\([^()]*(?<!\w){one}(?!\w)[^()]*\)", "", text)                  # "(a Universal-type exposition)" explains, and stands in no page


def with_its_pages(text: str, question: str, pages: Sequence[Page]) -> str:
    """The answer with the numbers of the pages that hold what a sentence says, where the brain wrote none."""
    said = []
    for sentence in split_sentences(text):
        if not _CITE.search(sentence):
            core, every = core_values(sentence, question), values_in(sentence, question)
            numbers = [number for number, page in enumerate(pages, 1) if (core[0] or core[1]) and says(page, core, every)]
            if numbers:
                sentence = sentence.rstrip(" .") + " " + "".join(f"[{number}]" for number in numbers) + "."
        said.append(sentence)
    return " ".join(said)


@dataclass
class Fact:
    answer: str
    pages: list[Page]
    claims: list[Claim]
    #: How many publishers' pages hold the answer.
    publishers: int
    searches: list[dict[str, Any]]
    considered: list[SearchResult]
    holding: list[Page]


class NoFact(Exception):
    """The quick look brought no answer that stands; the message says why, for the record."""


def _search(manager: Any, asked: Sequence[str], budget: Any, metrics: Any, errors: list[str]) -> tuple[list[list[SearchResult]], list[dict[str, Any]]]:
    began = time.perf_counter()
    lists, rounds = [], []
    with concurrency.Pool(max(1, len(asked)), context=concurrency.CALLER, thread_name_prefix="fact-search") as pool:
        for text, future in [(text, pool.submit(manager._search_cached, text, budget, "primary")) for text in asked]:
            try:
                hits, cached = future.result()
            except Exception as exc:                                    # no connection, a bot check, a refusal: the other search may answer
                log_swallowed(_log, "searching for one fact")
                errors.append(f"Search: {type(exc).__name__}: {exc}")
                metrics.failures += 1
                continue
            lists.append(hits)
            metrics.searches += 0 if cached else 1
            metrics.cache_hits += int(cached)
            metrics.queries_reused += int(cached)
            rounds.append({"query": text, "cache_hit": cached, "usable_results": len(hits),
                           "indexes": [] if cached else list(getattr(manager.search, "last_coverage", []) or [])})
    metrics.queries_generated += len(asked)
    metrics.search_ms += int((time.perf_counter() - began) * 1000)
    return lists, rounds


def _of_its_time(source: SourceDocument, lines: Sequence[str], question: str, today: date) -> bool:
    """Whether a page can know it: one from 2013 cannot say who won this year or who is in office now."""
    from app.research.freshness import source_date

    if comes_next(question):                                                # a page on the expo of 2025 that names no later year knows no next one
        years = [int(found) for line in [source.title, *lines] for found in re.findall(r"\b(20\d\d)\b", line)]
        if years and max(years) < today.year:
            return False
    year, _named = asked_year(question, today)
    written = source_date(str(source.updated_at or source.published_at or ""))
    since = written.year if written else next(iter(int(found) for found in re.findall(r"/(20[0-3]\d)/", urlsplit(source.final_url).path)), 0)
    if not year or not since or since >= year:
        return True
    return any(int(found) >= year for line in [source.title, *lines] for found in re.findall(r"\b(20\d\d)\b", line))


def _read(manager: Any, chosen: Sequence[SearchResult], question: str, today: date, metrics: Any, errors: list[str], notes: list[Any]) -> list[Page]:
    """The pages side by side, until enough of them hold the kind of thing asked for."""
    from app.models.streaming import check_cancelled
    from app.privacy_masks import ROUTE
    from app.research.injection import assess_prompt_injection

    slower = 2.5 if ROUTE.proxy is not None else 1.0                    # through Tor every page takes longer
    began, tried = time.perf_counter(), 0
    left, pages = list(chosen), []
    waiting: dict[Any, SearchResult] = {}
    pool = concurrency.Pool(PAGES, context=concurrency.CALLER, thread_name_prefix="fact-page")
    try:
        while True:
            held = sum(page.holds for page in pages)
            while left and len(waiting) + held < PAGES and time.perf_counter() - began < PATIENCE * slower / 2:
                item = left.pop(0)
                waiting[pool.submit(manager._read_or_recover, manager._fetch_extract_cached, item, question, PAGE_BYTES, notes, PATIENCE * slower)] = item
                tried += 1
            if not waiting:
                break
            check_cancelled()
            spent = (time.perf_counter() - began) / slower
            done, _ = concurrent.futures.wait(waiting, timeout=max(.02, min(.25, PATIENCE - spent)), return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                item = waiting.pop(future)
                try:
                    source, extraction_ms, cached = future.result()
                except Exception as exc:                                                   # a refusal or a dead page: the others answer
                    metrics.failures += 1
                    errors.append(f"{item.url}: {type(exc).__name__}: {exc}")
                    manager.knowledge.record_failure(item.url, type(exc).__name__, str(exc))
                    continue
                metrics.pages_retrieved += 1
                metrics.extraction_ms += extraction_ms
                metrics.cache_hits += int(cached)
                metrics.bytes_downloaded += 0 if cached else source.bytes_downloaded
                assessment = assess_prompt_injection(source.text)
                source.metadata["knowledge_poisoning_defense"] = assessment
                if assessment["quarantine"]:
                    errors.append(f"Quarantined manipulative source: {source.final_url}")
                    continue
                source.quality = round(source.quality * float(assessment["trust_multiplier"]), 4)
                lines, holds, fits = lines_about(source.text, source.title, question, today)
                if not _of_its_time(source, lines, question, today):
                    continue
                if lines and not any(page.source.content_hash == source.content_hash for page in pages):
                    pages.append(Page(source, lines, holds, fits))
            spent = (time.perf_counter() - began) / slower
            held = sum(page.holds for page in pages)
            if spent >= PATIENCE or any(spent >= seconds and held >= enough for seconds, enough in ENOUGH):
                break
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        metrics.pages_attempted += tried
        metrics.fetch_ms += int((time.perf_counter() - began) * 1000)
    order = {item.url: place for place, item in enumerate(chosen)}
    return sorted(pages, key=lambda page: (not page.holds, order.get(page.source.url, 99) * .15 - page.fits))


def look_up(manager: Any, question: str, budget: Any, metrics: Any, errors: list[str], notes: list[Any], *, meant: str = "",
            today: date | None = None, country: str | None = None) -> Fact:
    """The fact with the pages it stands on; raises NoFact when a quick look doesn't settle it."""
    today, question = today or date.today(), plainly(question)
    country = computer_country() if country is None else country
    who = person_meant(question)
    if not who:
        return _look(manager, question, budget, metrics, errors, notes, today, country, meant=meant)
    first = _look(manager, f"who is {who}", budget, metrics, errors, notes, today, country, brief=True)
    name = name_said(next(iter(split_sentences(first.answer)), ""), who)
    if not name:
        raise NoFact(f"no name was found for {who}")
    second = _look(manager, question, budget, metrics, errors, notes, today, country, about=question.replace(who, name, 1),
                   beside=first.holding[:1], known=f"{who} is {name}.")
    second.searches, second.considered = [*first.searches, *second.searches], [*first.considered, *second.considered]
    return second


def _look(manager: Any, question: str, budget: Any, metrics: Any, errors: list[str], notes: list[Any], today: date, country: str, *,
          meant: str = "", about: str = "", beside: Sequence[Page] = (), known: str = "", brief: bool = False) -> Fact:
    """One search and its answer. ``about``: the question with a person's name for what they are; ``beside``: pages read before."""
    from app.models.streaming import check_cancelled
    from app.research.explain import Statement, _faults, _tidied, says_nothing, spoken_date, without_failed_sentences
    from app.research.manager import EXTERNAL_DATA_RULE

    about = about or question
    lists, rounds = _search(manager, searches(about, today, meant), replace(budget, pages=max(5, budget.pages)), metrics, errors)
    check_cancelled()
    chosen = pages_to_read(lists, about, today, refused=lambda url: manager.access.remembered(url) is not None,
                           failures=manager.knowledge.route_failure_count)
    if not chosen:
        raise NoFact("the searches brought no page")
    pages = _read(manager, chosen, about, today, metrics, errors, notes)
    if not any(page.holds for page in pages):
        raise NoFact("no page holds the kind of thing asked for" if pages else "no page could be read")
    pages = pages[:SHOWN - 1 if brief else SHOWN]
    pages += [page for page in beside if all(page.source.final_url != other.source.final_url for other in pages)]
    for page, document in zip(pages, manager.independence.annotate([page.source for page in pages]), strict=True):
        page.source = document
    check_cancelled()

    writing, kind = time.perf_counter(), kind_of(question)
    asked = question[:1].upper() + question[1:] + ("?" if _ASKS.match(question) else "")
    messages = prompt(asked, pages, today, country, known=known, rule=EXTERNAL_DATA_RULE, brief=brief)
    statements = [Statement(" ".join([page.source.title, *page.lines]), [number]) for number, page in enumerate(pages, 1)]
    allowed = f"{spoken_date(today)} {country} {known} {messages[-1].content.partition('Worked out: ')[2]}"

    def faults(text: str) -> list[tuple[str, str]]:
        return _faults(text, asked, statements, len(pages), titles=[page.source.title for page in pages], known=allowed)

    def written(asked_with: list[Message]) -> str:
        """The answer as far as it stands: "" when the pages don't say it, NoFact when what is said isn't in them."""
        response = manager.model.generate(asked_with, temperature=0.0, max_tokens=60 if brief else 220)
        metrics.model_calls += 1
        whole = _tidied(response).replace("**", "")
        # Pages that differ tempted it into a list of every page's figure, cut off in the middle: its first paragraph is the answer.
        text = re.split(r"\n\s*\n|\n\s*(?:[*•#-]|\d+[.)])\s", whole)[0].strip()
        if not text or (getattr(response, "truncated", False) and text == whole) or NOT_THERE in text.upper()[:40] or says_nothing(text):
            _log.debug("quick look without an answer: %s", text)
            return ""
        text = re.sub(r"\s*([.!?])\s*((?:\[\d+\])+)(?=\s|$)", r" \2\1", text)                    # "... in 1980. [1][2]"
        text = with_its_pages(text, asked, pages)
        wrong = faults(text)
        if wrong and (barer := without_added_places(text, wrong)) != text:
            text, wrong = barer, faults(barer)
        if not wrong:
            return text
        shorter, _left_out = without_failed_sentences(text, wrong)
        if shorter and shorter.startswith(text[:12]) and not faults(shorter):            # the answer itself stands, not only what follows it
            return shorter
        # "The mayor is Sadiq Khan, who has held the post since 2016": the year is in no page, the name is in three.
        sentence = next(iter(split_sentences(text)), text)
        core = _CLAUSE.split(_CITE.sub("", sentence), maxsplit=1)[0].strip(" ,.")
        cited = "".join(dict.fromkeys(f"[{number}]" for number in _CITE.findall(sentence)))
        bare = f"{core} {cited}".strip() + "."
        if len(core.split()) >= 4 and any(values_in(core, asked)) and not faults(bare):
            return bare
        _log.debug("quick look refused: %s", text)
        raise NoFact("the answer failed its check: " + "; ".join(dict.fromkeys(problem for _, problem in wrong))[:300])

    answer = written(messages)
    if answer and _LATEST.search(question) and (later := later_ones(next(iter(split_sentences(answer)), ""), [line for page in pages for line in page.lines], today)):
        again = ("These lines of the pages name something that came out later than that:\n" + "\n".join(later) +
                 f"\nWhat is the latest one that had come out by {spoken_date(today)}? Answer again in the same way, with the numbers of the pages.")
        try:
            answer = written([*messages, Message("assistant", answer), Message("user", again)]) or answer
        except NoFact:
            _log.debug("the second reading of the dates brought nothing that stands")
    if answer and comes_next(question) and is_over(next(iter(split_sentences(answer)), ""), today):
        again = (f"Every date in that is before today, {spoken_date(today)}: it is over and is not the next one, even if a page still calls it so. Which one do the "
                 f"pages give that begins after today? Answer again in the same way, with the numbers of the pages, or write {NOT_THERE}.")
        answer = written([*messages, Message("assistant", answer), Message("user", again)])
        if not answer or is_over(next(iter(split_sentences(answer)), ""), today):
            raise NoFact("what the pages call the next one is over")
    metrics.synthesis_ms += int((time.perf_counter() - writing) * 1000)
    if not answer:
        raise NoFact("the pages read don't say it")
    answer = " ".join(answer.split())
    first = next(iter(split_sentences(answer)), answer)
    core, every = core_values(first, asked), values_in(first, asked)
    claims, holding = [], []
    for page in pages:
        line = says(page, core, every, kind == "date") if core[0] or core[1] else ""
        if not line and kind == "age":                                  # the age was worked out here, from a birthday that the page gives
            line = next((line for line in page.lines if any(f" {figure} years old" in said for said in ages([line], today) for figure in core[0])), "")
        if line:
            holding.append(page)
            claims.append(manager.claim_extractor.claim_from(asked, page.source, line, "\n".join(page.lines)))
    if not claims:
        _log.debug("quick look without a line of its own: %s", answer)
        raise NoFact("no page's own line holds the answer")
    publishers = len({page.source.independence_group or page.site for page in holding})
    if len(holding) == 1 and len(pages) > 1 and not official(holding[0].source.final_url, holding[0].source.title, about):
        answer = f"{answer} Only one of the {len(pages)} pages I read says this."
    return Fact(answer, pages, claims, publishers, rounds, chosen, holding)


def written_here(manager: Any) -> bool:
    """Whether a brain on this computer can put into words what pages say, and may."""
    from app.policy.cost import is_local_endpoint

    endpoint = getattr(manager.model, "base_url", None)
    return (manager.model is not None and (endpoint is None or is_local_endpoint(endpoint)) and bool(manager.settings.get("explain_answers", True))
            and bool(manager.settings.get("quick_facts", True)))


def quick_result(manager: Any, query: str, question: str, budget: Any, metrics: Any, errors: list[str], trace: dict[str, Any], *, run_id: str,
                 started: float, mode: str, meant: str = "", remember: bool = True) -> ResearchResult | None:
    """The fact as a finished research run, or None (with the reason in the trace) when the full research has to do it."""
    from app.research.citations import citation_list, markdown_sources

    if not written_here(manager):
        return None
    notes: list[Any] = []

    def unsettled(why: str) -> None:
        trace["quick_look"] = {"question": question, "settled": False, "why": why, "milliseconds": int((time.perf_counter() - started) * 1000)}
        _log.info("quick look not enough: %s", why)

    try:
        fact = look_up(manager, question, budget, metrics, errors, notes, meant=meant)
    except NoFact as why:
        unsettled(str(why))
        return None
    documents = [page.source for page in fact.pages]
    claims, confidence, validation = manager.verifier.verify_claims(fact.claims, documents)
    metrics.validation_ms = int(validation["validation_ms"])
    supported = [claim for claim in claims if claim.status == ClaimStatus.SUPPORTED and manager.citations.citations_for_claim(claim, documents)]
    if not supported:
        unsettled("no line of a page passed the check")
        return None
    metrics.independent_sources, metrics.claims_supported = fact.publishers, len(supported)
    metrics.claims_disputed = sum(claim.status == ClaimStatus.DISPUTED for claim in claims)
    metrics.claims_unsupported = sum(claim.status == ClaimStatus.UNVERIFIED for claim in claims)
    cited = {int(number) for number in _CITE.findall(fact.answer) if 0 < int(number) <= len(documents)}
    trace.update({
        "queries": [{"text": item["query"], "intent": "primary", "priority": 1.0, "rationale": "One fact, looked up quickly"} for item in fact.searches],
        "search_rounds": fact.searches,
        "sources_considered": [{"url": item.url, "title": item.title, "quality": item.quality, "query_intent": item.query_intent} for item in fact.considered],
        "access": [note.to_dict() for note in notes],
        "quick_look": {"question": question, "settled": True, "publishers": fact.publishers, "pages": len(documents)},
        "explanation": {"used": True, "problems": [], "corrected": [], "left_out": []},
        "sources_used": [{"url": source.final_url, "hash": source.content_hash, "type": source.source_type, "primary": source.primary,
                          "independence_group": source.independence_group} for source in documents],
        "claims": [{"id": claim.claim_id, "text": claim.text, "status": claim.status.value,
                    "citations": manager.citations.citations_for_claim(claim, documents),
                    "supporting_evidence": [item.evidence_id for item in claim.evidence if item.support_type == SupportType.DIRECT],
                    "contradicting_evidence": [item.evidence_id for item in claim.contradictions]} for claim in claims],
        "claim_support": {kind.value: sum(item.support_type == kind for claim in claims for item in claim.evidence) for kind in SupportType},
        "score_kind": "uncalibrated evidence ranking", "stop_reason": "single_fact",
    })
    metrics.total_ms = int((time.perf_counter() - started) * 1000)
    # "France is predicted to win the 2034 World Cup ... according to an AI's forecast" was the answer to who will win it (held-out run, 24 December 2026).
    not_yet = manager._future_value_note(question)
    result = ResearchResult(run_id, query, f"{f'{not_yet}{chr(10) * 2}' if not_yet else ''}{fact.answer}\n\nSources\n{markdown_sources(documents, cited)}", documents, claims,
                            citation_list(documents, cited), confidence, True, "single_fact", metrics, [], errors[-20:], mode, trace)
    if remember:
        from app.research.request_budget import active

        requests = active.get()
        if requests is not None:
            manager._record_request_counts(result, requests.counts)
        began = time.perf_counter()
        manager.knowledge.store_result(result, mode)
        metrics.knowledge_ms = int((time.perf_counter() - began) * 1000)
        metrics.total_ms = int((time.perf_counter() - started) * 1000)
    return result
