"""Which conversation and which topic a message belongs to, and what it means in that topic.

Every reply used to be written from the last N messages of the session, whatever they were about. Three real
failures came out of that:

* "Look at the latest and predict for nxt year", sent right after a question about India's GDP forecast, was read
  on its own: it routed to a generic action and its words were searched as typed (the spec's example: "NXT" is a
  wrestling brand, not "next year").
* "back to the gpu question from earlier" restored nothing: the earlier exchange had scrolled out of the window,
  and the router had no idea a topic existed to go back to.
* Unrelated threads in one chat were all handed to the model together, so an answer about pasta could be written
  next to an exchange about a tax return.

This module keeps a persistent record (``topics.db`` beside the memory database) of conversations, topics and
messages, each with its own id and time, and decides for each new message how it relates to what came before:

``continue``          the same topic
``new_topic``         an unrelated subject in the same chat (the earlier topic is kept separately)
``new_conversation``  first message, or the first after a long gap
``return``            back to an earlier topic; only that topic's history is restored
``reference``         points at an earlier question or answer of the current topic
``correction``        "no, I meant ..." -- the current topic, misunderstood
``task_status``       "is it done?" -- the topic whose work is still running
``other_person``      information about someone else (kept apart from facts about the owner)
``connect``           "how does this relate to the GPU question" -- two topics on purpose
``small_talk``        "thanks", "ok" -- stays in the current topic and changes nothing

A message that leans on its topic ("what about china", "and for 2028?", "predict for nxt year") is *anchored*: it
gets a standalone reading built from the topic's own subject ("latest GDP growth forecast for India in 2027"),
which is what gets routed and searched. Only the owner's words are ever recorded as what he said.

Decisions are lexical and deterministic (word stems plus a small concept thesaurus), so they cost about a
millisecond. They are also checkable: the owner can say a message was a separate topic, or the same one, and each
such override is kept as a measured routing error (``stats()``), not hidden. Going back to an earlier topic also
takes the meaning, when the local embedding model is there (``app/topic_meaning.py``): words that only say what kind
of request it is ("write a Python function ... tests") no longer send a new request back to an older one, and "back
to the bread thing" finds the sourdough starter its words do not name. Only those decisions ask the model.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from app.intent.normalize import ungreeted
from app.logging import log_swallowed
from app.localtime import minute as local_minute
from app.pointing_words import without_false_pointers

_log = logging.getLogger(__name__)

RELATIONS = ("continue", "new_topic", "new_conversation", "return", "reference", "correction", "task_status",
             "other_person", "connect", "small_talk")
#: A message after this long a silence starts a new conversation (unless it explicitly goes back to something).
NEW_CONVERSATION_GAP = timedelta(hours=6)
#: A message that leans on its topic is only anchored to one that was active this recently.
ANCHOR_WINDOW = timedelta(hours=3)
#: How far back "back to the ... question" may reach.
RETURN_HORIZON = timedelta(days=45)
CONTINUE_THRESHOLD = 0.25
RETURN_THRESHOLD = 0.5
MAX_TERMS = 48
#: The exchanges just before a message always stay in its history, whatever topic the record filed them under
#: (2026-12-08). Filed by word overlap alone, "i know linux python and ubuntu even" (the answer to "do you already use
#: Linux, write Python?") and "yes and i want to crack the job" each became a new topic; their history lost the SRE
#: plan they answered, and the brain asked again what he was aiming for and whether he knew Linux. A person reads a
#: conversation in order and so does the brain: it decides what in the recent exchanges bears on the message. Older
#: exchanges of other topics are still set aside, and all of them when the owner says the subject has changed.
RECENT_EXCHANGES = 4

# --------------------------------------------------------------------------------------------- words


#: Chat shorthand that changes meaning when read literally ("nxt" is not a name).
SHORTHAND = {
    "nxt": "next", "nex": "next", "yr": "year", "yrs": "years", "yeat": "year", "mnth": "month", "mnths": "months",
    "wk": "week", "wks": "weeks", "prev": "previous", "abt": "about", "bcz": "because", "bc": "because",
    "coz": "because", "cuz": "because", "pls": "please", "plz": "please", "thx": "thanks", "u": "you", "ur": "your",
    "r": "are", "wat": "what", "wats": "what's", "whats": "what's", "hw": "how", "hows": "how's", "tmrw": "tomorrow",
    "tmr": "tomorrow", "2day": "today", "2morrow": "tomorrow", "b4": "before", "w/": "with", "info": "information",
    "econ": "economy", "govt": "government", "gov": "government", "approx": "approximately", "diff": "difference",
    "vs": "versus", "v": "versus", "pred": "prediction", "preds": "predictions",
}

_STOP = frozenset("""
around almost nearly roughly approximately
a an the and or but if so of to in on at by for from with about into onto over under than then there here this that
these those it its it's is are was were be been being am do does did doing done have has had having will would shall
should can could may might must i me my mine we us our you your yours he him his she her they them their what which
who whom whose when where why how whats what's hows how's please pls thanks thank ok okay yes no yeah yep nope just
also too very really quite more most less least much many some any all each every other another such only own same
again still even ever never now then today tomorrow yesterday tell give show let lets let's know think want need
like get got make made go going look looking see seen find found say said ask asked one ones thing things something
anything everything stuff way ways lot lots bit kind sort enough fine possible hayat hey hi hello dear sir well right sure maybe perhaps
please whether while because though although since until up down out off back new old good bad best better big small
time times year years month months week weeks day days next last previous current latest recent recently earlier
before after soon later question questions answer answers topic topics talk talked talking discuss discussed said
predict prediction predictions forecast forecasts forecasting estimate projection projections outlook trend trends
compare comparison versus update updates information info detail details explain explanation tell about regarding
search searching searched research researching references reference internet web online whole complete entire full
sources source google browse lookup properly thoroughly deeper deep
idk dunno honestly tbh nah lol lmao ugh actually i'm im that's not isn't wasn't aren't weren't don't doesn't didn't
can't won't kinda gonna wanna gotta literally basically bro man dude yaar guess
aur mein main ka ki ke hai hain kya kar karo karna bhi toh ko se ye yeh wo woh nahi nahin haan bhai acha accha
theek thik phir abhi bas kuch koi
""".split())
#: Chat filler above (live, 2026-11-12): "idk maybe I should just quit", after two messages about a manager, counted
#: "idk" and "quit" as two subject words of its own, became a new topic, and was answered "Quit what?".

#: Words that make a message about a *time slice* or *view* of its subject, not a subject of its own.
_SLICE_WORDS = frozenset("""
latest recent newest current now today update updates updated predict prediction predictions forecast forecasts
projection projections outlook trend trends estimate estimates next last previous this coming following year years
month months quarter week compare comparison versus vs change changes rise fall growth expected expect expectation
future
""".split())

#: A small thesaurus: words that name the same field, so "inflation" continues a talk about "GDP".
CONCEPTS: dict[str, frozenset[str]] = {
    "economy": frozenset("economy economic economics economies gdp inflation recession unemployment imf cpi monetary "
                         "fiscal deflation stagflation macroeconomic central bank interest rates repo".split()),
    "markets": frozenset("stock stocks shares nasdaq dow s&p index etf etfs portfolio trading invest investing "
                         "investment dividend equities bonds".split()),
    "crypto": frozenset("bitcoin btc ethereum eth crypto cryptocurrency token tokens solana blockchain defi wallet "
                        "altcoin altcoins".split()),
    "hardware": frozenset("gpu gpus vram cpu ram nvidia rtx graphics laptop processor amd intel ssd motherboard "
                          "cuda chip chips".split()),
    "ai": frozenset("llm llms ai model models neural training finetune fine-tune inference ollama gpt qwen "
                    "transformer embedding embeddings quantized quantization".split()),
    "code": frozenset("python code coding bug bugs function script javascript compile programming api debug "
                      "exception traceback library".split()),
    "weather": frozenset("weather rain raining temperature storm snow sunny humidity wind cloudy umbrella".split()),
    "health": frozenset("health doctor symptom symptoms pain medicine fever disease diet sleep exercise injury "
                        "headache blood vaccine vaccines vaccination booster boosters immune immunity virus viruses "
                        "infection antibodies".split()),
    "travel": frozenset("flight flights hotel hotels trip travel visa airport booking itinerary airline".split()),
    "language": frozenset("arabic language lesson lessons grammar vocabulary translate translation pronounce "
                          "pronunciation fluent".split()),
    "jobs": frozenset("job jobs cv resume interview hiring salary career recruiter vacancy".split()),
    "sports": frozenset("match football cricket soccer wwe wrestling nba score league tournament fixture".split()),
    "food": frozenset("recipe recipes cook cooking pasta food dinner lunch meal bake baking ingredients".split()),
    "faith": frozenset("quran surah prayer salah islam ayah hadith".split()),
    "business": frozenset("business customers customer sales revenue invoice leads marketing startup clients "
                          "pricing profit".split()),
}
_CONCEPT_OF = {word: name for name, words in CONCEPTS.items() for word in words}
CONCEPT_WEIGHT = 0.7

_WORD = re.compile(r"[^\W_][\w'&-]*", re.UNICODE)
_YEAR = re.compile(r"\b(19[5-9]\d|20\d\d|21\d\d)\b")


def expand(text: str) -> str:
    """The message with chat shorthand spelled out ("predict for nxt yr" -> "predict for next year").

    A piece of an address, a file's name or a code is no shorthand: a follow-up about https://www.gov.uk/... was sent to
    www.government.uk, a parked domain (live, 2026-12-22), and "yr.csv" became "year.csv". Neither is the "v." of a case.
    """
    def fix(match: re.Match[str]) -> str:
        word = match.group(0)
        replacement = SHORTHAND.get(word.lower())
        if replacement is None or (word.lower() in ("v", "vs") and match.string[match.end():match.end() + 1] == "."):
            return word
        return replacement
    return re.sub(r"(?<![\w/\\@])(?<!\w[.:_-])[A-Za-z0-9/]+(?![\w/\\@])(?![.:_-]\w)", fix, " ".join(str(text or "").split()))


def resolve_relative_years(text: str, today: date | None = None) -> str:
    """'next year' -> '2027' on this computer's calendar; the year is arithmetic, never a guess."""
    year = (today or date.today()).year
    value = re.sub(r"(?i)\b(?:the\s+)?(?:next|coming|following)\s+year\b", str(year + 1), text)
    value = re.sub(r"(?i)\b(?:the\s+)?(?:last|previous|past)\s+year\b", str(year - 1), value)
    return re.sub(r"(?i)\bthis\s+year\b", str(year), value)


def _stem(word: str) -> str:
    word = word.lower().strip("'-&")
    for suffix in ("ations", "ation", "ings", "ing", "ies", "es", "ed", "ly", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            word = word[: -len(suffix)] + ("y" if suffix == "ies" else "")
            break
    return word[:7]


def _as_said(stems: list[str], said: str) -> list[str]:
    """The words as they were said, where the engine compares stems: "prices", not "pric" (the Mind window, 2026-12-24)."""
    spoken: dict[str, str] = {}
    for word in content_words(said):
        spoken.setdefault(_stem(word), word)
    return [spoken.get(stem, stem) for stem in stems]


def content_words(text: str) -> list[str]:
    """The words of a message that say what it is about (shorthand expanded, filler dropped)."""
    words = [word.lower().strip("'-") for word in _WORD.findall(expand(text))]
    return [word for word in words if len(word) >= 2 and word not in _STOP and not word.isdigit()
            and (len(word) >= 3 or word in _CONCEPT_OF)]


def terms(text: str) -> dict[str, float]:
    """Stems and concept tokens of a message, each with its weight."""
    found: dict[str, float] = {}
    for word in content_words(text):
        found[_stem(word)] = 1.0
        concept = _CONCEPT_OF.get(word)
        if concept:
            found["#" + concept] = CONCEPT_WEIGHT
    return found


def similarity(message: dict[str, float], topic: dict[str, float]) -> float:
    """How much of the message is about the topic: matched weight over the message's own weight."""
    if not message or not topic:
        return 0.0
    total = sum(message.values())
    # Presence, not accumulated weight: a concept the topic has met counts in full for the message.
    matched = sum(weight for key, weight in message.items() if topic.get(key, 0.0) >= 0.3)
    return round(matched / total, 3) if total else 0.0


#: What only means something with what it belongs to: "the current price", "the next match", "who won last year?". A
#: question about one of these leans on its topic; one about any other single thing ("what is the latest iPhone?", "how
#: old is the current Pope?", "when is Easter 2027?") names its subject, however few words it has. Asked after the
#: president of Mexico, all of those were answered with the president of Mexico (24 everyday questions, 2026-12-22).
_BELONGS_TO_SOMETHING = frozenset("""
price prices cost costs costing fee fees fare fares rate rates value values worth charge charges salary salaries pay pays paid wage wages
income revenue revenues sales profit profits earnings turnover budget debt deficit share shares stock dividend dividends tax taxes
score scores result results winner winners loser champion champions title titles holder record records rank ranking rankings
standings position place version versions release releases released edition editions model models generation build patch
season seasons match matches game games fixture fixtures round rounds race races leg final finals episode episodes chapter chapters
issue issues volume part parts step steps stage stages phase phases level levels level round session sessions lesson lessons
news headline headlines status situation state condition progress development developments plan plans deadline deadlines date dates
schedule timetable time times timing opening closing election elections vote votes poll polls president presidents ceo cfo cto boss
leader leaders manager managers coach captain chairman chair chairwoman minister ministers owner owners founder head director
king queen prince princess emperor mayor governor chancellor senator secretary ambassador bishop chief champion speaker
member members team squad lineup player players opponent opponents host venue sponsor successor predecessor name names
population size height length width weight age speed distance area number numbers figure figures amount amounts total totals count
percentage average rating ratings review reviews statistics stats data report reports statement statements announcement
law laws rule rules policy policies guideline guidelines guidance advice recommendation recommendations requirement requirements
treatment treatments therapy therapies cure cures vaccine drug drugs medication symptoms symptom outbreak cases deaths
study studies research evidence findings theory technology technologies feature features product products phone phones laptop laptops
tablet watch car cars console app apps movie movies film films show shows series album albums song songs book books novel concert tour
tours exhibition event events meeting meetings appointment call payment payments bill bills invoice delivery shipment order
offer offers discount deal deals contract contracts agreement term terms capital currency language flag address location
option options choice choices reason reasons cause causes effect effects impact risk risks problem problems solution solutions
won win wins winning lost lose loses scored score happen happens happened happening change changed made make makes sold sell sells played
play plays started start starts began begin begins ended end ends finished finish finishes launched launch launches published
opened open opens closed close closes said say says done go goes went gone come comes came arrived arrive arrives leave leaves left due
better best worse worst high higher highest low lower lowest big bigger biggest cheap cheaper cheapest expensive popular
question questions answer answers topic subject thing things person people man woman guy company companies country countries city cities
""".split())


_HOW_IT_IS = frozenset("wrong right correct true false new good bad ok okay fine safe real normal left behind inside open closed free full empty broken stuck slow fast".split())


def names_one_thing(text: str) -> str:
    """The one word a question is about, when that word is a whole subject: "iphone" of "what is the latest iPhone?".

    "" for a question about something that belongs to its topic ("what's the current price?") and for any other message.
    """
    value = " ".join(str(text or "").split())
    own = own_subject_words(value)
    if (len(own) != 1 or own[0] in _BELONGS_TO_SOMETHING or not _QUESTION.search(value) or _PERSONAL_SUBJECT.search(value)
            or _POINTER.search(value)):
        return ""
    # "whats wrong?", "who is responsible?", "what's missing?" ask about what was just said, not about a thing by that name.
    of_this = re.search(r"(?:ing|ed|ible|able|ary|ent|ful)$", own[0]) or own[0] in _HOW_IT_IS
    return own[0] if _SLICE.search(value) or _WHO_OR_WHAT.match(value) and not of_this else ""


def own_subject_words(text: str) -> list[str]:
    """Content words that are neither filler nor a time slice/view: what the message names by itself."""
    return [word for word in content_words(text) if word not in _SLICE_WORDS and not _YEAR.fullmatch(word)]


#: Words about an answer's size, shape or part rather than a subject. "too long, give me just the first week as 3
#: bullet points" names nothing new: it asks for the last answer again, in another form. Filed as a new topic by its
#: own words (live, 2026-12-15), it set the subject aside, and "and for python?" after it was read against that
#: "topic" and answered with a Python program instead of a week of learning Python.
_FORM_WORDS = frozenset(
    "long longer short shorter shortest brief briefer briefly concise concisely detail details detailed simple "
    "simpler simply easy easier plain bullet bullets point points list lists table tables step steps line lines "
    "sentence sentences word words paragraph paragraphs summary summaries summarise summarize summarised summarized "
    "outline version versions example examples first second third fourth last top only just more less fewer part "
    "parts section sections half rest again instead format formatted numbered explain rewrite redo".split())


def reshapes_answer(text: str) -> bool:
    """A message that asks for the last answer in another size, shape or part, and names no subject of its own."""
    words = own_subject_words(text)
    return (bool(words) and len(text.split()) <= 20 and not _NEW_TOPIC.search(text)
            and all(word in _FORM_WORDS for word in words))


# --------------------------------------------------------------------------------------------- cues

_SMALL_TALK = re.compile(
    r"(?i)^\s*(?:hi|hello|hey|salam|salaam|assalamu\s*alaikum|good\s+(?:morning|afternoon|evening|night)|thanks?(?:\s+you)?"
    r"|thank\s+you(?:\s+so\s+much)?|thx|ty|ok(?:ay)?|k|cool|nice|great|awesome|perfect|got\s+it|i\s+see|alright|sure"
    r"|yes|yeah|yep|yup|no|nope|nah|hmm+|lol|haha+|wow|bye|see\s+you|good\s+job|well\s+done|exactly|right)"
    r"(?:[\s,.!]+(?:hayat|thanks?|thank\s+you|man|bro|dude|mate|so\s+much|a\s+lot|very\s+much|that\s+(?:really\s+)?help(?:s|ed)(?:\s+a\s+lot)?|"
    r"that(?:'|’)?s\s+(?:great|perfect|helpful|good|fine|nice|all|it|what\s+i\s+needed)|good\s+to\s+know))*[\s.!?]*$")
_NEW_TOPIC = re.compile(
    r"(?i)\b(?:new\s+(?:topic|question|subject)|different\s+(?:topic|question|subject|thing)|(?:something|anything)\s+else"
    r"|unrelated(?:\s+question)?|change\s+(?:of\s+)?(?:the\s+)?subject|switch(?:ing)?\s+(?:gears|topics?)|on\s+another\s+note"
    r"|by\s+the\s+way|\bbtw\b|another\s+question|separate\s+(?:question|topic)|moving\s+on|forget\s+(?:that|about\s+that)"
    r"|let'?s\s+talk\s+about)\b")
_RETURN = re.compile(
    r"(?i)\b(?:(?:let'?s\s+)?(?:go(?:ing)?|get(?:ting)?|come|coming)\s+back\s+to|back\s+to|return(?:ing)?\s+to|revisit(?:ing)?"
    r"|(?:as|like)\s+(?:i|we|you)\s+(?:said|asked|discussed|mentioned)\s+(?:earlier|before|yesterday|last\s+time)"
    r"|(?:remember|recall)\s+(?:when|what|the|that|our|my)\b"
    r"|remind\s+me\s+(?:again\s+)?(?:of\s+)?what\s+(?:i|we|you)\s+(?:said|asked|told|decided|agreed|discussed|talked|wanted)\b"
    r"|what\s+did\s+(?:i|we|you)\s+(?:say|decide|agree|discuss|talk|tell\s+(?:me|you))\s+(?:about|on)\b"
    r"|(?:earlier|before|yesterday|last\s+time)\s+(?:you|we|i)\s+(?:said|asked|discussed|talked|mentioned|were)"
    r"|(?:we|i|you)\s+(?:discussed|talked\s+about|were\s+discussing|were\s+talking\s+about|mentioned|asked\s+about)"
    r"\s+(?:earlier|before|yesterday|last\s+time|this\s+morning)"
    r"|(?:from|about)\s+(?:the|that|our|my)\s+[\w\s'-]{1,40}?\s+(?:earlier|before|yesterday|last\s+time)"
    r"|the\s+[\w\s'-]{1,40}?\s+(?:question|topic|thing|discussion|conversation|chat)\s+(?:from\s+)?(?:earlier|before|yesterday))\b")
_RETURN_FILLER = frozenset("""
go going get getting come coming back return returning revisit revisiting remember recall earlier before yesterday
last time morning question topic thing discussion conversation chat discussed talked talking mentioned asked
""".split())
#: What a message says about its own subject being another one, no word of that subject: "unrelated, but quick: what's 61 times 33?".
_NEW_TOPIC_FILLER = _RETURN_FILLER | frozenset("unrelated quick quickly different subject something anything else way btw another separate thing switch switching gears topics note forget moving let's talk".split())
#: A message that opens by putting something right or by going on with a list: "oh wait, I misread the ticket, it's 20:45, not 19:35", "and 4.90 for olives", "Et si j'en donne 22 ?".
_GOES_ON_HERE = re.compile(
    r"(?i)^\W*(?:(?:oh|ah|ok(?:ay)?|sorry|no|hmm+|oops|ugh|wait|hang\s+on|hold\s+on)[,.!\s]+)*(?:"
    r"scratch\s+that\b|(?:my\s+)?(?:mistake|bad)\b|correction\b|i\s+(?:misread|misspoke|mistyped|mixed\s+up|got\s+(?:it|that)\s+wrong|was\s+(?:looking\s+at|reading)\s+the\s+wrong)\b"
    r"|(?:it|that)(?:['’]?s|\s+is|\s+was)\s+[^.?!]{1,40}?,?\s+not\s+\S|(?:and|plus|et|und|y|e)\s+(?!(?:you|yours?)\b))")
#: Somebody or something that the message itself does not name: "a short text to her", "two hours before it leaves".
_SOMEONE_HERE = re.compile(r"(?i)\b(?:him|her|hers|his|he|she)\b")
_SOMETHING_HERE = re.compile(r"(?i)\b(?:before|after|until|till|when|once|while|unless|with|without|for|about|from|on)\s+it\b(?!\s+(?:rains?|snows?|is|was|gets?|starts?\s+(?:to\s+)?(?:rain|snow)))")
_NAMES_SOMEBODY = re.compile(r"\b(?:my|our|your|the|a|an|this|that)\s+\w+|(?<![.!?]\s)(?<!^)\b(?!(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|January|February|March|April|May|June|July|August|"
                             r"September|October|November|December|I\b)[A-ZÀ-Þ]\w{2,}")


def goes_on_here(text: str) -> bool:
    """Whether a message puts something right or goes on with what was just said: it says nothing outside its own conversation."""
    return _GOES_ON_HERE.search(str(text or "").strip()) is not None


def rests_on_this_talk(text: str, before: str = "") -> bool:
    """Whether only the conversation going on can say what a message means.

    It puts something right, goes on with "and ...", ends the sentence that the message ``before`` had left open, or says "her" or "before it leaves" without naming anybody or
    anything that could be. Such messages were filed under a new subject, and in the next conversation a message with the same words went back there: "Can you write a short text to
    her confirming Friday?" got the exchange about another person, "it's 20:45, not 19:35" another flight (28 December 2026: 41 of 159 messages of the exam's conversations)."""
    from app.unfinished import breaks_off, unfinished

    value = " ".join(str(text or "").split())
    if before and (unfinished(before) or breaks_off(before)) or goes_on_here(value):
        return True
    named = _NAMES_SOMEBODY.search(value)
    someone, something = _SOMEONE_HERE.search(value), _SOMETHING_HERE.search(value)
    return bool(someone and not _NAMES_SOMEBODY.search(value[:someone.start()].replace("a short", "").replace("a message", ""))
                or something and not (named and named.start() < something.start() and re.match(r"[A-ZÀ-Þ]", named.group())))


_CORRECTION = re.compile(
    r"(?i)^(?:(?:no|nope|nah|sorry|actually|wait|hey|hayat)[,.!\s]+)*(?:i\s+(?:mean|meant|was\s+asking|was\s+talking)"
    r"|i\s+(?:didn['’]?t|dint|did\s+not)\s+(?:ask|mean|say|want)|that(?:'s|’s|\s+is|\s+was)\s+not\s+what\s+i"
    r"|not\s+(?:that|this|what\s+i)|(?:you|u)\s+(?:misunderstood|got\s+(?:me|it|that)\s+wrong|(?:didn['’]?t|did\s+not)\s+understand)"
    r"|wrong\s+(?:topic|thing|one|answer|results?)|(?:that|this|these|those)\s+(?:results?\s+)?(?:is|are|was|were)\s+"
    r"(?:not\s+(?:relevant|related|it)|irrelevant|unrelated|wrong))")
_TASK_STATUS = re.compile(
    r"(?i)^(?:(?:so|and|hey|ok(?:ay)?|hayat)[,\s]+)*(?:is\s+it\s+(?:done|ready|finished|complete)|are\s+(?:you|u)\s+(?:done|finished)"
    r"|did\s+(?:you|u)\s+(?:finish|find|get)\s+(?:it|anything|that)|any\s+(?:update|news|progress|luck)"
    r"|(?:what(?:'s|\s+is)\s+the\s+)?status(?:\s+of)?|how(?:'s|\s+is)\s+(?:it|that|the\s+\w+)\s+going"
    r"|still\s+(?:working|searching|looking)|where\s+are\s+(?:you|we)\s+(?:on|with)\s+(?:it|that|the))\b")
_CONNECT = re.compile(
    r"(?i)\b(?:connect|relate|link|tie|combine|bring\s+together|compare)\b.{0,60}\b(?:with|to|and)\b"
    r"|\bhow\s+(?:does|do|is|are|would|could)\b.{0,60}\b(?:relate|connect|link|tie\s+in|fit)\b"
    r"|\b(?:relationship|connection|link)\s+between\b")
_PERSON = re.compile(
    r"(?i)\b(?:my|our)\s+(?P<who>(?:little\s+|big\s+|older\s+|younger\s+)?(?:brother|sister|mother|father|mom|mum|mam|dad|"
    r"wife|husband|son|daughter|friend|cousin|uncle|aunt|boss|colleague|coworker|co-worker|neighbou?r|grandmother|"
    r"grandfather|grandma|grandpa|nephew|niece|fiance|fiancée|partner|teacher|student|client|manager|roommate))\b"
    r"(?:\s+(?P<name>(?-i:[A-Z][a-z]{2,})))?")
#: Someone or something joining the plan under discussion ("my wife is coming too. How many of us now?"). Live chat,
#: 2026-11-11: that message shared no word with "a trip to Lisbon with my two kids", so it became a new topic about
#: the wife, the trip's history was set aside, and "how many of us" was answered as two instead of four.
_JOINING = re.compile(
    r"(?i)\b(?:is|are|'s|'re|will\s+be|was|were)\s+(?:also\s+)?(?:coming|joining|going|travel(?:l)?ing|tagging\s+along|"
    r"in)\s+(?:too|as\s+well|also|with\s+(?:us|me|them))\b"
    r"|\b(?:coming|joining|going)\s+(?:too|as\s+well)\b|\bjoin(?:s|ing)?\s+us\b|\bhow\s+many\s+of\s+us\b"
    r"|\b(?:add|include|bring(?:ing)?)\s+(?:my|our)\s+\w+\s+(?:too|as\s+well|also)\b")
#: A first-person update to what was just said: "Actually I moved to Austin", "Correction: we have $800".
_UPDATE = re.compile(
    r"(?i)^\s*(?:actually|correction|update|no\s+wait|wait|oh\s+and|scratch\s+that|change\s+of\s+plans?)[,:\s-]+"
    r"(?:now\s+|i\s+mean\s+)?(?:i|i['’]m|i['’]ve|we|we['’]re|we['’]ve|my|our)\b")
#: An update that says what it changes, in any words: "Change of plan: the flight is now on June 14th, not the 12th".
#: It belongs with the topic that said it first, even when other subjects came in between: filed as a new topic (live
#: stress test, 2026-11-15), it was set aside when "summarise my trip plan" went back to the trip, and the summary
#: gave the old date.
_CHANGES_FACT = re.compile(r"(?i)^\s*(?:actually|correction|update|change\s+of\s+plans?|scratch\s+that|small\s+change|"
                           r"one\s+change|quick\s+update)\b[,:\s-]")
#: A refinement of the last answer: "keep it under 50 dollars", "make it shorter", "something cheaper", "under $50".
#: Live, 2026-11-12: after gift ideas for a sister who paints, "keep it under 50 dollars" became a new topic, the
#: gift talk was set aside, and the reply asked "What are we buying?".
_REFINES = re.compile(
    r"(?i)^\s*(?:(?:ok(?:ay)?|and|but|also|hmm+|actually|now|then|great|nice)[,\s]+)*(?:(?:keep|make|change|"
    r"convert|rewrite|modify|update|extend|adjust)\s+(?:it|them|that|this)\b|turn\s+(?:it|that|this)\s+into\b|"
    r"(?:under|below|less\s+than|no\s+more\s+than|max(?:imum)?|within)\s+[$€£₹]?\s?\d|"
    r"(?:something|anything|one|ones)\s+(?:cheaper|smaller|bigger|shorter|longer|simpler|faster|better|else|different)|"
    r"(?:cheaper|smaller|bigger|shorter|longer|simpler)\s+(?:one|ones|please|options?)|"
    r"(?:only|just)\s+(?:the\s+)?(?:top|first|best|cheapest)\b|in\s+(?:a\s+)?(?:list|table|bullets?)\b)")
#: A short statement that carries on what he is telling ("and the worst part is it wasn't even my fault", "idk maybe I
#: should just quit", "nah I'm not actually quitting"). It stays in the topic but is never re-read through it: a
#: statement re-read as "..., about <the topic>" was answered three times (live, 2026-11-12).
_CARRIES_ON = re.compile(
    r"(?i)^\s*(?:and|but|so|also|plus|anyway|idk|i\s+dunno|nah|yeah|ya|honestly|tbh|ugh+|lol|man|bro|well|"
    r"i\s+mean|maybe\s+i|i'?m\s+(?:so|just|kinda|really|not)|that'?s\s+(?:so|just|really|kinda|not)|"
    r"it'?s\s+(?:so|just|really|kinda|not))\b")
#: How an answer to a question opens: "yes and i want to crack the job", "no, not yet", "not really".
_ANSWER_OPENING = re.compile(r"(?i)^\s*(?:yes|yeah|yep|yup|no|nope|nah|not\s+really|kind\s+of|sort\s+of)\b")
#: A statement about himself: "am in sample city, i have a car", "but i dont have that much time", "my budget is 500".
_ABOUT_HIMSELF = re.compile(r"(?i)^\s*(?:(?:and|but|so|well|ok(?:ay)?|yes|yeah|no|nah)[,\s]+)*"
                            r"(?:i|i'?m|im|i'?ve|ive|i'?d|am|my|me|we|we'?re|our)\b")
#: A sentence of a reply that asks the owner something: it ends in a question mark and says "you".
_TO_THE_OWNER = re.compile(r"(?i)\b(?:you|your|you'?re|you'?ve|u)\b")
#: A message that carries its own calendar or arithmetic subject never leans on a topic: "What date will it be 45
#: days from today?" was read as pointing at "it", and "What day of the week was 1 January 2000?" as asking about a
#: year of the subject; both were re-read as "…, about the exactly five words describing the ocean" and searched.
_SELF_CONTAINED = re.compile(
    r"(?i)\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+\d{4}\b"
    r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b"
    r"|\b\d{4}-\d{2}-\d{2}\b"
    r"|\b\d+\s+(?:days?|weeks?|months?|years?|hours?|minutes?)\s+(?:from|after|before|since|ago|until|till)\b"
    r"|\b(?:from|since|until|till)\s+(?:today|now|tomorrow|yesterday)\b|\bday\s+of\s+the\s+week\b"
    r"|\d\s*[-+*/x×÷^]\s*\d|\b\d+(?:\.\d+)?\s*%\s+of\s+\d"
    r"|\bwhat\s+(?:time|day|date|year)\s+(?:is\s+it|it\s+is)(?:\s+(?:now|right\s+now|today|here))?\s*[?.!]*\s*$")
#: Messages that start by pointing at the topic instead of naming a subject.
_LEANING_START = re.compile(
    r"(?i)^\s*(?:(?:and|but|also|so|or|plus|ok(?:ay)?|then|hmm+|aur|phir|toh)[,\s]+)*(?:"
    r"(?:what|how)\s+about|and\s+(?:for|in|with|on)|same\s+(?:for|with|thing\s+for)|what\s+if|compared?\s+(?:to|with)|"
    r"versus|vs\.?|(?:and|but|also|so|plus|aur|phir)\b|(?:for|in)\s+(?:19|20)\d\d\b)")
#: Only a preposition and what it belongs to, asked: "in Germany?", "for two people?", "without the oven?".
_BARE_PART = re.compile(r"(?i)^\s*(?:in|at|for|with|without|on|from|near|during|by|under|over)\s+"
                        r"(?!(?:that|this|it|what|which|who|whom|how|short|general|detail|total|fact|case|example|real|"
                        r"sure|god)\b)[^?.!]{2,40}\?+\s*$")
_POINTER = re.compile(
    r"(?i)\b(?:it|its|it's|that|this|they|them|their|those|these|there|same|such|one|he|she|him|her|his|hers)\b")
_PERSONAL_SUBJECT = re.compile(r"(?i)\b(?:you|u|ya|i|i'?m|im|we|we'?re|you'?re|yourself|myself)\b")
#: Events that belong to a country, a sport or a company: "who won the election this year?" is about the one that was spoken of.
_ITS_EVENT = frozenset("election elections vote cup final league race match game season title award prize derby tournament playoffs won win wins lost happened "
                       "changed".split())
_SLICE = re.compile(
    r"(?i)\b(?:latest|newest|recent(?:ly)?|current(?:ly)?|now|update[sd]?|predict(?:ion|ions|ed)?|forecast(?:s|ing)?|"
    r"projection|outlook|trend|estimate|next|last|previous|coming|(?:19|20)\d\d|compare|versus|vs)\b")
#: "who is Beyoncé?", "what is photosynthesis?": the form says that what follows is the subject.
_WHO_OR_WHAT = re.compile(r"(?i)^\s*(?:(?:hey|hi|ok(?:ay)?|so|and|but|please|hayat|also|oh|well)[,\s]+)*(?:who|what)(?:['’]?s|\s+(?:is|are|was|were))\s+(?!(?:the|my|your|our|his|her|their|its)\b)[^?]{2,60}\??\s*$")
#: Messages that ask the computer to do something are never re-read through a topic ("open it" stays "open it").
_DEVICE_COMMAND = re.compile(
    r"(?i)^\s*(?:please\s+)?(?:open|close|click|type|press|save|delete|remove|send|email|mail|post|play|pause|stop|run|"
    r"install|uninstall|start|launch|kill|restart|shut\s*down|turn\s+(?:on|off)|switch|move|copy|rename|print|download|"
    r"upload|record|call|text|message|share|zoom|scroll|mute|unmute|volume|lock|book|buy|pay|order|cancel|undo|redo|"
    r"remember|forget|note|remind|schedule|set)\b")
_QUESTION = re.compile(r"(?i)^\s*(?:what|which|who|whom|whose|when|where|why|how|is|are|was|were|do|does|did|will|"
                       r"would|can|could|should|has|have)\b|\?\s*$")
#: "Can you tell me about X", "could you explain X": a request whose opening the pattern below takes off whole.
_LEADING_QUESTION_ASKS = re.compile(r"(?i)^(?:can|could|would)\s+(?:you|u)\s+(?:please\s+)?(?:tell\s+me|find|look\s+up|search|"
                                    r"check|give\s+me|show\s+me|explain|describe)\b")
_LEADING_QUESTION = re.compile(
    r"(?i)^\s*(?:(?:hey|hi|ok(?:ay)?|so|and|please|hayat|btw|by\s+the\s+way|anyway|also|oh)[,\s]+)*"
    r"(?:(?:(?:can|could|would)\s+(?:you|u)\s+(?:please\s+)?)?(?:tell\s+me(?:\s+about)?|find(?:\s+(?:out|me))?|"
    r"look\s+up|search(?:\s+for)?|check|give\s+me|show\s+me|explain(?:\s+to\s+me)?|describe|"
    r"i\s+(?:want|need)(?:\s+to\s+know)?)\s+)?"
    r"(?:(?:what|who|how|why|when|where|which)(?:['’]s)?\s+)?"
    r"(?:(?:is|are|was|were|does|do|did|will|would|can|could|should|has|have)\s+)?"
    r"(?:(?:the|a|an|some)\s+)?(?:(?:good|best|great|nice|decent)\s+)?")


#: A message that opens with a pronoun for someone or something already named: "she doesn't eat fish. where should we eat
#: then?" after a weekend in Porto with a sister, "is it still worth it when it is minus 10 outside?" after a heat
#: pump. Nobody opens a new subject with "she": filed by their own words, both became new topics (2026-12-21).
_OPENS_WITH_KNOWN = re.compile(
    r"(?i)^\s*(?:(?:and|but|so|also|ok(?:ay)?|well|hmm+|oh|yes|yeah|no|nah|then)[,\s]+)*"
    r"(?:(?:(?:when|where|why|how|what|which\s+\w+)\s+)?(?:is|are|was|were|does|do|did|has|have|had|can|could|will|would|should|"
    r"isn['’]?t|doesn['’]?t|didn['’]?t|won['’]?t|can['’]?t)\s+)?(?:(?P<person>he|she|they|him|her|his|their)|(?P<thing>it))(?:['’](?:s|re|ll|d|ve))?\b")
#: "it" that stands for nothing: "it's raining", "is it safe to ...", "it takes an hour", "is it true that ...".
_EMPTY_IT = re.compile(
    r"(?i)\bit(?:['’]s|['’]ll|\s+(?:is|was|will|would|has|gets?|got|takes?|took|seems?|looks?|feels?|turns?|happens?))?\b"
    r"(?:\s+(?:be|been|not|so|very|really|too|still|just|always|going\s+to|gonna|like|a|an|the|bit|quite|about|almost|nearly))*\s*"
    r"(?:rain\w*|snow\w*|cold|colder|hot|hotter|warm|warmer|dark|late|early|windy|sunny|cloudy|foggy|humid|freez\w*|storm\w*|"
    r"\d|(?:mon|tues|wednes|thurs|fri|satur|sun)day|noon|midnight|weekend|summer|winter|spring|autumn|christmas|time\b|day\b|night\b|"
    r"easter|ramadan|eid|diwali|halloween|that\b|worth\s+\w+ing\b|(?:[\w'’]+\s+){0,3}(?:birthday|anniversary|wedding|first\s+(?:day|time))\b|"
    r"(?:\w+\s+){1,3}(?:to|that|if|when|for\s+(?:me|you|us|him|her|them|someone|a|an|the)\b)|out\s+that|just\s+me)")
_PEOPLE_IN_GENERAL = re.compile(r"(?i)^\s*(?:and\s+|but\s+|so\s+)?(?:do\s+)?they(?:\s+(?:say|said|call|claim|always\s+say)|(?:['’]re|\s+are)\s+\w+ing)\b")


def opens_with_someone_known(text: str) -> str:
    """Why a message belongs to what was just said though it shares no word with it ('' when it does not)."""
    value = " ".join(expand(text).split())
    found = _OPENS_WITH_KNOWN.match(value)
    if found is None or _PEOPLE_IN_GENERAL.match(value) or _NEW_TOPIC.search(value):
        return ""
    if found["person"]:
        return "starts with a pronoun for someone already named"
    # "is it still worth it ...": where the first "it" could stand for nothing, a later "it" still has to stand for something.
    first = re.search(r"(?i)\bit\b", value)
    if first and _EMPTY_IT.match(value, first.start()):
        return ("" if not re.search(r"(?i)\b(?:worth|about|with|for|of|on|do|use|fix|try|get|keep|buy|make|eat|wear|need|want)\s+it\b", value)
                else "speaks of something already named")
    return "starts with a pronoun for something already named"


def is_small_talk(text: str) -> bool:
    return bool(_SMALL_TALK.match(" ".join(str(text or "").split())))


#: "Client Fenwick Bakery paid me 250 pounds", "Ana told me she is leaving": what others did to or for the owner is theirs too.
_DONE_TO_ME = re.compile(r"(?i)\b(?:paid|pays|gave|gives|sent|told|tells|owes?|owed|asked|called|e?mailed|texted|messaged|wrote|invited|hired|fired|offered|charged|billed|lent|promised|visited|left|helped|met)\s+(?:me|us)\b")


def about_the_owner(subject: str) -> bool:
    """A topic whose subject is the owner telling about himself: his day, plans or circumstances ("I have 3 meetings
    today: ...", "I'm planning a trip to Lisbon with my two kids"). No web page knows those."""
    said = " ".join(str(subject or "").split())
    return bool(_ABOUT_HIMSELF.match(said) or _DONE_TO_ME.search(said))


#: A name as it is written: "Fenwick Bakery", "Lisbon", "Bank of England".
_NAMED = re.compile(r"\b[A-Z][\w&'’-]*(?:\s+(?:(?:of|the|and|de|&)\s+)?[A-Z][\w&'’-]*)*")


def search_words(message: str, subject: str) -> str:
    """What may go to a search engine for a follow-up to something the owner told about themselves, or "".

    "What went out this month?" after "I worked 2 hours for Fenwick Bakery" was searched for as "I worked 2 hours for Fenwick Bakery went"
    (2026-12-23). Their day and their money are no search terms: of what they told, only a name that "there", "it" or "their" stands for goes along."""
    asked = " ".join(str(message or "").split()).rstrip(" ?.!")
    told = re.sub(r"(?i)^(?:(?:my|our|the)\s+)?(?:client|customer|friend|boss|colleague)\s+", "", " ".join(str(subject or "").split()))
    names = [name for name in _NAMED.findall(told) if not re.match(r"(?i)(?:i|my|we|our|the|yes|no|so|and|but)\b", name)]
    return f"{asked} {names[-1]}" if names and _POINTER.search(without_false_pointers(asked)) else ""


#: What he says he is doing names the subject inside it: "I'm reading Dune right now" is about Dune. Kept whole, the
#: follow-up "is it worth finishing?" became "..., about the I'm reading Dune right now", and "right now" sent a book
#: question to web research (live curveball run, 2026-11-21).
_DOING = re.compile(
    r"(?i)^(?:(?:so|well|ok(?:ay)?|btw|also|guess\s+what)[,\s]+)*(?:i['’]?m|i\s+am|i['’]ve\s+been|i\s+have\s+been|"
    r"i\s+was|we['’]re|we\s+are)\s+(?:(?:currently|still|now|just|finally|really|slowly)\s+)*"
    r"(?:reading|re-?reading|watching|re-?watching|playing|learning|studying|listening\s+to|trying(?:\s+out)?|"
    r"building|writing|cooking|baking|making|eating|drinking|working\s+on|looking\s+at|thinking\s+about|planning|"
    r"visiting|binging|bingeing|following|taking|using)\s+(?:(?:a|an|the|my|this|that|some)\s+)?")
_DOING_WHEN = re.compile(r"(?i)[\s,]+(?:right\s+now|now|today|tonight|at\s+the\s+moment|currently|these\s+days|lately|"
                         r"this\s+(?:week|month|year|morning|afternoon|evening)|again|for\s+fun)$")


#: "How much free space is left on drive D" is about "free space left on drive D": the amount asked for and its verb
#: go, the thing counted stays. "Did you send that email ...": who is asked goes with the auxiliary.
_HOW_MUCH = re.compile(r"(?i)^how\s+(?:much|many)\s+((?:(?!(?:is|are|was|were|do|does|did|can|could|will|would|should)\b)[\w'’-]+\s+){1,5}?)"
                       r"(?:is|are|was|were)\s+(?:there\s+)?")
_ASKED_OF = re.compile(r"(?i)^(?:does|do|did|will|would|can|could|should|has|have|had|am|are|is|were|was|may|might|shall)\s+"
                       r"(?:you|i|we|he|she|they|it)\s+(?:(?:ever|already|just|really|actually|still|even)\s+)?")
_OPENING_WORDS = re.compile(r"(?i)^(?:(?:hey|hi|hello|ok(?:ay)?|so|and|but|please|hayat|btw|by\s+the\s+way|anyway|also|oh|well|"
                            r"um+|uh+|quick\s+question)\b[,:\s]+)+")
_ASKED_POLITELY = re.compile(r"(?i)^(?:can|could|would|will)\s+you\s+(?:please\s+|kindly\s+)?(?=(?:tell|show|give|find|explain|"
                             r"describe|write|make|create|look|search|check|help|compare|list|summari[sz]e|translate|draw|plan|draft|"
                             r"calculate|work|read|open|teach|suggest|recommend)\b)|^please\s+")
_ASKS_ABOUT = re.compile(r"(?i)^(?:tell\s+me(?:\s+(?:more|a\s+bit|something))?\s+about|explain(?:\s+to\s+me)?|describe|search(?:\s+the\s+web)?"
                         r"\s+for|look\s+up|find(?:\s+me)?|show\s+me|give\s+me|what(?:['’]s|\s+is|\s+are|\s+was|\s+were)|"
                         r"who(?:['’]s|\s+is|\s+are|\s+was|\s+were))\s+")
_ASKS_AGAIN = re.compile(r"(?i)^(?:tell\s+me|explain(?:\s+to\s+me)?|show\s+me|find\s+out|check|i\s+(?:want|need|would\s+like|['’]d\s+like)\s+to\s+know)"
                         r"\s+(?=(?:what|who|how|why|when|where|which|whether|if)\b)")
_HOW_TO = re.compile(r"(?i)^how\s+(?:do|can|could|should|would|might)\s+(?:i|we|you|one|someone)\s+")
#: What "what is ..." can go on with that is no name for a subject: "what is wrong with my build", "what's going on".
_NO_SUBJECT = re.compile(r"(?i)^(?:it|this|that|these|those|there|wrong|going|happening|happened|new|up|next|better|best|worse|left|"
                         r"on|in|at|like|so|not|your|you|i|we|he|she|they)\b")
_IS_ASKED = re.compile(r"(?i)^(?:what|who|whom|whose|how|why|when|where|which|do|does|did|is|are|am|was|were|can|could|will|would|"
                       r"should|has|have|had|may|might|shall)\b(?!\s+to\b)")


def topic_title(text: str) -> str:
    """What a topic is called in the owner's list, from the message that started it: a name that reads on its own.

    Titles were the search subject, the question with its opening words cut off: "Did you send that email to my landlord
    yesterday?" became "You send that email to my landlord yesterday" and "How much free space is left on drive D?"
    became "Much free space is left on drive D" (live audit, 2026-12-20). A question whose opening cannot go stays
    the question."""
    text = ungreeted(text) or text
    value = _OPENING_WORDS.sub("", " ".join(expand(text).split()))
    if not value:
        return _title(text)
    if _DOING.match(value):
        return _title(subject_phrase(text))
    value = _ASKED_POLITELY.sub("", value, count=1)
    value = re.split(r"(?<=[?!])\s+|(?<=[a-z0-9)]\.)\s+(?=[A-Z])", value, maxsplit=1)[0]
    clause = _ASKS_AGAIN.sub("", value, count=1)
    if clause != value:                                 # "tell me what the difference between TCP and UDP is"
        clause = re.sub(r"(?i)^if\b", "whether", clause.strip(" ?!."))
        named = re.match(r"(?i)^what\s+(?:the|a|an)\s+(.+?)\s+(?:is|are|was|were)$", clause)
        return _title(named.group(1) if named else clause)
    if much := _HOW_MUCH.match(value):
        value = much.group(1) + value[much.end():]
    elif to := _HOW_TO.match(value):
        value = "How to " + value[to.end():]
    elif about := _ASKS_ABOUT.match(value):
        rest = re.sub(r"(?i)^(?:the|a|an|some)\s+", "", value[about.end():])
        if rest.strip(" ?!.") and not _NO_SUBJECT.match(value[about.end():]):
            value = rest
    asked = bool(_IS_ASKED.match(value))
    title = _title(value)
    return title + "?" if asked and not title.endswith("…") else title


def subject_phrase(text: str) -> str:
    """The subject of a question with its question words removed: 'What is the GDP forecast ...?' -> 'GDP forecast ...'.

    A statement of what he is doing gives what he is doing it with: "I'm reading Dune right now" -> "Dune".
    """
    from app.research.linked_pages import linked_request

    text = ungreeted(text) or text                       # "hi there, can you show me the euro rate" had "there" as its subject (2026-12-24)
    # A question about a web page has the page as its subject: "what does it say about errors, about the wrote https://...".
    if (page := linked_request(text)) is not None:
        return page.addresses[0][:200]
    value = " ".join(expand(text).split()).strip(" ?!.")
    if _DOING.match(value):
        doing = _DOING.sub("", value, count=1)
        while (shorter := _DOING_WHEN.sub("", doing)) != doing:
            doing = shorter
        doing = doing.strip(" ,;:?!.")
        if len(doing) >= 2 and len(doing.split()) <= 8:
            return doing[:160]
    opened = _OPENING_WORDS.sub("", value)
    if much := _HOW_MUCH.match(opened):
        value = much.group(1) + opened[much.end():]
    elif costs := re.match(r"(?i)^how\s+(?:much|many)\s+(?:(?:is|are|was|were|does|do|did)\s+)?", opened):
        value = opened[costs.end():]                    # "how much is a visa to Japan", "how many people live in India"
    elif (asked := _HOW_TO.match(opened) or (_ASKED_OF.match(opened) if _ASKED_POLITELY.sub("", opened) == opened
                                             or not _LEADING_QUESTION_ASKS.match(opened) else None)):
        if len(rest := opened[asked.end():].strip(" ,;:?!.")) >= 3:
            return rest[:160]
    stripped = _LEADING_QUESTION.sub("", value, count=1).strip(" ,;:?!.")
    if stripped != value:
        # "Check that all your systems work" lost its verb and kept "that": the topic was titled "That all your
        # systems work" (live, 2026-12-15). The clause after the verb is the subject.
        stripped = re.sub(r"(?i)^(?:that|whether)\s+", "", stripped)
    return (stripped if len(stripped) >= 3 else value)[:160]


def _entities(phrase: str) -> list[str]:
    """Names in a subject phrase: capitalised words after the first, but not acronyms ('India', not 'GDP')."""
    words = phrase.split()
    return [word.strip(",.;:") for word in words[1:] if re.fullmatch(r"[A-Z][a-z][\w'-]+[,.;:]?", word)]


#: "Draw that as a bar chart", "translate this into Spanish", "email it to Ana", "chart these figures": an order whose object was only pointed at.
_WORKS_ON_IT = re.compile(
    r"(?i)^(?:(?:ok(?:ay)?|now|and|so|then|please|pls|great|thanks|perfect|good)[,\s]+)*(?:(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+)?)?"
    r"(?!(?:is|was|are|were|does|did|has|had|will|would|can|could|should|isn|wasn|who|what|when|where|why|how|which|like|love|hate|know|think|and|but|that|this)\b)[a-z]{3,12}"
    r"(?:\s+(?:up|out|down|off|over|me|only|just))?\s+(?:all\s+(?:of\s+)?)?(?:(?:that|this|it|them|these|those)"
    r"(?=\s+(?:as|into|in|to|on|off|with|out|aloud|loud|for|from|again|back|down|up|through|over|by|using|like|here|there|now|please|instead|too)\b|\s*[.!]*$)"
    r"|(?:the|these|those)\s+(?:same\s+)?(?:figures|numbers|results|values|data|rows|amounts|points|answers?|list)\b(?=\s+(?:as|into|in|to|on|with|for|by|again|out|from\s+(?:above|before))\b|\s*[.!]*$))"
    r"|^(?:(?:ok(?:ay)?|now|and|so|then|please|pls)[,\s]+)*(?:make|draw|create|give\s+me|show\s+me|write|do|build|plot|chart)\s+(?:me\s+)?(?:an?|the|some)\s+(?:[\w-]+\s+){1,4}?(?:of|from|out\s+of|with|for)\s+(?:it|that|this|them|these|those)\s*[.!]*$")


def works_on_what_was_said(text: str) -> bool:
    """An order about the reply just given that names nothing itself. "Draw that as a bar chart" after a table was filed as a subject of
    its own, away from the figures it meant, and so was "translate that into Spanish" (on screen, 2026-12-24)."""
    value = " ".join(str(text or "").split())
    return bool(_WORKS_ON_IT.match(value)) and not re.search(r"[:\"“]\s*\S", value)          # "translate this: ..." brings its own text


def _about_the_last_answer(text: str) -> bool:
    """'do it', 'go on', 'how did you get that?', 'no I meant ...' are about the last reply, not its topic's subject."""
    try:
        from app.agent.conversation import _CONTINUATION_PHRASES, _CORRECTION_FOLLOWUP, _PROPOSAL_FOLLOWUP
        from app.intent.revisit import parse as revisit

        from app.investigation import follow_up_on_failure

        value = " ".join(str(text or "").split())
        # "ok can u fix it?" acts on what was just said; read as "fix it, about <the topic>" it became a tool demo.
        return bool(_CONTINUATION_PHRASES.match(value) or _PROPOSAL_FOLLOWUP.match(value)
                    or _CORRECTION_FOLLOWUP.match(value) or revisit(value) or follow_up_on_failure(value))
    except Exception:
        log_swallowed(_log, "checking whether a message is about the last answer")
        return False


def asked_of_owner(reply: str) -> str:
    """The questions a reply put to the owner: its last three sentences that end in a question mark and say "you"."""
    sentences = (sentence.strip(" *_`>#-") for sentence in re.split(r"(?<=[.!?])\s+|\n+", str(reply or "")))
    return " ".join([sentence for sentence in sentences if sentence.endswith("?") and _TO_THE_OWNER.search(sentence)][-3:])


def answers(text: str, asked: str) -> bool:
    """Whether the owner's message reads as his answer to `asked`, the questions HAYAT just put to him.

    It names something the questions named ("i know linux python" to "Do you use Linux or Python?"), opens as an
    answer does ("yes and ...", "no, ..."), or tells about himself without asking anything ("am in sample city, i
    have a car" to "Where are you based?"). A message that says it is another subject never gets here.
    """
    value = " ".join(str(text or "").split())
    if not value or not asked:
        return False
    named = {key for key in terms(value) if not key.startswith("#")}
    if named & {key for key in terms(asked) if not key.startswith("#")}:
        return True
    return bool(_ANSWER_OPENING.match(value) or (_ABOUT_HIMSELF.match(value) and not _QUESTION.search(value)))


def leans_on_topic(text: str, known: dict[str, float] | None = None) -> str:
    """Why a message cannot be read on its own ('' when it names its own subject or is a command).

    ``known``: the words of the topic it would lean on. "what's the latest inflation?" is a view of a talk about GDP,
    "what's the latest iPhone?" is not one."""
    value = " ".join(expand(text).split())
    if (not value or _DEVICE_COMMAND.match(value) or is_small_talk(value) or _SELF_CONTAINED.search(value)
            or _about_the_last_answer(text)):
        return ""
    own = own_subject_words(value)
    # Only a question leans this way ("and for 2028?", "what about china"). "but finally weekend hai" is a statement;
    # re-read as "..., about the bro aaj office mein bahut kaam tha" it was answered three times (live, 2026-11-12).
    if _BARE_PART.match(value) and len(own) <= 3:
        return "names one part of the previous question"        # "in Germany?", "with milk?"
    if (_LEANING_START.match(value) and len(own) <= 3
            and (_QUESTION.search(value) or re.match(r"(?i)^\s*(?:(?:and|but|so|ok(?:ay)?)[,\s]+)?(?:(?:what|how)\s+about|"
                                                       r"(?:and|same)\s+(?:for|in|with)|for\s+(?:19|20)\d\d)\b", value))):
        return "starts from the previous subject"
    # "are you sad right now?", "i'm so tired now": a person is the subject and "now" says when, not which view of the
    # topic's subject. Read as "..., about the everything going in the background", the first was searched (2026-12-08).
    alone = names_one_thing(value)
    if (_SLICE.search(value) and len(own) <= 1 and not _PERSONAL_SUBJECT.search(value) and not re.search(r"(?i)\b(?:my|our|mine|ours)\b", value)
            and (not alone or bool(known) and similarity(terms(alone), known) > 0)):
        return "asks for a time or view of the subject without naming it"
    if _QUESTION.search(value) and _POINTER.search(value) and len(own) <= 2:
        named = [word for word in own if word not in _ITS_EVENT and word not in _BELONGS_TO_SOMETHING]
        if _POINTER.search(without_false_pointers(value)) or not named:      # "who won Wimbledon this year?" points at nothing said before
            return "points at the subject with a pronoun"
    return ""


# --------------------------------------------------------------------------------------------- results


@dataclass
class TopicDecision:
    relation: str
    topic_id: str
    title: str
    conversation_id: str
    message_id: int = 0
    previous_topic_id: str = ""
    connected_topic_ids: list[str] = field(default_factory=list)
    confidence: float = 0.5
    reasons: list[str] = field(default_factory=list)
    #: The standalone reading of a message that leaned on its topic ('' when it stands on its own).
    anchored: str = ""
    #: A search query for the anchored reading.
    query: str = ""
    #: The topic's last question that stands on its own: what a follow-up changes one part of.
    question: str = ""
    #: The anchored reading is that question with one part changed ("how much can a translator earn in Germany?").
    swapped: bool = False
    person: str = ""
    original: str = ""
    restored: list[dict[str, Any]] = field(default_factory=list)
    set_aside: list[str] = field(default_factory=list)
    topic_subject: str = ""
    #: What the message says about the last answer (app/answer_feedback.py): kinds, what he denied, what he restated.
    feedback: dict[str, Any] = field(default_factory=dict)
    #: The owner said the subject changed ("by the way", "different question"), not just used new words.
    said_new_subject: bool = False
    #: The set-aside messages are still in the prompt, because the last one showed them and they are few.
    still_shown: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["restored"] = len(self.restored)
        return data

    def note(self) -> str:
        """What the reply writer must know about this message's place in the conversation ('' when nothing)."""
        parts: list[str] = []
        titles = "; ".join(f"“{title}”" for title in self.set_aside[:4])
        if self.relation == "new_topic" and self.set_aside and self.said_new_subject:
            parts.append(f"The owner said this is a new subject. Earlier messages about other topics ({titles}) were "
                         "set aside: do not bring them into this answer unless the owner connects them.")
        elif self.relation == "new_topic" and self.set_aside:
            # Only new words, not the owner's say-so: the recent exchanges are kept and the brain judges them.
            parts.append(f"The conversation above still shows older messages about other subjects ({titles}); this "
                         "message is not about them unless it says so." if self.still_shown else
                         f"Older messages about other subjects ({titles}) are not shown; the recent exchanges are.")
        elif self.relation == "return":
            parts.append(f"The owner went back to an earlier topic, “{self.title}”. "
                         + ("Its earlier exchange is restored below; continue from it, without repeating it."
                            if self.restored else "Continue that topic."))
        elif self.relation == "connect" and self.connected_topic_ids:
            parts.append("The owner is connecting this topic with another one discussed earlier; both are in context. "
                         "Use only relationships the evidence supports and label any speculative link as such.")
        elif self.relation == "correction" and self.feedback.get("kinds"):
            said = str(self.feedback.get("said") or "is not satisfied with the last answer")
            parts.append(f"In the topic “{self.title}”, the owner {said}. The exchange he means is in the "
                         "conversation below. Do not answer about the complaint and do not repeat the refused answer: "
                         "answer the request itself again, and say what is different this time."
                         + (" Its earlier exchange is restored below." if self.restored else ""))
        elif self.relation == "correction":
            parts.append(f"This message corrects how you understood the topic “{self.title}”. Answer the corrected "
                         "request itself; do not search for or discuss the complaint.")
        if self.anchored:
            parts.append(f"The message leans on the topic “{self.title}”. Read it as: “{self.anchored}”. Chat "
                         "shorthand is shorthand (nxt = next, yr = year), never the name of something unrelated.")
        if self.person:
            parts.append(f"This message is about the owner's {self.person}, not about the owner: keep facts about "
                         "that person separate from facts about him.")
        return " ".join(parts)


# --------------------------------------------------------------------------------------------- store


def _now() -> datetime:
    return datetime.now(UTC)


def recent_start(history: list[dict[str, Any]], exchanges: int = RECENT_EXCHANGES) -> int:
    """Where the last `exchanges` exchanges before the newest message begin in `history` (0 when it is shorter)."""
    seen = 0
    for index in range(len(history) - 2, -1, -1):
        if history[index].get("role") == "user":
            seen += 1
            if seen >= exchanges:
                return index
    return 0


def _hash(text: str) -> str:
    return hashlib.sha1(" ".join(str(text or "").split()).lower().encode("utf-8"), usedforsecurity=False).hexdigest()


def _parse(moment: str | None) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(moment))
    except (TypeError, ValueError):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class ConversationTopics:
    """Persistent conversations, topics and messages, and the decision for each new message."""

    SOURCE = "topics"

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._ready = False
        #: Per session: the topic of HAYAT's last reply and the questions it put to the owner (asked_of_owner).
        self._asked: dict[str, tuple[str, str]] = {}
        #: Set by the runtime: the event bus.
        self.events: Any = None
        #: Set by the runtime: app/topic_meaning.TopicMeaning, so a return takes the meaning too (None: words alone).
        self.meaning: Any = None

    def _emit(self, event_type: str, payload: dict[str, Any], **scope: Any) -> None:
        """Report activity on the event bus (ids and counts only, never text), so the Brain view shows it."""
        events = getattr(self, "events", None)
        if events is None:
            return
        try:
            events.publish(event_type, self.SOURCE, payload, **scope)
        except Exception:
            log_swallowed(_log, f"publishing {event_type}")

    def status(self) -> dict[str, Any]:
        stats = self.stats()
        current = next((row["title"] for row in self.topics(None, 30) if row["current"]), None)
        return {"current_topic": current, "topics": stats["topics"], "conversations": stats["conversations"],
                "messages_placed": stats["decisions"], "follow_ups_read_in_topic": stats["anchored_follow_ups"],
                "corrected_by_owner": stats["flagged_wrong"]}

    # ---- storage

    def _db(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        if not self._ready:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS conversations(
                    conversation_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, started_at TEXT NOT NULL,
                    last_at TEXT NOT NULL, active_topic_id TEXT NOT NULL DEFAULT '');
                CREATE INDEX IF NOT EXISTS conversations_session ON conversations(session_id, last_at);
                CREATE TABLE IF NOT EXISTS topics(
                    topic_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, session_id TEXT NOT NULL,
                    title TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '', subject_intent TEXT NOT NULL DEFAULT '',
                    terms_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'active',
                    merged_into TEXT NOT NULL DEFAULT '', open_task TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, turns INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS topics_session ON topics(session_id, updated_at);
                CREATE TABLE IF NOT EXISTS topic_messages(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, session_id TEXT NOT NULL,
                    topic_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, content_hash TEXT NOT NULL,
                    relation TEXT NOT NULL DEFAULT '', anchored TEXT NOT NULL DEFAULT '', person TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0, reasons TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS topic_messages_topic ON topic_messages(topic_id, id);
                CREATE INDEX IF NOT EXISTS topic_messages_hash ON topic_messages(session_id, content_hash);
                CREATE TABLE IF NOT EXISTS topic_links(
                    a TEXT NOT NULL, b TEXT NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(a, b, kind));
                CREATE TABLE IF NOT EXISTS topic_overrides(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER, action TEXT NOT NULL,
                    from_topic TEXT NOT NULL DEFAULT '', to_topic TEXT NOT NULL DEFAULT '',
                    decided_relation TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS topic_vectors(
                    content_hash TEXT NOT NULL, model TEXT NOT NULL, vector BLOB NOT NULL,
                    PRIMARY KEY(content_hash, model));
            """)
            self._ready = True
        return db

    def _topic(self, db: sqlite3.Connection, topic_id: str) -> sqlite3.Row | None:
        row = db.execute("SELECT * FROM topics WHERE topic_id=?", (topic_id,)).fetchone()
        # A merged topic speaks through the one it was merged into.
        hops = 0
        while row is not None and row["merged_into"] and hops < 8:
            row = db.execute("SELECT * FROM topics WHERE topic_id=?", (row["merged_into"],)).fetchone()
            hops += 1
        return row

    def _conversation(self, db: sqlite3.Connection, session_id: str) -> sqlite3.Row | None:
        return db.execute("SELECT * FROM conversations WHERE session_id=? ORDER BY last_at DESC LIMIT 1",
                          (session_id,)).fetchone()

    def _new_conversation(self, db: sqlite3.Connection, session_id: str, now: datetime) -> str:
        conversation_id = "c-" + uuid.uuid4().hex[:12]
        db.execute("INSERT INTO conversations(conversation_id,session_id,started_at,last_at) VALUES(?,?,?,?)",
                   (conversation_id, session_id, now.isoformat(), now.isoformat()))
        return conversation_id

    def _new_topic(self, db: sqlite3.Connection, conversation_id: str, session_id: str, text: str, now: datetime,
                   intent: str = "") -> str:
        topic_id = "t-" + uuid.uuid4().hex[:12]
        # "hello" names no subject: the topic waits for the first message that does.
        subject = subject_phrase(text) if own_subject_words(text) else ""
        db.execute("INSERT INTO topics(topic_id,conversation_id,session_id,title,subject,subject_intent,terms_json,"
                   "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                   (topic_id, conversation_id, session_id, topic_title(text) if subject else _title(""), subject, intent,
                    json.dumps(terms(text)), now.isoformat(), now.isoformat()))
        return topic_id

    @staticmethod
    def _last_question(db: sqlite3.Connection, topic_id: str) -> tuple[str, bool]:
        """The topic's last question that stands on its own: the owner's words, or a follow-up already read as a whole question
        (True: one part of an earlier question changed)."""
        rows = db.execute("SELECT text, anchored FROM topic_messages WHERE topic_id=? AND role='user' ORDER BY id DESC "
                          "LIMIT 8", (topic_id,)).fetchall()
        for row in rows:
            reading = str(row["anchored"] or "")
            if reading:
                if reading.endswith("?") and ", about " not in reading and ": " not in reading:
                    return reading, True
                continue
            said = str(row["text"] or "")
            said = ungreeted(said) or said
            if len(said) <= 240 and _QUESTION.search(said) and own_subject_words(said):
                return said, False
        return "", False

    @staticmethod
    def _learn_terms(db: sqlite3.Connection, topic: sqlite3.Row, text: str, weight: float, now: datetime) -> None:
        known = json.loads(topic["terms_json"] or "{}")
        for key, value in terms(text).items():
            known[key] = round(min(3.0, known.get(key, 0.0) + value * weight), 3)
        if len(known) > MAX_TERMS:
            known = dict(sorted(known.items(), key=lambda item: item[1], reverse=True)[:MAX_TERMS])
        db.execute("UPDATE topics SET terms_json=?, updated_at=?, turns=turns+1, status='active' WHERE topic_id=?",
                   (json.dumps(known), now.isoformat(), topic["topic_id"]))

    def _candidates(self, db: sqlite3.Connection, session_id: str, now: datetime) -> list[sqlite3.Row]:
        horizon = (now - RETURN_HORIZON).isoformat()
        return db.execute("SELECT * FROM topics WHERE merged_into='' AND (session_id=? OR updated_at>=?) "
                          "ORDER BY updated_at DESC LIMIT 80", (session_id, horizon)).fetchall()

    # ---- the decision

    def decide(self, session_id: str, text: str, *, now: datetime | None = None, intent: str = "",
               today: date | None = None) -> TopicDecision:
        """Place the owner's message in a conversation and topic, record it, and say how it relates."""
        now = now or _now()
        meaning = self.meaning
        if meaning is None:
            return self._decide(session_id, text, now, intent, today, None)
        from app.topic_meaning import NeedsMeaning

        for _attempt in range(4):
            try:
                return self._decide(session_id, text, now, intent, today, meaning)
            except NeedsMeaning as needed:
                # Nothing was written. The model is asked outside the lock, so the window's topic chip and the Mind
                # view never wait on it (loading it takes about 3 s), and the message is decided again with them.
                if not self._learn_meaning(meaning, needed.pairs):
                    break
        return self._decide(session_id, text, now, intent, today, None)

    def _learn_meaning(self, meaning: Any, pairs: list[tuple[str, str]]) -> bool:
        """Embed what a decision was missing, outside the lock, and keep it; False when the model cannot."""
        rows = meaning.learn(pairs)
        if not rows:
            return False
        with self._lock, closing(self._db()) as db, db:
            meaning.keep(db, rows)
        return True

    def _decide(self, session_id: str, text: str, now: datetime, intent: str, today: date | None,
                meaning: Any) -> TopicDecision:
        value = " ".join(str(text or "").split())
        with self._lock, closing(self._db()) as db, db:
            conversation = self._conversation(db, session_id)
            last_at = _parse(conversation["last_at"]) if conversation is not None else None
            active = self._topic(db, conversation["active_topic_id"]) if conversation is not None and conversation["active_topic_id"] else None
            reasons: list[str] = []
            gap = now - last_at if last_at is not None else None
            fresh = conversation is None or gap is None or gap >= NEW_CONVERSATION_GAP
            candidates = [row for row in self._candidates(db, session_id, now)
                          if active is None or row["topic_id"] != active["topic_id"]]
            message_terms = terms(value)
            relation, topic, confidence = "", None, 0.5
            said_new = False
            person_match = _PERSON.search(value)
            person = ""
            if person_match:
                person = person_match.group("who").lower() + (f" {person_match.group('name')}" if person_match.group("name") else "")

            def best_other(words: dict[str, float]) -> tuple[sqlite3.Row | None, float]:
                """The earlier topic that fits best: one of this conversation before one of another. "Back to that: when does the final start?" went to last week's final."""
                scored = sorted(((similarity(words, json.loads(row["terms_json"] or "{}")), row) for row in candidates),
                                key=lambda pair: pair[0], reverse=True)
                if conversation is not None and not fresh:
                    own = [pair for pair in scored if pair[0] >= 0.2 and pair[1]["conversation_id"] == conversation["conversation_id"]]
                    scored = own or scored
                return (scored[0][1], scored[0][0]) if scored and scored[0][0] > 0 else (None, 0.0)

            def shared(words: dict[str, float], row: sqlite3.Row | None) -> int:
                """How many of the message's own words the topic has met (one shared verb is not a subject).

                A shared category ("#code") is not a word: counted as one, "python" alone was two shared words."""
                known = json.loads(row["terms_json"] or "{}") if row is not None else {}
                return sum(1 for key in words if not key.startswith("#") and known.get(key, 0.0) >= 0.3)

            active_score = similarity(message_terms, json.loads(active["terms_json"] or "{}")) if active is not None else 0.0
            near: dict[str, float] = {}

            def named_only_there(row: sqlite3.Row) -> bool:
                """Whether the message speaks of something that the earlier topic is about and the current one is not.

                Two talks about the same two phone plans, the second with other prices: "if Brisk drops to $16.70, what's the difference per GB?" went back to
                the first, because "drops" and "difference" had been said there too, and was worked out with its price (28 December 2026). What the message
                names is known where they are now; a verb that only the earlier talk had met is no reason to leave."""
                if active is None or not shared(message_terms, active):
                    return True
                here, there = (json.loads(one["terms_json"] or "{}") for one in (active, row))
                about = terms(f"{row['title']} {row['subject']}")
                return any(there.get(key, 0.0) >= 0.3 and here.get(key, 0.0) < 0.3 and key in about for key in message_terms if not key.startswith("#"))

            def closeness(rows: list[sqlite3.Row]) -> dict[str, float] | None:
                """How close the message is in meaning to each topic: to the nearest of the owner's last messages
                there (app/topic_meaning.py). None without the embedding model: words decide alone, as before."""
                if meaning is None:
                    return None
                from app.topic_meaning import MESSAGES_PER_TOPIC

                needed = [row for row in rows if row["topic_id"] not in near]
                if needed:
                    pairs: list[tuple[str, str]] = [(_hash(value), value)]
                    said: dict[str, list[str]] = {}
                    for row in needed:
                        messages = db.execute("SELECT content_hash, text FROM topic_messages WHERE topic_id=? AND "
                                              "role='user' ORDER BY id DESC LIMIT ?",
                                              (row["topic_id"], MESSAGES_PER_TOPIC)).fetchall()
                        said[row["topic_id"]] = [item["content_hash"] for item in messages]
                        pairs += [(item["content_hash"], item["text"]) for item in messages]
                    vectors = meaning.vectors(db, pairs)
                    mine = vectors.get(_hash(value)) if vectors is not None else None
                    if mine is None:
                        return None
                    for topic_id, hashes in said.items():
                        near[topic_id] = max((float(mine @ vectors[item]) for item in hashes if item in vectors),
                                             default=0.0)
                return {row["topic_id"]: near[row["topic_id"]] for row in rows}

            def keeps_meaning(target: sqlite3.Row | None, *, said_so: bool = False) -> bool:
                """Whether going back to `target` keeps the message's meaning: nearly the same as something the owner
                said there, and nearer to it than to the topic he is in. True without the embedding model.

                `said_so`: he says he is going back, or updating something said there, and his words found `target`:
                then the meaning need only not point elsewhere (nearer to it than to the current topic)."""
                if target is None or meaning is None:
                    return True
                current = active if active is not None and active["topic_id"] != target["topic_id"] else None
                scores = closeness([target] + ([current] if current is not None else []))
                if scores is None:
                    return True
                there = scores[target["topic_id"]]
                here = scores[current["topic_id"]] if current is not None else 0.0
                if there > here and (said_so or there >= meaning.calibration.same):
                    return True
                reasons.append(f"shares words with “{target['title']}”, not its meaning (closeness {there:.2f})")
                return False

            def nearest_in_meaning() -> tuple[sqlite3.Row, float] | None:
                """The earlier topic a "back to ..." means when its words name none ("let's go back to the bread
                thing" for a sourdough starter): the closest of the recent topics, close enough and nearer than the
                topic he is in."""
                if meaning is None or not candidates:
                    return None
                from app.topic_meaning import CUE_TOPICS

                pool = candidates[:CUE_TOPICS]
                scores = closeness(pool + ([active] if active is not None else []))
                if not scores:
                    return None
                best = max(pool, key=lambda row: scores[row["topic_id"]])
                there = scores[best["topic_id"]]
                here = scores[active["topic_id"]] if active is not None else 0.0
                calibration = meaning.calibration
                return (best, there) if there >= calibration.found and there >= here + calibration.margin else None

            # "this is same reply ... look again but deeper", "i didn't ask about X, i was asking you to Y": a message
            # about the last answer belongs to the topic of that answer. Filed as a new topic (as it was on
            # 2026-11-11), the very exchange it complains about is set aside and the reply comes from somewhere else.
            from app.answer_feedback import read as read_feedback

            feedback = read_feedback(value)
            if feedback is not None and not feedback.about_answer:
                feedback = None
            if feedback is not None and active is not None and not fresh:
                target = active
                if feedback.restated:
                    restated_terms = terms(feedback.restated)
                    own = similarity(restated_terms, json.loads(active["terms_json"] or "{}"))
                    other, score = best_other(restated_terms)
                    if (other is not None and score >= CONTINUE_THRESHOLD and score > own
                            and shared(restated_terms, other) >= 2):
                        target = other
                        reasons.append(f"restates a request that belongs to “{other['title']}” (match {score:.2f})")
                relation, topic, confidence = "correction", target, 0.85
                reasons.append(feedback.describe() or "corrects how the last message was understood")
            else:
                feedback = None
            if not relation and _RETURN.search(value):
                cue_free = {key: weight for key, weight in message_terms.items()
                            if key.lstrip("#") not in {_stem(word) for word in _RETURN_FILLER}}
                other, score = best_other(cue_free)
                own_score = similarity(cue_free, json.loads(active["terms_json"] or "{}")) if active is not None else 0.0
                if other is not None and score >= 0.2 and score >= own_score and keeps_meaning(other, said_so=True):
                    relation, topic, confidence = "return", other, min(0.95, 0.55 + score / 2)
                    reasons.append(f"goes back to an earlier topic (match {score:.2f})")
                elif (meant := nearest_in_meaning()) is not None:
                    relation, topic, confidence = "return", meant[0], round(min(0.9, meant[1]), 2)
                    reasons.append(f"goes back to the earlier topic it means, “{meant[0]['title']}” "
                                   f"(closeness {meant[1]:.2f})")
                elif active is not None and not fresh:
                    relation, topic, confidence = "reference", active, 0.6
                    reasons.append("refers to something said earlier in this topic")
            if not relation and active is not None and not fresh and _CORRECTION.match(value):
                relation, topic, confidence = "correction", active, 0.85
                reasons.append("corrects how the last message was understood")
            if not relation and _TASK_STATUS.match(value):
                running = db.execute("SELECT * FROM topics WHERE session_id=? AND open_task!='' ORDER BY updated_at DESC "
                                     "LIMIT 1", (session_id,)).fetchone()
                if running is not None or (active is not None and not fresh):
                    relation, topic, confidence = "task_status", running or active, 0.8
                    reasons.append("asks about work that is still running" if running is not None
                                   else "asks how the current topic's work is going")
            if not relation and active is not None and not fresh and _CONNECT.search(value):
                other, score = best_other(message_terms)
                if other is not None and score >= 0.15 and active_score >= 0.1:
                    relation, topic, confidence = "connect", active, 0.7
                    reasons.append(f"connects this topic with “{other['title']}”")
                    db.execute("INSERT OR IGNORE INTO topic_links(a,b,kind,at) VALUES(?,?,?,?)",
                               (active["topic_id"], other["topic_id"], "connected", now.isoformat()))
            if not relation and is_small_talk(value):
                if active is not None and not fresh:
                    relation, topic, confidence = "small_talk", active, 0.9
                else:
                    relation, confidence = "small_talk", 0.9
                reasons.append("a few words of conversation")
            if (not relation and active is not None and not fresh and gap is not None and gap <= ANCHOR_WINDOW
                    and (_REFINES.match(value) or reshapes_answer(value))):
                relation, topic, confidence = "continue", active, 0.8
                reasons.append("refines the last answer")
            if (not relation and active is not None and not fresh and gap is not None and gap <= ANCHOR_WINDOW
                    and _UPDATE.match(value)):
                # "Actually I moved to Austin last week" updates what was just said. Filed as a new topic, it was set
                # aside when "where do I live now?" went back to "I live in Seattle ...", and the reply said Seattle.
                relation, topic, confidence = "continue", active, 0.8
                reasons.append("updates something the owner said in this topic")
            if not relation and not fresh and _CHANGES_FACT.match(value):
                other, score = best_other(message_terms)
                if (other is not None and score > active_score and shared(message_terms, other) >= 1
                        and named_only_there(other) and keeps_meaning(other, said_so=True)):
                    relation, topic, confidence = "return", other, 0.75
                    reasons.append(f"updates something said in “{other['title']}” (match {score:.2f})")
            if (not relation and active is not None and not fresh and gap is not None and gap <= ANCHOR_WINDOW
                    and _JOINING.search(value)):
                relation, topic, confidence = "continue", active, 0.8
                reasons.append("adds someone or something to the plan under discussion")
            if (not relation and active is not None and not fresh and gap is not None and gap <= ANCHOR_WINDOW
                    and _CARRIES_ON.match(value) and not _QUESTION.search(value) and len(value.split()) <= 16
                    and not _NEW_TOPIC.search(value)):
                relation, topic, confidence = "continue", active, 0.7
                reasons.append("carries on what he was saying")
            topic_terms = json.loads(active["terms_json"] or "{}") if active is not None else {}
            lean = "" if relation else leans_on_topic(value, topic_terms)
            known = "" if relation or lean else opens_with_someone_known(value)
            if not relation and (lean or known) and active is not None and gap is not None and gap <= ANCHOR_WINDOW:
                relation, topic, confidence = "continue", active, 0.8
                reasons.append(lean or known)
                # "is it still worth it when it is minus 10 outside?" is about the heat pump: said in full for a search.
                lean = lean or (known if _QUESTION.search(value) and "something" in known else "")
            asked = self._asked.get(session_id)
            if (not relation and asked and active is not None and asked[0] == active["topic_id"] and not fresh
                    and gap is not None and gap <= ANCHOR_WINDOW and not _NEW_TOPIC.search(value)
                    and answers(value, asked[1])):
                # 2026-12-08: HAYAT asked "Do you already use Linux, write Python, or is that all new?" and "i know
                # linux python and ubuntu even" was filed as a new topic by its own words. An answer to what HAYAT
                # just asked carries on the conversation it was asked in. After the leaning rule, so "yes, and for
                # 2028?" is still read through its topic.
                relation, topic, confidence = "continue", active, 0.8
                reasons.append("answers what HAYAT just asked")
            if not relation and _NEW_TOPIC.search(value):
                said_new = True
                other, score = best_other({key: weight for key, weight in message_terms.items() if key.lstrip("#") not in {_stem(word) for word in _NEW_TOPIC_FILLER}})
                # Two shared words, as every other return needs: on "python" alone, "Let's talk about Python lists"
                # went back to another session's "kill a stuck Python process", and the list questions after it were
                # answered with process-killing code (live stress test, 2026-11-15).
                if (other is not None and score >= RETURN_THRESHOLD and shared(message_terms, other) >= 2
                        and keeps_meaning(other)):
                    relation, topic, confidence = "return", other, 0.7
                    reasons.append(f"says it is another subject, and it matches an earlier topic (match {score:.2f})")
                else:
                    relation, confidence = "new_topic", 0.85
                    reasons.append("says it is a new subject")
            if (not relation and active is not None and not fresh and gap is not None and gap <= ANCHOR_WINDOW
                    and (_about_the_last_answer(value) or works_on_what_was_said(value))):
                # "work on it", "do it", "go on": about the reply just given. One shared verb ("work") once sent
                # this to a day-old topic about something else, and "can u fix it?" followed it there.
                relation, topic, confidence = "continue", active, 0.7
                reasons.append("acts on the last reply")
            if not relation and active is not None and not fresh and not active["subject"] and own_subject_words(value):
                # "hello" then "what's the capital of Australia?": the first subject of the conversation fills the
                # greeting's empty topic instead of leaving an empty topic behind.
                relation, topic, confidence = "new_topic", active, 0.8
                reasons.append("the first subject of this conversation")
            if not relation and active is not None and not fresh and gap is not None and gap <= ANCHOR_WINDOW:
                last = db.execute("SELECT text FROM topic_messages WHERE session_id=? AND role='user' ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
                if rests_on_this_talk(value, str(last["text"] or "") if last is not None else ""):
                    relation, topic, confidence = "continue", active, 0.75
                    reasons.append("only this conversation says what it means")
            if not relation and active is not None and not fresh:
                other, score = best_other(message_terms)
                words_return = (other is not None and score >= RETURN_THRESHOLD and score > active_score + 0.2
                                and shared(message_terms, other) >= 2)
                # Asked only when the words would go back: a topic that shares the words but not the meaning neither
                # takes the message nor pulls it out of the current topic.
                of_both = words_return and not named_only_there(other)
                refused = words_return and (of_both or not keeps_meaning(other))
                if of_both:
                    relation, topic, confidence = "continue", active, 0.8
                    reasons.append(f"speaks of what the current topic is about; the earlier talk about it, “{other['title']}”, stays where it is")
                elif active_score >= CONTINUE_THRESHOLD and not (other is not None and score >= active_score + 0.35
                                                               and not refused):
                    relation, topic, confidence = "continue", active, min(0.95, 0.5 + active_score / 2)
                    reasons.append(f"shares its subject with the current topic (match {active_score:.2f})")
                elif words_return and not refused:
                    relation, topic, confidence = "return", other, min(0.9, 0.4 + score / 2)
                    reasons.append(f"matches an earlier topic, “{other['title']}” (match {score:.2f})")
                # Two words of its own subject, none shared: a new topic. One new word is kept in the current topic,
                # because splitting wrongly drops context the answer needed ("why do some need boosters?").
                elif len(own_subject_words(value)) >= 2 or names_one_thing(value):
                    relation, confidence = "new_topic", round(0.75 - active_score, 2)
                    reasons.append("names a subject unrelated to the current topic")
                else:
                    relation, topic, confidence = "continue", active, 0.45
                    reasons.append("too short to tell; kept in the current topic")
            if not relation:
                other, score = best_other(message_terms)
                if (other is not None and score >= RETURN_THRESHOLD and fresh and conversation is not None
                        and shared(message_terms, other) >= 2 and keeps_meaning(other)):
                    relation, topic, confidence = "return", other, min(0.85, 0.35 + score / 2)
                    reasons.append(f"after a break, matches an earlier topic, “{other['title']}” (match {score:.2f})")
                else:
                    relation, confidence = ("new_conversation" if fresh else "new_topic"), 0.8
                    reasons.append("the first message of this conversation" if conversation is None
                                   else "the first message after a long break" if fresh else "a new subject")
            if person and person_match is not None and person_match.start() >= 25:
                person = ""  # named in passing, not what the message is about
            if person and relation in {"new_topic", "new_conversation", "continue"}:
                reasons.append(f"gives information about the owner's {person}")
                if relation == "new_topic":
                    relation = "other_person"
            # Where the message goes.
            if fresh or conversation is None:
                conversation_id = self._new_conversation(db, session_id, now)
            else:
                conversation_id = conversation["conversation_id"]
            previous_topic_id = active["topic_id"] if active is not None else ""
            if topic is None:
                topic_id = self._new_topic(db, conversation_id, session_id, value, now, intent)
                topic = db.execute("SELECT * FROM topics WHERE topic_id=?", (topic_id,)).fetchone()
            elif relation not in {"small_talk", "task_status"}:
                # Of a complaint, only the restated request says what the topic is about.
                learned = feedback.restated if feedback is not None else value
                if learned:
                    self._learn_terms(db, topic, learned, 0.5 if lean else 1.0, now)
            subject_source = feedback.restated if feedback is not None else value
            if not topic["subject"] and subject_source and own_subject_words(subject_source):
                db.execute("UPDATE topics SET subject=?, title=?, subject_intent=? WHERE topic_id=?",
                           (subject_phrase(subject_source), topic_title(subject_source), intent,
                            topic["topic_id"]))
                topic = db.execute("SELECT * FROM topics WHERE topic_id=?", (topic["topic_id"],)).fetchone()
            db.execute("UPDATE conversations SET last_at=?, active_topic_id=? WHERE conversation_id=?",
                       (now.isoformat(), topic["topic_id"], conversation_id))
            if relation == "return":
                db.execute("UPDATE topics SET status='active', updated_at=? WHERE topic_id=?", (now.isoformat(), topic["topic_id"]))
            if previous_topic_id and previous_topic_id != topic["topic_id"]:
                db.execute("UPDATE topics SET status='dormant' WHERE topic_id=? AND status='active'", (previous_topic_id,))
            decision = TopicDecision(
                relation=relation, topic_id=topic["topic_id"], title=topic["title"], conversation_id=conversation_id,
                previous_topic_id=previous_topic_id, confidence=round(float(confidence), 2), reasons=reasons,
                person=person, original=value, topic_subject=topic["subject"], said_new_subject=said_new)
            if feedback is not None and relation == "correction":
                decision.feedback = {**feedback.to_dict(), "said": feedback.describe()}
            if relation == "connect":
                decision.connected_topic_ids = [row["b"] for row in db.execute(
                    "SELECT b FROM topic_links WHERE a=? AND kind='connected'", (topic["topic_id"],))]
            # A topic about a person is never turned into a search query ("what should she pack?").
            if lean and relation == "continue" and topic["subject"] and topic["subject"] != subject_phrase(value) \
                    and not _PERSON.search(topic["subject"]):
                decision.question, changed_before = self._last_question(db, topic["topic_id"])
                from app.followup_question import swapped

                changed = swapped(decision.question, resolve_relative_years(expand(value), today)) if decision.question else ""
                # "and gold?" after the price of silver: "was it higher last week?" is about gold now.
                reading, query = anchor(value, decision.question if changed_before else topic["subject"], today=today)
                # A translation or a unit conversion is already one plain question of its own.
                decision.swapped = bool(changed) and not reading.lower().startswith(("translate ", "how many "))
                if decision.swapped:
                    # The question itself is the search, without the words that only make it a question.
                    query = re.sub(r"(?i)^what(?:['’]s|\s+is|\s+are|\s+was|\s+were)\s+(?:the\s+)?", "", changed.rstrip("?"))
                decision.anchored, decision.query = (changed if decision.swapped else reading), query
            cursor = db.execute(
                "INSERT INTO topic_messages(conversation_id,session_id,topic_id,role,text,content_hash,relation,anchored,"
                "person,confidence,reasons,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (conversation_id, session_id, topic["topic_id"], "user", value[:4000], _hash(value), relation,
                 decision.anchored, decision.person, decision.confidence, "; ".join(reasons), now.isoformat()))
            decision.message_id = int(cursor.lastrowid or 0)
            if relation == "return" or (relation == "correction" and previous_topic_id
                                        and previous_topic_id != topic["topic_id"]):
                decision.restored = self._transcript(db, topic["topic_id"], before=decision.message_id)
        self._emit("TOPIC_PLACED", {"relation": relation, "topic_id": decision.topic_id,
                                    "previous_topic_id": previous_topic_id, "anchored": bool(decision.anchored),
                                    "confidence": decision.confidence}, session_id=session_id)
        return decision

    def observe_reply(self, decision: TopicDecision | None, reply: str, *, open_task: str = "",
                      session_id: str = "", now: datetime | None = None) -> None:
        """Keep the reply with its topic, so the topic can be restored later; note running work."""
        if decision is None or not str(reply or "").strip():
            return
        now = now or _now()
        # Its lines kept: a restored exchange goes back to the brain, and a reply stored as one line came back as one.
        # "What's a good way to learn Rust in a month?" asked again the next day was answered with the earlier plan
        # copied from the restored exchange, its four weeks run into one paragraph (live, 2026-12-16).
        value = re.sub(r"\n{3,}", "\n\n", "\n".join(" ".join(line.split()) for line in str(reply).splitlines()).strip())
        with self._lock:
            questions = asked_of_owner(str(reply))
            if questions:
                self._asked[session_id or ""] = (decision.topic_id, questions)
            else:
                self._asked.pop(session_id or "", None)
        with self._lock, closing(self._db()) as db, db:
            db.execute(
                "INSERT INTO topic_messages(conversation_id,session_id,topic_id,role,text,content_hash,relation,at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (decision.conversation_id, session_id or "", decision.topic_id, "assistant", value[:1500],
                 _hash(reply), decision.relation, now.isoformat()))
            if open_task:
                db.execute("UPDATE topics SET open_task=? WHERE topic_id=?", (open_task, decision.topic_id))
            row = db.execute("SELECT * FROM topics WHERE topic_id=?", (decision.topic_id,)).fetchone()
            if row is not None:
                known = json.loads(row["terms_json"] or "{}")
                for key, weight in terms(value[:600]).items():
                    if key in known:  # a reply reinforces the topic's words; it never adds the model's own
                        known[key] = round(min(3.0, known[key] + 0.25 * weight), 3)
                db.execute("UPDATE topics SET terms_json=? WHERE topic_id=?", (json.dumps(known), decision.topic_id))

    def task_finished(self, task: str, reply: str = "", *, now: datetime | None = None) -> dict[str, str] | None:
        """A background job reported back: file its result under the topic that started it and close the task."""
        if not task:
            return None
        now = now or _now()
        with self._lock, closing(self._db()) as db, db:
            topic = db.execute("SELECT * FROM topics WHERE open_task=? ORDER BY updated_at DESC LIMIT 1", (task,)).fetchone()
            if topic is None:
                return None
            db.execute("UPDATE topics SET open_task='' WHERE open_task=?", (task,))
            value = " ".join(str(reply or "").split())
            if value:
                db.execute("INSERT INTO topic_messages(conversation_id,session_id,topic_id,role,text,content_hash,relation,at) "
                           "VALUES(?,?,?,?,?,?,?,?)", (topic["conversation_id"], topic["session_id"], topic["topic_id"],
                                                        "assistant", value[:1500], _hash(reply), "task_result", now.isoformat()))
        return {"topic_id": topic["topic_id"], "title": topic["title"], "subject": topic["subject"]}

    # ---- history in scope

    @staticmethod
    def _transcript(db: sqlite3.Connection, topic_id: str, *, before: int | None = None, limit: int = 8) -> list[dict[str, Any]]:
        ids = [topic_id] + [row["topic_id"] for row in db.execute("SELECT topic_id FROM topics WHERE merged_into=?", (topic_id,))]
        marks = ",".join("?" for _ in ids)
        bound = " AND id<?" if before else ""
        rows = db.execute(f"SELECT role,text,at FROM topic_messages WHERE topic_id IN ({marks}){bound} "  # noqa: S608 - placeholders only
                          "ORDER BY id DESC LIMIT ?", (*ids, *( [before] if before else []), limit)).fetchall()
        return [{"role": row["role"], "content": row["text"], "at": row["at"]} for row in reversed(rows)]

    def scope_history(self, session_id: str, history: list[dict[str, Any]],
                      decision: TopicDecision | None) -> tuple[list[dict[str, Any]], list[str]]:
        """The history that belongs to this message's topic, and the titles of the topics set aside.

        Messages whose topic is known and different are left out; messages this module never saw (older history,
        notices, recaps) are kept, because dropping context on a guess is worse than keeping it.
        """
        if decision is None or not history:
            return history, []
        allowed = {decision.topic_id, *decision.connected_topic_ids}
        try:
            with self._lock, closing(self._db()) as db:
                for row in db.execute("SELECT topic_id FROM topics WHERE merged_into IN (%s)" % ",".join("?" for _ in allowed),  # noqa: S608
                                      tuple(allowed)):
                    allowed.add(row["topic_id"])
                hashes = {_hash(item.get("content", "")) for item in history if item.get("role") == "user"}
                owner_of: dict[str, str] = {}
                if hashes:
                    marks = ",".join("?" for _ in hashes)
                    for row in db.execute(f"SELECT content_hash, topic_id FROM topic_messages WHERE session_id=? AND role='user' "  # noqa: S608
                                          f"AND content_hash IN ({marks}) ORDER BY id", (session_id, *hashes)):
                        owner_of[row["content_hash"]] = row["topic_id"]
                merged = {row["topic_id"]: row["merged_into"] for row in db.execute(
                    "SELECT topic_id, merged_into FROM topics WHERE merged_into!=''")}
                titles = {row["topic_id"]: row["title"] for row in db.execute(
                    "SELECT topic_id,title FROM topics WHERE topic_id IN (%s)" % ",".join("?" for _ in set(owner_of.values()) or [""]),  # noqa: S608
                    tuple(set(owner_of.values())) or ("",))}
        except sqlite3.Error:
            log_swallowed(_log, "reading topics for the reply's history")
            return history, []
        kept: list[dict[str, Any]] = []
        set_aside: list[str] = []
        current: str | None = None
        recent_from = len(history) if decision.said_new_subject else recent_start(history, RECENT_EXCHANGES)
        for index, item in enumerate(history):
            last = index == len(history) - 1
            if item.get("role") == "user":
                current = owner_of.get(_hash(item.get("content", "")))
                while current in merged:
                    current = merged[current]
            if (last or index >= recent_from or item.get("role") == "system" or current is None
                    or current in allowed):
                kept.append(item)
            else:
                title = titles.get(current or "", "")
                if title and title not in set_aside:
                    set_aside.append(title)
        if decision.restored:
            present = {_hash(item.get("content", "")) for item in kept}
            # Marked, so the reply writer can put them next to the message that went back to them.
            restored = [{"role": item["role"], "content": item["content"], "restored": True}
                        for item in decision.restored if _hash(item["content"]) not in present]
            if restored:
                when = local_minute(decision.restored[0].get("at"))
                marker = {"role": "system", "restored": True, "content": f"Restored from the earlier topic "
                          f"“{decision.title}” (from {when}). This is that topic's own earlier exchange:"}
                kept = [marker, *restored, {"role": "system", "restored": True, "content": "End of the restored topic. "
                                            "The owner's message now follows."}, *kept]
        return kept, set_aside

    # ---- the owner's controls

    def _override(self, db: sqlite3.Connection, action: str, message_id: int | None, from_topic: str, to_topic: str,
                  relation: str = "") -> None:
        db.execute("INSERT INTO topic_overrides(message_id,action,from_topic,to_topic,decided_relation,at) VALUES(?,?,?,?,?,?)",
                   (message_id, action, from_topic, to_topic, relation, _now().isoformat()))
        self._emit("TOPIC_CHANGED_BY_OWNER", {"action": action, "from_topic": from_topic, "to_topic": to_topic})

    def separate(self, message_id: int) -> dict[str, Any]:
        """The owner says this message started something else: give it (and what followed it in that topic) its own topic."""
        with self._lock, closing(self._db()) as db, db:
            row = db.execute("SELECT * FROM topic_messages WHERE id=? AND role='user'", (message_id,)).fetchone()
            if row is None:
                return {"separated": False, "reason": "No message with that id."}
            now = _now()
            new_id = self._new_topic(db, row["conversation_id"], row["session_id"], row["text"], now)
            db.execute("UPDATE topic_messages SET topic_id=? WHERE topic_id=? AND id>=?", (new_id, row["topic_id"], message_id))
            db.execute("UPDATE conversations SET active_topic_id=? WHERE conversation_id=? AND active_topic_id=?",
                       (new_id, row["conversation_id"], row["topic_id"]))
            db.execute("UPDATE topics SET status='dormant' WHERE topic_id=?", (row["topic_id"],))
            self._override(db, "separate", message_id, row["topic_id"], new_id, row["relation"])
            title = db.execute("SELECT title FROM topics WHERE topic_id=?", (new_id,)).fetchone()["title"]
        return {"separated": True, "topic_id": new_id, "title": title, "from_topic": row["topic_id"]}

    def same_topic(self, message_id: int) -> dict[str, Any]:
        """The owner says this message continued the topic before it: merge its topic into that one."""
        with self._lock, closing(self._db()) as db, db:
            row = db.execute("SELECT * FROM topic_messages WHERE id=? AND role='user'", (message_id,)).fetchone()
            if row is None:
                return {"merged": False, "reason": "No message with that id."}
            before = db.execute("SELECT topic_id FROM topic_messages WHERE session_id=? AND id<? AND topic_id!=? "
                                "ORDER BY id DESC LIMIT 1", (row["session_id"], message_id, row["topic_id"])).fetchone()
            if before is None:
                return {"merged": False, "reason": "There is no earlier topic in this conversation to join."}
        result = self.merge(row["topic_id"], before["topic_id"], action="same_topic", message_id=message_id,
                            relation=row["relation"])
        return result

    def merge(self, source: str, into: str, *, action: str = "merge", message_id: int | None = None,
              relation: str = "") -> dict[str, Any]:
        if source == into:
            return {"merged": False, "reason": "That is the same topic."}
        with self._lock, closing(self._db()) as db, db:
            first, second = self._topic(db, source), self._topic(db, into)
            if first is None or second is None:
                return {"merged": False, "reason": "Unknown topic."}
            if first["topic_id"] == second["topic_id"]:
                return {"merged": False, "reason": "Those are already one topic."}
            combined = json.loads(second["terms_json"] or "{}")
            for key, value in json.loads(first["terms_json"] or "{}").items():
                combined[key] = round(min(3.0, combined.get(key, 0.0) + value), 3)
            db.execute("UPDATE topics SET terms_json=?, turns=turns+?, updated_at=?, status='active' WHERE topic_id=?",
                       (json.dumps(dict(sorted(combined.items(), key=lambda kv: kv[1], reverse=True)[:MAX_TERMS])),
                        int(first["turns"]), _now().isoformat(), second["topic_id"]))
            db.execute("UPDATE topics SET merged_into=?, status='merged' WHERE topic_id=?", (second["topic_id"], first["topic_id"]))
            db.execute("UPDATE topic_messages SET topic_id=? WHERE topic_id=?", (second["topic_id"], first["topic_id"]))
            db.execute("UPDATE conversations SET active_topic_id=? WHERE active_topic_id=?", (second["topic_id"], first["topic_id"]))
            self._override(db, action, message_id, first["topic_id"], second["topic_id"], relation)
        return {"merged": True, "topic_id": second["topic_id"], "title": second["title"], "from_topic": first["topic_id"]}

    def reactivate(self, session_id: str, topic_id: str) -> dict[str, Any]:
        """Make an earlier topic the current one: the next message continues it."""
        with self._lock, closing(self._db()) as db, db:
            topic = self._topic(db, topic_id)
            if topic is None:
                return {"reactivated": False, "reason": "Unknown topic."}
            conversation = self._conversation(db, session_id)
            now = _now()
            conversation_id = conversation["conversation_id"] if conversation is not None else self._new_conversation(db, session_id, now)
            db.execute("UPDATE conversations SET active_topic_id=?, last_at=? WHERE conversation_id=?",
                       (topic["topic_id"], now.isoformat(), conversation_id))
            db.execute("UPDATE topics SET status='active', updated_at=? WHERE topic_id=?", (now.isoformat(), topic["topic_id"]))
            self._override(db, "reactivate", None, "", topic["topic_id"])
        return {"reactivated": True, "topic_id": topic["topic_id"], "title": topic["title"]}

    # ---- reading

    def topics(self, session_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, closing(self._db()) as db:
            rows = db.execute(
                "SELECT t.*, (SELECT COUNT(*) FROM topic_messages m WHERE m.topic_id=t.topic_id AND m.role='user') AS asked, "
                "(SELECT GROUP_CONCAT(SUBSTR(m.text, 1, 400), ' ') FROM topic_messages m WHERE m.topic_id=t.topic_id AND m.role='user') AS said "
                "FROM topics t WHERE merged_into='' " + ("AND session_id=? " if session_id else "")
                + "ORDER BY updated_at DESC LIMIT ?", ((session_id, limit) if session_id else (limit,))).fetchall()
            active = {row["active_topic_id"] for row in db.execute("SELECT active_topic_id FROM conversations")}
        return [{"topic_id": row["topic_id"], "title": row["title"], "subject": row["subject"], "status": row["status"],
                 "messages": int(row["asked"]), "updated_at": row["updated_at"], "created_at": row["created_at"],
                 "open_task": row["open_task"], "current": row["topic_id"] in active,
                 "words": _as_said([key for key, _ in sorted(json.loads(row["terms_json"] or "{}").items(),
                                                             key=lambda kv: kv[1], reverse=True) if not key.startswith("#")][:6], f"{row['subject']} {row['said'] or ''}")}
                for row in rows]

    def messages(self, topic_id: str, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock, closing(self._db()) as db:
            rows = db.execute("SELECT * FROM topic_messages WHERE topic_id=? ORDER BY id DESC LIMIT ?", (topic_id, limit)).fetchall()
        return [{"id": row["id"], "role": row["role"], "text": row["text"], "relation": row["relation"],
                 "anchored": row["anchored"], "person": row["person"], "at": row["at"], "reasons": row["reasons"]}
                for row in reversed(rows)]

    def decision_in_window(self, message_id: int, start, end, session_id: str | None = None) -> dict[str, Any] | None:
        with self._lock, closing(self._db()) as db:
            row = db.execute(
                "SELECT m.*, t.title AS topic FROM topic_messages m LEFT JOIN topics t ON t.topic_id=m.topic_id "
                "WHERE m.id=? AND m.role='user' AND m.at>=? AND m.at<? AND (? IS NULL OR m.session_id=?)",
                (message_id, start.isoformat(), end.isoformat(), session_id, session_id),
            ).fetchone()
        return {key: row[key] for key in ("id", "topic", "relation", "at", "text", "reasons", "anchored", "session_id")} if row else None

    def recent_decisions(self, session_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, closing(self._db()) as db:
            rows = db.execute(
                "SELECT m.*, t.title FROM topic_messages m LEFT JOIN topics t ON t.topic_id=m.topic_id WHERE m.role='user' "
                + ("AND m.session_id=? " if session_id else "") + "ORDER BY m.id DESC LIMIT ?",
                ((session_id, limit) if session_id else (limit,))).fetchall()
        return [{"id": row["id"], "text": row["text"][:160], "relation": row["relation"], "topic": row["title"],
                 "topic_id": row["topic_id"], "anchored": row["anchored"], "confidence": row["confidence"],
                 "reasons": row["reasons"], "at": row["at"]} for row in rows]

    def stats(self) -> dict[str, Any]:
        """Measured: decisions by relation, and how many the owner had to fix."""
        with self._lock, closing(self._db()) as db:
            by_relation = {row[0]: int(row[1]) for row in db.execute(
                "SELECT relation, COUNT(*) FROM topic_messages WHERE role='user' GROUP BY relation")}
            decided = sum(by_relation.values())
            overrides = {row[0]: int(row[1]) for row in db.execute("SELECT action, COUNT(*) FROM topic_overrides GROUP BY action")}
            topics = int(db.execute("SELECT COUNT(*) FROM topics WHERE merged_into=''").fetchone()[0])
            conversations = int(db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0])
            anchored = int(db.execute("SELECT COUNT(*) FROM topic_messages WHERE anchored!=''").fetchone()[0])
            returned = int(db.execute("SELECT COUNT(DISTINCT topic_id) FROM topic_messages WHERE relation='return'").fetchone()[0])
        errors = overrides.get("separate", 0) + overrides.get("same_topic", 0)
        return {"decisions": decided, "by_relation": by_relation, "topics": topics, "conversations": conversations,
                "anchored_follow_ups": anchored, "topics_returned_to": returned, "owner_fixes": overrides,
                "flagged_wrong": errors}

    def report(self, session_id: str | None = None) -> dict[str, Any]:
        return {"stats": self.stats(), "topics": self.topics(session_id, 12),
                "recent": self.recent_decisions(session_id, 10)}


def _title(subject: str) -> str:
    value = " ".join(str(subject or "").split()).strip(" ?!.,")
    if not value:
        return "Conversation"
    if re.match(r"(?i)https?://\S+$", value):
        value = re.sub(r"(?i)^https?://(?:www\.)?", "", value).rstrip("/")
        return value if len(value) <= 60 else value[:57] + "…"
    value = value[0].upper() + value[1:]
    return value if len(value) <= 60 else value[:57].rsplit(" ", 1)[0] + "…"


def anchor(text: str, subject: str, *, today: date | None = None) -> tuple[str, str]:
    """A standalone reading and a search query for a message that leaned on its topic's subject.

    "Look at the latest and predict for nxt year" + "GDP growth forecast for India in 2026" ->
    ("Look at the latest and predict for 2027, about the GDP growth forecast for India in 2027",
     "latest GDP growth forecast for India in 2027 prediction").
    """
    message = resolve_relative_years(expand(text), today).strip()
    focus = subject_phrase(subject)
    # A language follow-up replaces the target, preserving the quoted source.
    # Appending the old topic made Hindi follow-ups request Arabic again too.
    translation = re.fullmatch(r"(?is)(translate\s+.+\s+(?:into|to|in)\s+)([a-z ]{2,25})[?.!]*", focus)
    language_followup = re.fullmatch(
        r"(?i)(?:(?:and|also|same)\s+)?in\s+([a-z ]{2,25})[?.!]*|(?:aur\s+)?([a-z ]{2,25})\s+mein[?.!]*", message)
    if translation and language_followup:
        from app.languages import language_code
        target = (language_followup[1] or language_followup[2]).strip()
        if language_code(translation[2].strip()) and language_code(target):
            reading = translation[1] + target.title()
            return reading, reading
    # Keep a unit-conversion follow-up a single question. Generic topic swapping
    # used to append "for five hours" to the old quantity, then the answer
    # checker mistook the mixed quantities for multiple unanswered topics.
    units = r"seconds?|minutes?|hours?|days?|weeks?"
    conversion = re.search(rf"(?i)(?:^|\b(?:how\s+)?many\s+)(?P<unit>{units})\s+(?:are\s+)?in\s+.+\b(?:{units})\b", focus)
    follow = re.fullmatch(rf"(?i)(?:(?:and|also|same)\s+)?(?:in|for)\s+(?P<amount>[\w. -]{{1,50}}\s+(?:{units}))[?.!]*", message)
    if conversion and follow:
        reading = f"How many {conversion['unit']} are in {follow['amount'].strip()}?"
        return reading, reading.rstrip("?")
    linked = bool(re.match(r"(?i)https?://\S+$|www\.\S+$", focus))
    years = _YEAR.findall(message)
    if years and not linked:
        focus = _YEAR.sub(years[-1], focus, count=1) if _YEAR.search(focus) else f"{focus} in {years[-1]}"
    swap = re.match(r"(?i)^\s*(?:(?:and|but|so|also|ok(?:ay)?)[,\s]+)?(?:what|how)\s+about\s+(?P<x>.+?)[\s?.!]*$"
                    r"|^\s*(?:and|same)\s+(?:for|in|with)\s+(?P<y>.+?)[\s?.!]*$", message)
    replacement = (swap.group("x") or swap.group("y")) if swap else ""
    if replacement and not _YEAR.fullmatch(replacement.strip()) and len(replacement.split()) <= 4:
        names = _entities(focus)
        if names:
            focus = re.sub(rf"\b{re.escape(names[-1])}\b", replacement.strip(), focus, count=1)
        elif replacement.lower() not in focus.lower():
            focus = f"{focus} for {replacement.strip()}"
    lead = "latest " if re.search(r"(?i)\b(?:latest|newest|recent|current|update|now)\b", message) \
        and not re.search(r"(?i)\blatest\b", focus) else ""
    tail = ""
    if re.search(r"(?i)\bpredict", message) and not re.search(r"(?i)\b(?:predict|forecast|projection|outlook)", focus):
        tail = " prediction"
    elif re.search(r"(?i)\bcompare|\bversus\b", message):
        tail = " comparison"
    # The message's own subject words ("inflation" in "how does inflation affect it?") stay in the search.
    extra = [word for word in own_subject_words(message)
             if word.lower() not in focus.lower() and word.lower() != replacement.strip().lower()
             and not _POINTER.fullmatch(word)][:4]
    query = " ".join(f"{lead}{focus} {' '.join(extra)}{tail}".split())
    if swap and replacement:
        reading = f"{focus}?" if not re.search(r"(?i)^(?:what|how|who|why|when|where|which)\b", focus) else focus
        reading = f"{message.rstrip(' ?.!')}: {reading}"
    else:
        # "about the GDP growth forecast", but "about Dune" and "about my thesis": a name or a possessive takes no "the".
        article = "" if linked or re.match(r"(?:[A-Z][a-z]|(?:my|his|her|their|our|your|the|a|an)\b)", focus) else "the "
        reading = (f"{message.rstrip(' ?.!')}, about {article}{focus}" if not message.lower().endswith(focus.lower())
                   else message)
    return " ".join(reading.split()), query


def same_reading(decision: TopicDecision | None) -> bool:
    return decision is None or not decision.anchored


_TOPICS_QUESTION = re.compile(
    r"(?i)^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:so\s+|ok(?:ay)?\s+)?(?:"
    r"what\s+(?:topics|subjects|things)\s+(?:have|did)\s+we\s+(?:discuss(?:ed)?|talk(?:ed)?\s+about|cover(?:ed)?)"
    r"|what\s+(?:were|are|have)\s+we\s+(?:been\s+)?(?:talking|chatting)\s+about"
    r"|(?:list|show)(?:\s+me)?\s+(?:our|the|my|all)?\s*(?:conversation\s+)?(?:topics|threads)"
    r"|(?:which|what)\s+topic\s+(?:is\s+this|are\s+we\s+(?:on|in))"
    r"|how\s+(?:did|do)\s+you\s+(?:split|separate|group)\s+(?:our|the|this)\s+(?:conversation|chat|topics))\b")


def topics_request(text: str) -> bool:
    return bool(_TOPICS_QUESTION.match(" ".join(str(text or "").split())))


def direct_topics_plan(text: str, names: Any) -> list[dict[str, Any]] | None:
    if not topics_request(text) or "conversation_topics" not in set(names):
        return None
    return [{"description": "Read the conversation's topics from HAYAT's own topic record.",
             "tool": "conversation_topics", "arguments": {"action": "list"}, "expected": {"type": "tool_success"},
             "max_retries": 0}]


def register_topic_tools(registry: Any, topics: ConversationTopics, session: Any) -> None:
    """``conversation_topics``: list, inspect, separate, join, merge or reactivate topics (local records only)."""
    def run(action: str = "list", topic_id: str = "", message_id: int = 0, into: str = "") -> dict[str, Any]:
        session_id = str(getattr(session(), "session_id", "") or "")
        if action == "list":
            return topics.report(session_id or None)
        if action == "messages":
            return {"topic_id": topic_id, "messages": topics.messages(topic_id)}
        if action == "separate":
            return topics.separate(int(message_id))
        if action == "same_topic":
            return topics.same_topic(int(message_id))
        if action == "merge":
            return topics.merge(topic_id, into)
        if action == "reactivate":
            return topics.reactivate(session_id, topic_id)
        if action == "stats":
            return topics.stats()
        raise ValueError("action must be list, messages, separate, same_topic, merge, reactivate or stats")

    registry.register(
        "conversation_topics",
        "The conversation's topics as HAYAT tracked them: each message's topic and how it related to the one before "
        "(continued, new topic, back to an earlier one, correction, about someone else), the standalone reading of "
        "follow-ups, and controls to separate a message into its own topic, join it to the previous one, merge two "
        "topics or make an earlier topic current again. Local records only.",
        {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["list", "messages", "separate", "same_topic", "merge", "reactivate", "stats"]},
            "topic_id": {"type": "string"}, "message_id": {"type": "integer"}, "into": {"type": "string"}},
         "additionalProperties": False},
        "low", "system_read", run)


def iter_relations() -> Iterable[str]:
    return iter(RELATIONS)
