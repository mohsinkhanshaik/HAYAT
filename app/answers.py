"""When an answer is finished, and what to do when it is not.

HAYAT had no idea what "finished" meant. It sent a request, took whatever came
back, and displayed it. If the model stopped because it ran out of room, that
was indistinguishable from stopping because it had said everything. If Mohsin
asked about three things and got one, nothing noticed. If he asked for detail
and got a dictionary definition, that was an answer too.

This is the missing contract. Before generating, it works out how much depth
was asked for and which topics were named. Afterwards it checks the reply
against both, and when the reply falls short it says exactly how -- which is
what makes automatic continuation possible, because "keep going" is useless
without knowing what is still missing.

Three failures are distinguished, because they need different repairs:

  truncated    the model hit a limit mid-sentence      -> continue from here
  incomplete   topics were named and never addressed   -> ask for those topics
  shallow      detail was asked for and not given      -> ask again, deeper

The rule underneath all of it: nothing is shown to Mohsin as a finished answer
until every part he asked about has actually been addressed, or HAYAT has said
plainly which parts it could not do.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from app.repetition import loop_start, spiral_start, without_runaway


class Depth(IntEnum):
    """How much answer was asked for. Ordered, so comparisons mean something."""

    QUICK = 1       # a fact, a yes, a number
    NORMAL = 2      # ordinary conversation
    DETAILED = 3    # "explain", "in detail", "with examples"
    DEEP = 4        # "thoroughly", "everything about", "deep dive"
    RESEARCH = 5    # needs sources, not recall

    @property
    def label(self) -> str:
        return self.name.lower()


#: Phrases that ask for more than a sentence. Ordered most specific first so
#: "explain in detail" reads as DETAILED rather than stopping at "explain".
_DEPTH_MARKERS: tuple[tuple[Depth, re.Pattern[str]], ...] = (
    (Depth.RESEARCH, re.compile(
        r"(?i)\b(?:research|look (?:it |this )?up|search (?:the )?(?:web|internet|online)|"
        r"find sources?|cite|citations?|latest|current|up to date|as of (?:today|now)|"
        r"what'?s new|recent(?:ly)?|news)\b")),
    (Depth.DEEP, re.compile(
        r"(?i)\b(?:deep ?dive|thoroughly|exhaustive|comprehensive|everything (?:about|on)|"
        r"in depth|full(?:y)? (?:explain|understand)|complete(?:ly)? (?:explain|cover)|"
        r"from scratch|first principles|master)\b")),
    (Depth.DETAILED, re.compile(
        r"(?i)\b(?:in detail|detailed|explain|elaborate|walk me through|step by step|"
        r"with examples?|how does|how do|why does|why do|compare|difference between|"
        r"break (?:it|this) down|teach me|help me understand)\b")),
    # Checked last, so anything that also asks for depth has already matched
    # above. "what is X" on its own is a definition request; "explain what X
    # is in detail" is not, and reaches DETAILED before it gets here.
    (Depth.QUICK, re.compile(
        r"(?i)^\s*(?:what(?:'s| is|'re| are) |who (?:is|was|are) |when (?:is|was|did) |"
        r"where (?:is|was) |how (?:many|much|long|old|far) |is (?:it|there) |"
        r"are there |does it |can it |do i |should i |"
        r"yes or no|quick(?:ly)?|briefly|in (?:one|a) (?:word|line|sentence)|tl;?dr)\b")),
)

#: An answer this short to a request for detail is a dictionary entry, not an
#: explanation. Measured in words because sentences vary too much. Halved on 2026-12-28: today's brain ends an answer when it is whole, and
#: each second call for a longer one took 10 to 25 seconds.
_DICTIONARY_WORDS = {
    Depth.QUICK: 0,        # brevity is the point
    Depth.NORMAL: 0,       # no floor; a short answer can be a whole answer
    Depth.DETAILED: 45,
    Depth.DEEP: 110,
    Depth.RESEARCH: 60,
}

# Reasoning effort and answer length are separate choices. A careful answer
# can still be a single number or three lines of working.
_BRIEF_OUTPUT = re.compile(
    r"(?i)\b(?:briefly|keep (?:it|this|the answer) (?:short|brief)|"
    r"(?:short|brief|concise) (?:answer|response|working|calculation|explanation)(?!\s+(?:question|type|format|section))|"
    r"(?:only|just) (?:the )?answer|in (?:one|a) (?:word|line|sentence)|tl;?dr|"
    r"(?:with|in|using) (?:exactly |just |only )?(?:one|a single) (?:word|line|sentence)|"
    r"answer (?:with )?(?:yes or no|yes/no)|"
    # "Answer in under 10 words" got 191 words.
    r"(?:in|under|in under|less than|fewer than|at most|no more than|within|max(?:imum)?)\s+\d{1,3}\s+words?|"
    # 2026-11-07: "In one short sentence: what is the capital of Japan?" was graded a deep question and sent back
    # twice as "7 words for a deep answer"; a describing word or a small count must not hide the request.
    r"(?:in|with|using)\s+(?:exactly\s+|just\s+|only\s+)?(?:one|a|two|three|a\s+few|a\s+couple\s+of|a\s+single)\s+"
    r"(?:(?:short|brief|quick|simple|plain|clear|single)\s+)(?:word|line|sentence)s?|"
    # The format asked for, not a subject ("how a one-line shell script works", "what is a short answer question").
    r"(?:one|single)[-\s]line\s+(?:answer|reply|summary|response|explanation)|one[-\s]liner(?!\s+(?:script|command|program|code))|"
    r"(?:give\s+(?:me\s+)?|want\s+|need\s+|just\s+|in\s+|as\s+|with\s+)(?:a\s+)?(?:quick|short|brief)\s+(?:answer|reply|summary)"
    r"(?!\s+(?:question|type|format|section)))\b")

# A separate sentence is a constraint too: "Who are you? One sentence."
# Anchor it to a sentence boundary so prose about one sentence stays a topic.
_BRIEF_UNIT = re.compile(
    r"(?i)(?:^|[.!?;:]\s*)(?:exactly |just |only )?(?:one|a single) "
    r"(word|line|sentence)(?: only)?[.!]?\s*$")


def brief_output_unit(text: str) -> str | None:
    value = " ".join(str(text or "").split())
    match = re.search(r"(?i)\b(?:in|with|using) (?:exactly |just |only )?"
                      r"(?:a single|one|a) (?:(?:short|brief|quick|simple|plain|clear) )?(word|line|sentence)\b", value) \
        or _BRIEF_UNIT.search(value)
    return match.group(1).lower() if match else None

#: Endings that mean the model stopped rather than finished. A reply ending in
#: a comma or a half-written list item was cut off, whatever the API said.
_UNFINISHED_TAIL = re.compile(r"[,;:\-–—]\s*$|\b(?:and|or|but|the|a|an|to|of|for|with|is|are)\s*$",
                              re.IGNORECASE)
#: A list item ("- ...", "3. ...") or a labelled line ("Urdu: ...") as the last line of a reply.
_LISTED_LINE = re.compile(r"^(?:[-*•]\s+|\d{1,3}[.)]\s+|[^\s:]{1,20}(?:\s[^\s:]{1,20}){0,2}:\s+\S)")

#: Ollama and llama.cpp both report why generation stopped. "length" means the
#: budget ran out; anything else means the model chose to stop.
_TRUNCATION_REASONS = frozenset({"length", "max_tokens", "max_length"})


@dataclass
class Completeness:
    """What is wrong with an answer, or nothing."""

    complete: bool
    depth: Depth
    covered: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    truncated: bool = False
    too_shallow: bool = False
    artifact_issue: str = ""
    word_count: int = 0
    reasons: list[str] = field(default_factory=list)
    #: He asked for the reply to end "Answer: ...", and no such line is in it.
    answer_line_missing: bool = False

    @property
    def needs_continuation(self) -> bool:
        return bool(self.truncated or self.missing or self.too_shallow or self.artifact_issue
                    or self.answer_line_missing)

    def to_dict(self) -> dict[str, Any]:
        return {
            "complete": self.complete, "depth": self.depth.label,
            "covered": list(self.covered), "missing": list(self.missing),
            "truncated": self.truncated, "too_shallow": self.too_shallow,
            "artifact_issue": self.artifact_issue,
            "word_count": self.word_count, "reasons": list(self.reasons),
        }

    def describe(self) -> str:
        if self.complete:
            return f"complete ({self.depth.label}, {self.word_count} words)"
        return f"incomplete ({self.depth.label}): " + "; ".join(self.reasons)


#: A short message that asks for nothing to be explained. Questions and
#: requests ("what is recursion", "explain ...", "write ...") are not small talk
#: however short they are.
_SUBSTANTIVE_START = re.compile(
    r"(?i)^(?:please\s+|can you\s+|could you\s+)?(?:what|why|which|when|where|who|whose|explain|describe|compare|"
    r"define|teach|show|list|write|create|make|build|give|find|summari[sz]e|translate|calculate|solve|fix|"
    r"how\s+(?:do|does|did|to|can|could|should|would|much|many|long|far|old)|tell me about|tell me how|is|are|does|do|can)\b"
)


#: Small talk is about the two people talking, not about a subject.
_ABOUT_US = re.compile(
    r"(?i)\b(?:i|i'?m|im|me|my|mine|you|you'?re|ur|your|yours|we|us|hayat|hi|hey|hello|yo|sup|lol|lmao|haha+|hehe|"
    r"joke|jokes|funny|tired|bored|sleepy|happy|sad|weekend|morning|night|day)\b"
)
#: ...unless it describes a problem, which deserves a real answer.
_PROBLEM = re.compile(
    r"(?i)\b(?:slow|error|errors|broken|crash(?:es|ed|ing)?|bug|bugs|issue|problem|fail(?:s|ed|ing)?|"
    r"not working|doesn'?t work|won'?t|can'?t|help|stuck|virus|hacked|lost|pain|sick|hurt)\b"
)


#: A bare acknowledgement. In always-on Deep mode "ok great" was graded as a
#: deep question, then sent back twice for "never addressed: ok great".
_ACKNOWLEDGEMENT = re.compile(
    r"(?i)^(?:(?:ok|okay|k|great|nice|cool|good|fine|perfect|awesome|alright|all right|sure|thanks|thank you|"
    r"thx|ty|got it|understood|sounds good|makes sense|noted|right|yes|yeah|yep|wow|amazing|excellent|"
    r"brilliant|lovely|done|so|and|that's|that is|very|really|super)[\s,.!]*){1,6}$")


def is_acknowledgement(text: str) -> bool:
    """Only thanks or an OK: "thanks, lovely", "ok great"."""
    return bool(_ACKNOWLEDGEMENT.match(" ".join(str(text or "").split())))


#: "Hey, how is it going?", "what's up?", "how are things?": nothing named that could be looked up ("how is it going with the peace talks?" names it).
_HOW_IT_GOES = re.compile(
    r"(?i)^\W*(?:(?:hey|hi|hiya|hello|yo|good\s+(?:morning|afternoon|evening)|long\s+time\s+no\s+see|so|well|and|hayat|there|mate|buddy|man|bro|dude|friend)[\s,.!]+)*"
    r"(?:how(?:['\u2019]?s|\s+is|\s+are|\s+was|\s+have|\s+has)?\s+(?:it|things?|life|everything|all|business|work|stuff|you|u|ya|(?:your|the)\s+(?:day|night|week|weekend|morning|evening))"
    r"(?:\s+(?:all|been|going|doing|feeling|treating\s+you|so\s+far|today|tonight|lately|these\s+days|on\s+your\s+(?:end|side)|with\s+you|right\s+now|now|hayat|there|then|mate|man|bro|buddy|my\s+friend))*"
    r"|what(?:['\u2019]?s|\s+is)\s+(?:up|new|good|happening|going\s+on|cooking)(?:\s+(?:with\s+(?:you|u)|today|tonight|hayat|there|man|bro|dude|buddy|mate))*"
    r"|(?:is\s+)?everything\s+(?:ok(?:ay)?|good|al\s?right|fine)(?:\s+with\s+you)?|(?:are\s+)?(?:you|u)\s+(?:ok(?:ay)?|good|al\s?right|there))\W*$")


def asks_how_it_goes(text: str) -> bool:
    """Whether a message only asks how somebody is or how things are, as one does to begin a talk."""
    return _HOW_IT_GOES.match(" ".join(str(text or "").split())) is not None


def is_small_talk(text: str) -> bool:
    """A few words of conversation about us, not a question, a request or a problem."""
    value = " ".join(str(text or "").split())
    if asks_how_it_goes(value):
        return True
    words = value.split()
    if not words or len(words) > 6 or _SUBSTANTIVE_START.match(value):
        return False
    if any(pattern.search(value) for _depth, pattern in _DEPTH_MARKERS) or _PROBLEM.search(value):
        return False
    return bool(_ABOUT_US.search(value))


def brief_output_requested(text: str) -> bool:
    """Explicit output brevity, independent of the selected reasoning mode."""
    from app.response_constraints import sentence_constraint, word_constraint
    return bool(_BRIEF_OUTPUT.search(" ".join(str(text or "").split())) or brief_output_unit(text)
                or word_constraint(text) is not None or sentence_constraint(text) is not None)


#: An instruction to do something, not a request to explain: "book it for tomorrow", "set a reminder", "open notepad".
_SHORT_COMMAND = re.compile(
    r"(?i)^\s*(?:please\s+|ok(?:ay)?\s+|now\s+|then\s+)?(?:book|set|remind|add|remove|delete|cancel|schedule|call|send|open|close|"
    r"start|stop|play|pause|resume|turn|mute|unmute|save|move|copy|rename|run|mark|hide|undo|redo|skip|retry|try|do|use|pick|"
    r"choose|go|confirm|approve|forget|clear|reset|restart|install|uninstall|download|print|share|post|submit|read|check|"
    # "work hARDER" (live 2026-10-24) got a deep word floor and an essay on what working harder means.
    r"work|keep|push|continue|proceed|finish|complete|carry|hurry|speed|focus)\b(?!.*\b(?:explain|why|how)\b)")


#: "How do I spell her name?" reads like "how do I ...", which asks for detail. It wants the letters: the right answer
#: was sent back as "3 words for a detailed answer" and returned with a made-up history of the name (red-team M21,
#: 2026-12-09).
_SPELLING_ASKED = re.compile(r"(?i)^\W*(?:(?:and|so|ok(?:ay)?|wait)[,\s]+)?how\s+(?:do|does|did|would|should|is|are|was)\s+"
                             r"(?:[\w'’-]+\s+){0,6}?(?:spell|spelled|spelt|pronounce|pronounced)\b(?!\s+out\b)")


#: "How do I say good morning in Swahili?": the phrase and what it means, not 400 words about greetings (live, 2026-12-24: 20 s).
_PHRASE_ASKED = re.compile(r"(?i)^\W*(?:(?:and|so|ok(?:ay)?|hey|hi)[,\s]+)*(?:how\s+(?:do|would|can|should)\s+(?:i|you|we|they|people)\s+(?:say|write|greet|thank|ask\s+for)\b.{1,80}\bin\s+(?!(?:an?|the|my|our|his|her|this|that|one|front|person|public|writing|time)\b)[a-z]+(?:\s+[a-z]+)?|what(?:['’]?s|\s+is)\s+(?:the\s+)?(?:[a-z]+\s+)?(?:word|phrase|name)\s+for\b.{1,60})\W*$")


def detect_depth(text: str, modes: set[str] | None = None) -> Depth:
    """How much of an answer was asked for.

    Modes set the default depth; an explicit brevity request overrides length,
    without changing the model's reasoning mode or evidence requirements.
    """
    modes = modes or set()
    value = " ".join(str(text or "").split())
    if brief_output_requested(value):
        return Depth.QUICK
    from app.asked_length import wanted

    if wanted(value) is not None:
        return Depth.NORMAL                     # its length is said, and held to (app/asked_length.py)
    if _EXACT_FORMAT.search(value) and not any(
            pattern.search(value) for depth, pattern in _DEPTH_MARKERS if depth in {Depth.DEEP, Depth.DETAILED}):
        # An exact format (JSON, "exactly three", "nothing else") is judged by
        # its format, never by a word count -- unless detail was asked for too.
        return Depth.QUICK
    # An acknowledgement is answered briefly, but it is not small talk: the
    # situation model still counts "ok great" as a follow-up of the last subject.
    if is_small_talk(value) or _ACKNOWLEDGEMENT.fullmatch(value):
        # God mode (DEEP + ADVERSARIAL) applied a 220-word floor to "i'm tired
        # today", and the brain was sent back to give "the full deep answer:
        # how it works, why, and a concrete example" -- 30 seconds for a reply
        # that should take three.
        return Depth.NORMAL
    if (_SPELLING_ASKED.search(value) or _PHRASE_ASKED.search(value)) and not re.search(r"(?i)\b(?:why|explain|in detail)\b", value):
        return Depth.NORMAL
    if modes & {"RESEARCH"}:
        return Depth.RESEARCH
    if modes & {"DEEP", "ADVERSARIAL", "TEACH", "MENTOR"}:
        # Deep mode sets how carefully HAYAT reasons, not a length for every
        # answer: a one-answer lookup keeps its natural length.
        explicit = next((depth for depth, pattern in _DEPTH_MARKERS
                         if depth in {Depth.DEEP, Depth.DETAILED} and pattern.search(value)), None)
        if explicit is None:
            from app.intent.normalize import normalized_text

            # Judged on the spelling-corrected words too: "waht is teh capitl" is still a lookup.
            if any(_is_lookup(form) or _FEELING.search(form) for form in (value, normalized_text(value))):
                return Depth.NORMAL
            # A short command is answered briefly in any mode. "Book it for tomorrow." got a deep word floor, and the
            # continuation pass padded the reply with paragraphs about the previous subject (2026-10-13 hard-chat check).
            if _SHORT_COMMAND.match(value) and len(value.split()) <= 10:
                return Depth.NORMAL
        return Depth.DEEP

    if not value:
        return Depth.NORMAL
    for depth, pattern in _DEPTH_MARKERS:
        if pattern.search(value):
            return depth

    # FAST is checked only after the words have had their say. It is a routing
    # decision made for speed, not Mohsin asking for one line -- and treating
    # it as one graded "explain me in detail about taxation and tax evasion
    # and tax return" as a quick question, which is precisely backwards.
    if modes & {"FAST"}:
        return Depth.QUICK
    # A long question is asking for a long answer even without saying so.
    if len(value.split()) >= 30:
        return Depth.DETAILED
    return Depth.NORMAL


_EXACT_FORMAT = re.compile(
    r"(?i)\b(?:json|yaml|xml|csv|markdown table|as a table|numbered list|bullet(?:ed)? list|yes or no|yes/no|"
    r"nothing else|only (?:the|a|an|one)\b|return only|answer only|exactly (?:one|two|three|four|five|\d+))\b")
#: "Answer in one word: what colour do you get by mixing blue and yellow?" split on "and", and a right "Green" ended
#: "I could not properly cover: ... mixing blue, yellow" (unfamiliar set dev-f2, 2026-12-19). A one-word answer is the
#: whole answer; there is nothing else in it to cover. (How deeply to think about it is decided elsewhere.)
_ONE_WORD = re.compile(r"(?i)\b(?:in\s+)?(?:one|a\s+single)[- ]word\b")
#: How to answer, not what to answer. "Be honest, you're just ChatGPT, aren't you?" split at the comma made "Be honest"
#: a topic the reply never named, and a correct answer ended "I could not properly cover: Be honest…" (2026-10-13).
_FORMAT_DIRECTIVE_START = re.compile(
    r"(?i)^\s*(?:(?:(?:please\s+)?(?:answer|reply|respond|explain(?:\s+it)?|say\s+it)\s+)?in (?:one|a|two|three|a single) "
    r"(?:word|line|sentence|paragraph)s?|briefly|quickly|in short|"
    r"tl;?dr|(?:be|please be) (?:honest|real|straight|frank|brief|serious)(?: with me)?|honestly|seriously|frankly|"
    r"(?:just )?between (?:us|you and me)|tell me the truth|quick question|real talk|no offen[cs]e(?: but)?)\s*[,:-]?\s*")
_FORMAT_DIRECTIVE_END = re.compile(
    r"(?i)[\s,.;:-]*(?:keep it (?:short|brief)|in (?:one|a|two|three|a single) (?:word|line|sentence|paragraph)s?|"
    r"briefly|in short|"
    # "Check the free disk space and tell me the number": how to answer, not a second topic (live, 2026-11-12: a
    # correct "3.15 TB" ended "I could not properly cover: tell me the number").
    r"(?:and\s+)?(?:just\s+)?(?:tell|give|show)\s+me\s+(?:the|that|just\s+the)\s+(?:number|answer|result|figure|amount|"
    r"total|value)s?|"
    # "Show your working briefly, then give the final answer on the last line as 'Answer: <answer>'": how to lay the
    # answer out. Read as a topic, a correct "12/35" ended "I could not properly cover: ..." quoting the whole question
    # (benchmark, 2026-11-21).
    r"(?:show|give|explain)\s+(?:your|the)\s+(?:working|work|reasoning|steps)(?:\s+(?:briefly|first))?[\s,;]*"
    r"(?:(?:and|then)\s+)?(?:(?:give|put|write|state)\s+(?:the\s+|your\s+)?(?:final\s+)?answer(?:\s+on\s+(?:the|a)\s+"
    r"(?:last|final|separate|own)\s+line)?(?:\s+as\s+['\"“‘][^'\"”’]*['\"”’])?)?|"
    r"(?:then\s+)?(?:give|put|write|state)\s+(?:the\s+|your\s+)?final\s+answer(?:\s+on\s+(?:the|a)\s+(?:last|final|"
    r"separate|own)\s+line)?(?:\s+as\s+['\"“‘][^'\"”’]*['\"”’])?)[\s.!?]*$")
#: One-answer lookups. Deep mode still reasons carefully about them, but the
#: answer is a fact, a name, a number or a translation, not an essay: "Which
#: country does she live in?" came back as "Canada" plus 296 padded words.
_LOOKUP = re.compile(
    # "And roughly how many people live there?" got three padded paragraphs for one number (live chat, 2026-11-11):
    # a hedge before the question word does not make it an essay question.
    r"(?i)^\s*(?:(?:and|so|ok(?:ay)?|also|then)[,\s]+)?(?:(?:roughly|about|approximately|around|exactly|just|"
    r"so)\s+)?(?:"
    # "What currency will I need?", "What language do people speak there?", "What colour is a banana?"
    r"what\s+(?!is\b|are\b|was\b|were\b|does\b|do\b|did\b|if\b|about\b|happens\b|causes\b|makes\b|would\b|should\b|"
    r"can\b|could\b|might\b)\w+\s+(?:is|are|was|were|do|does|did|will|would|should|can)\b|"
    # Plain tasks with a definite output.
    r"(?:please\s+)?(?:sort|order|list|count|extract|calculate|compute|spell|rewrite|rephrase|give me (?:exactly\s+)?\d+)\b|"
    r"(?:please\s+)?give\s+(?:me\s+)?(?:one|a single)\s+(?:word|sentence|line)\b|"
    # Creative pieces have their own natural length: a haiku is three lines, not 220 words.
    r"(?:please\s+)?(?:write|compose|tell|give|make\s+up)\s+(?:me\s+)?(?:a|an|one|some)?\s*(?:\w+\s+)?"
    r"(?:haiku|poem|limerick|sonnet|joke|riddle|story|song|tagline|slogan|toast|tongue\s+twister)s?\b"
    r")|^\s*(?:(?:and|so|ok(?:ay)?|also|then)[,\s]+)?(?:(?:roughly|about|approximately|around|exactly|just)\s+)?"
    r"(?:which\b|how (?:many|much|long|old|far|tall|big|fast)\b|translate\b|convert\b|"
    r"name (?:one|a|an|two|three|the)\b|what (?:day|date|time|year|month)\b|what does .{1,60} mean\b|"
    r"who (?:is|was) the\b|when (?:is|was|did)\b|where (?:is|was|does|do)\b|did you\b|have you\b|"
    r"is (?:it|there|this)\b|are (?:there|you)\b|can you\b|do you\b|did i\b|what did i\b|where did i\b|"
    r"what(?:'s|’s| is| are) the (?:population|currency|name|height|length|distance|price|cost|"
    r"value|answer|result|date|time|area|speed|weight|age|size|language|symbol|formula for)\b|"
    r"what(?:'s|’s| is| was| were) (?:the |my |our )?(?:first|second|third|fourth|fifth|last|next|previous|\d+(?:st|nd|rd|th)) "
    r"(?:item|word|name|number|entry|meeting|event|appointment|step|line|sentence)\b|"
    # "What is the capital/author/CEO of Y" -- any relation except an abstract one.
    r"what(?:'s|’s| is| are) the (?!meaning\b|purpose\b|point\b|nature\b|role\b|importance\b|history\b|"
    r"significance\b|future\b|cause\b|origin\b|difference\b|best\b|right\b)\w+ (?:of|for|in)\b)")
#: Sharing a feeling is conversation. "I'm feeling stressed about my exam
#: tomorrow" in Deep mode came back as 392 padded words about cortisol.
_FEELING = re.compile(
    r"(?i)^\s*(?:i(?:'m|’m| am)|i feel|i(?:'ve|’ve| have) been|feeling)\s+(?:so\s+|really\s+|very\s+|a bit\s+|kind of\s+)?"
    r"(?:feeling\s+)?(?:stressed|anxious|worried|nervous|sad|down|tired|exhausted|overwhelmed|happy|excited|"
    r"lonely|angry|upset|frustrated|bored|scared|afraid|great|good|bad|sick|unwell|burnt out|burned out)\b")


_LANGUAGE_PREFIX = re.compile(
    r"(?i)^\s*(?:please\s+)?(?:(?:reply|answer|respond|write)\s+(?:only\s+)?in|in)\s+[a-z]+\s*[:,;\-–—]\s*")
_CORRECTION_START = re.compile(r"(?i)^\s*(?:no[,.!\s]+|nope[,.!\s]+|not that[,.!\s]+|wrong[,.!\s]+)?"
                               r"(?:i meant|i mean|i said|actually[,\s]|sorry[,\s]+i meant)")
_WORDED_ARITHMETIC = re.compile(
    r"(?i)\b(?:plus|minus|times|multiplied by|divided by|percent of|% of|square root of|squared|cubed)\b")


#: Telling HAYAT something rather than asking: "Here is my shopping list: eggs,
#: milk…" was graded as a deep question whose "topics" the reply never named.
_STATEMENT = re.compile(
    r"(?i)^\s*(?:ok(?:ay)?[,\s]+|so[,\s]+|fyi[,:\s]+|for context[,:\s]+|note that\s+|just so you know[,\s]+)?"
    r"(?:here(?:'s|’s| is| are)\b|this is my\b|these are my\b|i(?:'m|’m| am| have|'ve|’ve| had| was| will|'ll|’ll)\b|"
    r"my\s+\w+|we(?:'re|’re| are| have|'ve|’ve| will)\b|our\s+\w+)")
#: Editing something already in the conversation is a task, not a topic to explain.
_EDIT_COMMAND = re.compile(
    r"(?i)^\s*(?:please\s+|now\s+|ok(?:ay)?[,\s]+)?(?:remove|add|delete|replace|change|update|move|swap|rename|"
    r"cancel|insert|drop|put|take\s+out|cross\s+off)\b")


def is_statement(text: str) -> bool:
    """The owner sharing information (no question asked)."""
    value = " ".join(str(text or "").split())
    # A problem ("my laptop is slow") deserves a real answer, not an acknowledgement.
    return bool(value) and "?" not in value and bool(_STATEMENT.match(value)) and not _PROBLEM.search(value)


def _without_language_prefix(text: str) -> str:
    """'Reply in Spanish: what is two plus two?' is judged as 'what is two plus two?'."""
    return _LANGUAGE_PREFIX.sub("", str(text or ""), count=1)


_RIDDLE = re.compile(
    r"(?i)^\s*(?:what|who)\s+(?:has|have|gets|goes|comes|can|runs|travels|is\s+(?:always|full|so))\b"
    r"[^?]{0,80}?\b(?:but|the\s+more|yet|without|never)\b|\bwhat\s+am\s+i\s*\??\s*$")


def _is_lookup(text: str) -> bool:
    value = " ".join(_without_language_prefix(str(text or "")).split())
    if re.search(r"(?i)\b(?:why|explain\w*|reasons?|pros and cons|trade-?offs?)\b", value):
        return False  # "Which is better, and why?" asks for reasoning, not a lookup
    if _CORRECTION_START.search(value) and len(value.split()) <= 20:
        return True  # "No, I meant a secondary colour" re-asks the same short question
    if is_statement(value) or (_EDIT_COMMAND.match(value) and len(value.split()) <= 30):
        return True  # sharing a fact, or "Remove milk and add rice", has no essay to write
    if re.search(r"(?i)^\s*what(?:'s|’s| is| are| was| were)\s+my\b", value) or (
            _WORDED_ARITHMETIC.search(value) and len(value.split()) <= 15):
        return True
    if _LOOKUP.search(value):
        return True
    # A couplet, a caption or a birthday message is as long as such a thing is.
    from app.intent.writing import short_piece

    if short_piece(value):
        return True
    # A riddle has a one-line answer. "What has keys but can't open locks?" got a deep word floor in DEEP mode,
    # and the continuation answered it a second time (live, 2026-10-24).
    if _RIDDLE.search(value) or (re.search(r"\d\s*[-+*/x×÷^]\s*\d", value) and len(value.split()) <= 12):
        return True
    # A supplied fact followed by a bounded question is still one lookup.
    # Do not demand that the answer repeat the update as a separate topic.
    update, separator, question = value.rpartition(". ")
    if separator and len(update.split()) <= 20 and not re.search(r"[.!?]", update) and \
            re.match(r"(?i)^(?:the|this|that|my|our)\b", update) and _LOOKUP.search(question):
        return True
    # A word problem: two or more numbers and a question. The answer is a number with short working.
    return len(re.findall(r"\d+(?:\.\d+)?", value)) >= 2 and value.rstrip().endswith("?")


#: "Jan Kodeš, the tennis player", "Java, not the language".
_WHICH_ONE = re.compile(r"(?:not\s+)?(?:the|an?)\s+[a-z]")


def required_topics(text: str) -> list[str]:
    """The distinct things this request asks about.

    Reuses the research decomposer, so a question is split the same way
    whether it is answered from memory or from the web. One place to be
    right about what "and" means.
    """
    from app.intent.live_web import is_self_contained_calculation

    # The research decomposer splits word problems into narrative fragments.
    # Their calculation need not repeat nouns like "jacket" or "shop".
    # Completeness here checks termination; it does not verify the arithmetic.
    if is_self_contained_calculation(text):
        return []
    # "How do you say 'the parcel has arrived' in Arabic?" is answered in Arabic: the right phrase ended "I could not properly cover: How do you say ..." (live, 2026-12-29).
    if _PHRASE_ASKED.match(" ".join(str(text or "").split())) or re.match(r"(?i)^\W*(?:(?:please|can\s+you|could\s+you)\s+)*translate\b", str(text or "")):
        return []
    # Talk is not a list of deliverables. "nah I'm not actually quitting, just annoyed" was split into topics, the reply
    # was sent back twice for "never addressed: nah I'm not ..." and ended "I could not properly cover: ...", and "but
    # finally weekend hai" came back as the same reply three times (live, 2026-11-12). A statement, or a short
    # conversational turn, has nothing to cover; only an actual question or request does.
    from app.reply_speed import REFLEX, pace

    value = " ".join(str(text or "").split())
    asks = "?" in value or re.match(
        r"(?i)^\s*(?:(?:so|and|but|ok(?:ay)?|also|then|please)[,\s]+)*(?:what|which|who|whom|whose|when|where|why|how|is|"
        r"are|was|were|do|does|did|can|could|would|should|will|tell|explain|describe|list|give|show|write|compare|find|"
        r"make|create|help|summari[sz]e|translate|plan)\b", value)
    two_part = re.search(r"(?i)\b(?:and|also|then)\s+(?:why|how|what|when|where|who|which)\b|\?.+\?", value)
    # A request ("give a short explanation of taxation and tax evasion and tax returns") always lists what it wants.
    request = re.match(r"(?i)^\s*(?:(?:so|and|but|ok(?:ay)?|also|then|please)[,\s]+)*(?:tell|explain|describe|list|"
                       r"give|show|write|compare|find|make|create|summari[sz]e|translate|plan|outline)\b", value)
    if not asks or (pace(value) == REFLEX and not two_part and not request):
        return []
    # An exact output format is the whole contract. "Return only a JSON object
    # with keys name and age" split on "and" into two fake topics, and the
    # reply grew a second JSON object and "I could not properly cover".
    if _EXACT_FORMAT.search(str(text or "")) or _ONE_WORD.search(str(text or "")):
        return []
    from app.response_constraints import sentence_constraint
    if sentence_constraint(text) is not None and not re.search(
            r'(?i)\b(?:and|also|as well as)\s+(?:how|why|what|where|when|who|explain|describe)\b', text):
        # Narrative premises are not extra deliverables. A fixed sentence
        # contract is assessed as a complete answer, not keyword repetition.
        return []
    # "If all bloops are razzies and all razzies are lazzies, are all bloops
    # lazzies?" -- the premises are not topics; there is one question.
    if re.match(r"(?i)^\s*(?:so\s+|and\s+)?(?:if|suppose|assuming|given that)\b", str(text or "")):
        return []
    # A one-answer lookup has one thing to answer, however it is phrased:
    # "How many people are going on this trip, counting me?" split into two.
    if _is_lookup(_without_language_prefix(str(text or ""))):
        return []
    # "The difference between RAM and storage" is one question about a pair;
    # split on "and" it became "What is the difference between RAM" + "storage".
    if re.search(r"(?i)\b(?:difference|differences|compare|comparison|versus|vs\.?)\b", str(text or "")) and \
            len(str(text or "").split()) <= 25:
        return []
    # A problem that fixes the form of its answer ("... on the last line as 'Answer: x, y, z'") wants that line, which
    # `assess` checks for; its story ("A hospital compared two treatments") is not something to cover. Seven finished
    # answers were sent back for their story, and six came out twice in one reply (red-team dev set, 2026-12-09).
    if answer_line_asked(text):
        return []
    # "In one sentence, what is photosynthesis?" made "In one sentence" a topic
    # the answer never named, so a second sentence was demanded and appended.
    from app.asked_length import without_length

    text = _FORMAT_DIRECTIVE_START.sub("", without_length(str(text or "")))
    text = text[:-400] + _FORMAT_DIRECTIVE_END.sub("", text[-400:])                 # it stands at the end: over a long message the search took minutes
    # A message of a few words has no parts to split. Treating "yo" or "salam"
    # as a topic the reply had to name made a friendly reply "incomplete", and
    # the brain was sent back to explain the word: 30-70 seconds and a lecture
    # on "'Yo' is a phonetic shortening" in reply to a greeting.
    if len(str(text or "").split()) <= 5:
        return []
    text = _asking_sentences(text)
    try:
        from app.research.comprehension import decompose

        # "What is the output for [3, 9]?", "the revenue (quantity times price, summed)": what stands in brackets is one thing. Cut at its comma, "9]?" was a topic no reply could cover.
        parts = [part.translate(_INSIDE_BACK) for part in decompose(_BRACKETED.sub(lambda match: re.sub(r"(?i)\band\b", "\ue003", match.group(0)).translate(_INSIDE), text))]
    except Exception:
        return []
    # Drop fragments that carry no actual subject. A stream-of-consciousness
    # request -- "ALL PAPER WORKS AND ALL THINGS I NEED AND ETC EXPLAIN IN
    # DETAILED" -- splits on "and" into pieces like "etc explain in detailed",
    # which is emphasis, not a topic. Left in, the coverage check demands the
    # answer "cover" it, never can, and ends every reply with an awkward "I
    # could not properly cover: etc explain in detailed". A part earns its place
    # only if it names something past the filler.
    real = [part for part in parts if _has_subject(part) and not re.fullmatch(
        r'(?i)\s*in (?:a|the|this) (?:fictional|hypothetical|imaginary) [\w -]+', part.strip())]
    # A stated fact is the question's data, not a part of it to cover: "A train leaves at 05:25 and the journey takes
    # ..." made "A train leaves at 05:25" a topic, and eight correct word-problem answers ended "I could not properly
    # cover: A train leaves at 05:25" (benchmark, 2026-11-21). A clause with its own verb that neither asks nor
    # requests is data; a bare subject ("photosynthesis", "tax evasion") is still something asked for.
    real = [part for part in real if not _STATED_FACT.search(part) or _asks(part)]
    # "Anyway back to the dog, what should I call him?": the first half steers, it asks nothing. "To the nearest cent"
    # and "don't guess" say how to answer, not what.
    real = [part for part in real if _asks(part) or not (_STEERS.match(part) or _MANNER.match(part) or _TONE.match(part) or _HOW_TOLD.match(part))]
    # "Tell me about Jan Kodeš, the tennis player": the second half says which one is meant. An account that called him "a Wimbledon
    # champion" ended "I could not properly cover: the tennis player" (2026-12-22).
    real = [part for part in real if not (_WHICH_ONE.match(part) and re.search(
        rf"[A-Z][\w'’.-]*(?:\s+[\w'’.-]+){{0,5}},\s+{re.escape(part)}(?=[\s.?!]*$|,)", text))]
    # "Somebody who has not run for ten years and wants to manage five kilometres": the second half tells more of the person.
    real = [part for index, part in enumerate(real) if not index or "?" in part or not _MORE_OF_THEM.match(part)]
    # A piece of writing is one thing: in "a birthday message for my sister, funny but kind, with one joke" the rest says
    # how it should be, and no good message names it. Only a part that asks for something itself is a second one.
    from app.intent.writing import one_piece

    if len(real) > 1 and (one_piece(text) or _A_TEXT.match(text)):
        real = [part for index, part in enumerate(real)
                if not index or "?" in part or _ORDERS.match(part) or _WANTS.search(part) or _asks(part) and not _TELLS_MORE.match(part)]
    return real if len(real) > 1 else []


#: A text to be written, whatever kind: "Write a dialogue between a father and his daughter, who wants to give up her studies". What follows describes it; cut at the comma, "who wants to give
#: up her studies" was a topic, and an explanation of the dialogue was hung below it (29 December 2026). Programs have rules of their own.
_A_TEXT = re.compile(r"(?i)^\W*(?:(?:please|now|and|then|can\s+you|could\s+you|would\s+you|hayat|help\s+me(?:\s+to)?)[\s,]+)*(?:write|draft|compose|continue|finish|rewrite|reword)\b"
                     r"(?![^.?!\n]{0,40}\b(?:function|program|script|class|code|method|query|regex|module|test|macro|formula)s?\b)")
_TELLS_MORE = re.compile(r"(?i)^\s*(?:and\s+)?(?:who|whom|whose|which|where|when|while|why|how)\b[^?]*$")
_MORE_OF_THEM = re.compile(r"(?i)^\s*(?:and\s+|but\s+|or\s+)?(?:wants?|needs?|likes?|hates?|loves?|has|have|is|are|was|were|cannot|can['’]t|doesn['’]t|never|always)\s+(?!(?:it|there|this|that|they|he|she|you|i|we)\b)")
_BRACKETED = re.compile(r"\([^()\n]{0,200}\)|\[[^\[\]\n]{0,200}\]|`[^`\n]{1,200}`")
_INSIDE, _INSIDE_BACK = {ord(","): "\ue000", ord(";"): "\ue001", ord("?"): "\ue002"}, {0xE000: ",", 0xE001: ";", 0xE002: "?", 0xE003: "and"}


def _asks(part: str) -> bool:
    """Whether a part asks or requests something, after any lead-in: "Back to the trip: what was my budget"."""
    return "?" in part or any(_ASKS_OR_REQUESTS.match(clause) for clause in re.split(r"[:;,]\s*", part))


_STEERS = re.compile(r"(?i)^\s*(?:(?:ok(?:ay)?|so|well|and|but|anyway|anyways|right|alright|now)[,\s]+)*"
                     r"(?:(?:let'?s\s+)?(?:go|get|going|getting)\s+)?(?:back|returning)\s+to\s+[^?]*$")
#: "Give me a shopping list for pancakes, just the items with amounts": the second half says how to answer. Read as a
#: topic, a list that was exactly that ended "I could not properly cover: just the items with amounts" (2026-12-09).
_MANNER = re.compile(r"(?i)^\s*(?:and\s+|but\s+)?(?:(?:rounded\s+)?to\s+(?:the\s+nearest|one|two|three|\d+)\b.{0,30}|"
                     r"(?:just|only|simply|nothing\s+but)\s+(?!(?:tell|give|show|explain|describe|list|say|let|help|how|what|why)\b).*|"
                     r"(?:don'?t|do\s+not|no|without)\s+\w+(?:\s+\w+){0,3})$")
_TONE_WORD = (r"(?:short|brief|concise|long|detailed|simple|plain|light|practical|formal|informal|casual|polite|firm|friendly|"
              r"warm|kind|gentle|funny|witty|playful|serious|professional|honest|upbeat|cheerful|neutral|clear|catchy|cosy|cozy|"
              r"relaxed|personal|heartfelt|sincere|cheesy|corny|boring|dry|technical|basic|easy|quick|punchy|poetic|realistic)")
#: How it should sound or how long it should be: "light and practical", "not cheesy", "cosy tone", "two sentences".
_TONE = re.compile(
    rf"(?i)^\s*(?:and\s+|but\s+)?(?:(?:not|very|really|quite|fairly|pretty|too|more|less|a\s+(?:bit|little)|nothing\s+too|"
    rf"something|keep\s+it|make\s+it)\s+)*{_TONE_WORD}(?:(?:\s*,\s*|\s+and\s+|\s+but\s+|\s+yet\s+|\s+)(?:not\s+(?:too\s+)?)?{_TONE_WORD})*\s*[.!]?$"
    r"|^\s*(?:(?:in|with)\s+(?:a|an)\s+)?(?:[\w-]+\s+){0,3}(?:tone|style|voice)\s*[.!]?$"
    r"|^\s*(?:(?:about|around|roughly|at\s+most|max(?:imum)?|under|up\s+to|no\s+more\s+than)\s+)?(?:\d[\d,]*|one|two|three|four|five|"
    r"six|seven|eight|nine|ten|a\s+few)\s+(?:short\s+|long\s+)?(?:words?|sentences?|lines?|paragraphs?|pages?|bullets?|bullet\s+points?)"
    r"(?:\s+(?:max|long|at\s+most|each|only))?\s*[.!]?$")
_FEW = r"(?:\d[\d,]*|an?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|a\s+few|a\s+couple\s+of|some|half\s+an?)"
#: How something is to be told, for whom and with what: "in about 200 words", "in three short paragraphs", "in plain English", "for a school magazine", "like a good teacher", "with an example".
#: Such a part was taken for a topic no reply names. "Explain how a vaccine works, in about 200 words" was sent back twice, came out as three versions one below the other, 562 words, and
#: ended "I could not properly cover: in about 200 words" (29 December 2026).
_HOW_TOLD = re.compile(
    r"(?i)^\s*(?:and\s+|but\s+|all\s+)?(?:"
    rf"(?:(?:in|on|with|using)\s+)?(?:(?:about|around|roughly|approximately|at\s+least|at\s+most|max(?:imum)?(?:\s+of)?|minimum(?:\s+of)?|under|less\s+than|fewer\s+than|up\s+to|no\s+(?:more|less|fewer)\s+than|"
    rf"between|only|just|exactly)\s+)*{_FEW}(?:\s*(?:-|–|to|and|or)\s*{_FEW})?\s+(?:(?:short|long|brief|simple|clear|numbered|full|small)\s+)*"
    r"(?:words?|sentences?|lines?|paragraphs?|pages?|bullets?|bullet\s+points?|points?|steps?|minutes?|characters?|parts?|sections?)"
    r"(?:\s+(?:or\s+(?:so|less|fewer|more)|long|max(?:imum)?|minimum|at\s+(?:most|least)|each|only|in\s+(?:total|all|length)))?"
    r"|in\s+(?:very\s+|really\s+|good\s+)?(?:simple|plain|easy|everyday|normal|clear|short|your\s+own|my\s+own|layman['’]?s?|lay|non-?technical|other|basic)\s+(?:words?|terms?|language|english|sentences?|steps?|form|way)"
    r"|in\s+(?:detail|depth|short|brief|general|full|a\s+nutshell|an?\s+(?:\w+\s+){1,2}(?:way|manner|style|tone|form))"
    r"|for\s+(?:(?:an?|my|our|the|some|his|her|their|young|small|total|complete|absolute)\s+)*(?:[\w-]+\s+){0,2}(?:presentation|magazine|newspaper|newsletter|blog|website|class|lesson|school|course|homework|"
    r"assignment|essay|report|talk|speech|podcast|video|post|flyer|leaflet|brochure|poster|child|children|kids?|beginners?|students?|pupils?|adults?|teenagers?|friends?|colleagues?|customers?|clients?|boss|"
    r"manager|team|grandmother|grandma|granny|grandfather|grandpa|mother|mum|mom|dad|father|son|daughter|audience|readers?|somebody|someone|people|lay\s?(?:man|men|person|people)|non-?experts?|[\w-]*year[- ]olds?)"
    r"(?:\s+(?:who|that|with|without|of|in|at|about|whose|[a-z]+ing)\b.{0,60})?"
    r"|(?:just\s+)?(?:like|as)\s+(?:(?:if|though)\s+)?(?:an?|i|i['’]m|you|to|we|my)\b.{0,60}"
    r"|with(?:out)?\s+(?:(?:an?|some|any|one|two|three|\d+|a\s+few|short|good|clear|concrete|simple|real|practical|everyday|too\s+many)\s+)*(?:examples?|analog(?:y|ies)|comparisons?|headings?|bullet\s+points?|bullets|"
    r"jargon|formulas?|emojis?|introduction|conclusion|summary|title|headline|humou?r|technical\s+terms?)(?:\s+(?:and|or)\s+\w+(?:\s+\w+)?)?(?:\s+(?:(?:for\s+)?each(?:\s+of\s+them)?|(?:over|of|from|about|on|in)\b.{0,40}))?"
    r"|(\w+)\s+by\s+\1|one\s+after\s+(?:the\s+other|another)|not\s+(?:just|only|merely|simply)\b.{0,60}|(?:one|each)(?:\s+\w+)?\s+(?:per|on\s+(?:a|its\s+own|one))\s+(?:line|row)"
    r"|(?:like|such\s+as|e\.g\.|for\s+example)\s+[\[({\"'`\d].{0,120}"
    r"|(?:please\s+)?(?:answer|reply)(?:\s+(?:it|me|this))?\s+(?:from|out\s+of|by|with|without|only|in|honestly|directly)\b.{0,60}|without\s+(?:any\s+|using\s+)*(?:tools?|a\s+search|searching|the\s+(?:web|internet)|looking\s+it\s+up)"
    r")\s*[.!]?$")
#: An order whatever its verb: "Retrieve the actual logs", "Determine whether ...", "Look into my ...".
_ORDERS = re.compile(
    r"(?i)^\s*(?:and\s+|then\s+|also\s+)*(?!(?:in|on|at|by|for|from|with|of|to|as|if|when|while|after|before|since|"
    r"both|all|some|most|many|each|not|only|even|during|under|over|about|because|although|though|than|and|or|but|here|"
    r"there|like|unlike|across|between|through|until|i|you|he|she|it|we|they|is|are|was|were|has|had)\b)[a-z]{3,}\s+"
    r"(?:the|an?|my|your|our|his|her|their|this|that|these|those|whether|if|how|why|what|when|where|which|who|all|each|"
    r"every|any|it|them|me|us|into|up|out|through|over)\b")
#: A sentence that wants something said or done, however it opens: "I need ...", "Please include ...".
_WANTS = re.compile(r"(?i)\b(?:i|we)(?:'d|\s+would)?\s+(?:also\s+)?(?:need|want|like)\b|\b(?:please|make sure|"
                    r"don'?t forget|remember to)\b|\b(?:should|must)\s+(?:also\s+)?(?:be|cover|include|mention|explain|"
                    r"have|say|state|show|give)\b|^\s*(?:and\s+|also\s+|then\s+)*(?:include|cover|mention|state|add|say|"
                    r"use|draw|suggest|recommend|answer|work\s+out|solve|check|help|walk|teach|start|keep)\b")


def _asking_sentences(text: str) -> str:
    """The sentences that ask or want something, when the message has some; the others are what it tells.

    "A hospital compared two treatments, A and B. ... Which treatment has the higher cure rate?" has one thing to
    answer and three sentences of data. A short phrase on its own ("Photosynthesis.") is still a subject asked for.
    """
    from app.research.sentences import split_sentences

    def wanted(part: str) -> bool:
        return _asks(part) or bool(_WANTS.search(part) or _ORDERS.match(part))

    sentences = [part.strip() for part in split_sentences(text)]
    asking = [part for part in sentences if wanted(part) or (len(part.split()) <= 4 and not _STATED_FACT.search(part))]
    if len(asking) == len(sentences) or not any(wanted(part) for part in asking):
        return text
    return " ".join(asking)


_STATED_FACT = re.compile(
    r"(?i)\b(?:is|are|was|were|has|have|had|holds?|held|takes?|took|leaves?|left|costs?|weighs?|contains?|lives?|"
    r"lived|moved|moves|starts?|started|travels?|runs?|ran|grew|grows|plays?|played|says?|said|finished|gets?|got|"
    r"makes?|made|uses?|used|bought|sold|earns?|earned|pays?|paid|drives?|drove|walks?|walked|sits?|stands?)\b")
_ASKS_OR_REQUESTS = re.compile(
    r"(?i)^\s*(?:(?:and|also|then|so|but)[,\s]+)*(?:what|which|who|whom|whose|when|where|why|how|tell|explain|"
    r"describe|list|give|show|write|compare|find|make|create|summari[sz]e|translate|plan|outline|name|define|"
    r"calculate|convert)\b")


#: Words that add emphasis or ask for effort but never name a subject. A
#: fragment made only of these is filler, not a topic to be covered.
_FILLER_WORDS = frozenset({
    # Discourse words: "Actually, my wife is coming too" made "Actually" a topic.
    "actually", "also", "now", "okay", "ok", "so", "well", "then", "hmm", "oh", "btw", "anyway", "plus",
    "all", "any", "anything", "everything", "thing", "things", "stuff", "etc",
    "etcetera", "work", "works", "help", "helps", "need", "needs", "want",
    "wants", "explain", "explained", "detail", "detailed", "detailing", "more",
    "deep", "deeply", "please", "give", "tell", "show", "make", "even", "also",
    "and", "the", "that", "this", "these", "those", "with", "about", "for",
    "your", "you", "them", "they", "some", "lot", "lots", "many", "much",
})


def _has_subject(part: str) -> bool:
    """Whether a request fragment names anything past emphasis and filler."""
    words = re.findall(r"[a-z]{3,}", part.lower())
    return any(word not in _FILLER_WORDS for word in words)


_TOPIC_LEAD = re.compile(
    r"(?i)^\s*(?:(?:going\s+)?back\s+to|returning\s+to|about|regarding|re|as\s+for|on)\s+(?:the\s+|my\s+|our\s+|that\s+)?"
    r"[\w\s'-]{1,30}?\s*[:,-]\s*")
_MONEY_QUESTION = re.compile(r"(?i)\b(?:budget|cost|costs|price|prices|spend|spent|salary|pay|paid|fee|fees|"
                             r"how\s+much\s+(?:money|did|does|do|is|was|will))\b")
_AMOUNT = re.compile(r"(?:[$€£¥₹]\s?\d|\b\d[\d,.]*\s?(?:dollars?|usd|eur|euros?|pounds?|rupees?|k)\b)", re.I)


def _mentions(answer: str, topic: str) -> bool:
    """Whether the answer actually addresses this topic.

    Matched on the topic's meaningful words rather than the whole phrase,
    because an answer that covers "tax returns" properly will not repeat the
    questioner's exact wording -- and demanding that it does would mark good
    answers incomplete.
    """
    # Format instructions and grammatical glue are not topic coverage. Counting
    # "Give a short answer; state that..." made a grounded short world-effects
    # reply look incomplete even when it covered the requested facts.
    grammar = _FILLER_WORDS | {'what', 'when', 'where', 'which', 'would', 'could', 'should', 'might',
                             'will', 'does', 'have', 'been', 'than', 'into', 'only', 'very',
                             'answer', 'response', 'short', 'brief', 'state'}
    # "Back to the trip: what was my budget" -- the lead-in says which topic, not what to answer, and a budget is
    # answered by an amount, not by the word "budget". "$1,500 for 3 days" ended "I could not properly cover: Back to
    # the trip: what was my budget" (live chat, 2026-11-11).
    topic = _TOPIC_LEAD.sub("", topic)
    if _MONEY_QUESTION.search(topic) and _AMOUNT.search(answer):
        return True
    words = [word for word in re.findall(r"[a-z]{4,}", topic.lower()) if word not in grammar]
    if not words:
        return True
    haystack = answer.lower()
    # Compared as stems, because a good answer will not match the questioner's
    # grammar. Asked about "tax returns", a reply explaining what "a tax
    # return" is was scored as never mentioning it -- and sent back for a
    # continuation covering something it had already covered.
    hits = sum(_stem(word) in haystack for word in words)
    return hits >= max(1, len(words) // 2)


def _stem(word: str) -> str:
    """Crudest possible stemming: enough to survive a plural."""
    for suffix in ("ies", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


#: Questions answered by an explanation. Only there can a reply be "a definition" where more was wanted.
_EXPLANATION_ASKED = re.compile(
    r"(?i)\b(?:why|explain\w*|describe|elaborate|discuss|analy[sz]e|evaluate|compare|contrast|outline|teach|"
    r"walk\s+me\s+through|pros\s+and\s+cons|trade-?offs?|how\s+(?:does|do|did|is|are|was|were|can|could|would|"
    r"should|to|come)|what\s+(?:causes?|makes?|happens?|would\s+happen|if)|tell\s+me\s+(?:about|more|how|why))\b|"
    r"^\W*(?:(?:so|ok(?:ay)?|and|great|now|wait)[,\s]+)*what(?:'s|’s|\s+is|\s+are|\s+was|\s+were)\s+\S")
#: An explanation nobody asked to be detailed: past this many words it is more than a definition.
_EXPLAINED_WORDS = 30


def _length_floor(question: str, depth: Depth) -> int:
    """Below how many words a reply reads as a definition where an explanation was asked for; 0 when length says nothing.

    Deep mode is how carefully HAYAT thinks, and a long question may have a short answer. Every question outside a list
    of exceptions used to need 220 words in deep mode: "Is 221 a prime number? think it through" was answered, proved
    and then explained all over again for 545 words, and a finished "45 points" with its breakdown grew a page of
    invented strategy (live runs, 2026-12-09). Now the words decide: depth asked for in so many words, or a question
    that wants something explained.
    """
    floor = _DICTIONARY_WORDS.get(depth, 0)
    value = " ".join(str(question or "").split())
    if not floor or not value:
        return floor
    for asked, pattern in _DEPTH_MARKERS:
        if asked in {Depth.DEEP, Depth.DETAILED} and pattern.search(value):
            return min(floor, _DICTIONARY_WORDS[asked])
    from app.research.sentences import split_sentences

    asking = [part.strip() for part in split_sentences(_asking_sentences(value))]
    explain = any(_EXPLANATION_ASKED.search(part) and not _is_lookup(part) for part in asking)
    bare_subject = len(value.split()) <= 5 and "?" not in value and not _STATED_FACT.search(value)
    return min(floor, _EXPLAINED_WORDS) if explain or bare_subject or (
        "?" not in value and _PROBLEM.search(value) and len(value.split()) <= 12) else 0


def _in_another_script(answer: str, question: str) -> bool:
    """Whether most letters of the answer belong to another script than the question's."""
    def latin(text: str) -> float:
        letters = [letter for letter in text if letter.isalpha()]
        return sum(letter < "\u0250" for letter in letters) / len(letters) if letters else 1.0

    return (latin(question) >= .5) != (latin(answer) >= .5)


def assess(answer: str, *, question: str = "", depth: Depth | None = None,
           topics: list[str] | None = None, finish_reason: str = "",
           modes: set[str] | None = None, worked_out: bool = False) -> Completeness:
    """Decide whether this answer can be shown as finished.

    ``worked_out``: a program ran for it. What it found may be one name.

    `finish_reason` is what the provider said about why generation stopped.
    Believed when it reports a length limit, and never relied on alone: a
    model can stop mid-sentence while reporting a clean finish, and the shape
    of the text is the more honest witness of the two.
    """
    depth = depth if depth is not None else detect_depth(question, modes)
    topics = topics if topics is not None else required_topics(without_closing_lines(question))
    body = str(answer or "").strip()
    words = body.split()
    result = Completeness(complete=True, depth=depth, word_count=len(words))
    if topics and _in_another_script(body, question):
        topics = []                                  # the words of an English question are not looked for in an Arabic answer

    if not body:
        result.complete = False
        result.truncated = True
        result.reasons.append("the model returned nothing")
        return result

    if str(finish_reason or "").lower() in _TRUNCATION_REASONS:
        result.truncated = True
        result.reasons.append("generation stopped at the token limit")
    elif not _ends_finished(body):
        result.truncated = True
        result.reasons.append("the reply ends mid-sentence")

    if answer_line_asked(question) and not _has_answer_line(body):
        result.answer_line_missing = True
        result.reasons.append("it does not end with the 'Answer: ...' line he asked for")

    from app.code_completion import code_issue, code_task

    result.artifact_issue, artifact_reason = code_issue(body, question)
    if artifact_reason:
        result.reasons.append(artifact_reason)

    # A runnable program is judged as an artifact. Prose word counts and
    # keyword overlap cannot tell whether its code is complete.
    program_requested = code_task(question)
    for topic in ([] if program_requested else topics):
        (result.covered if _mentions(body, topic) else result.missing).append(topic)
    if result.missing:
        result.reasons.append("never addressed: " + ", ".join(result.missing))

    floor = _length_floor(question, depth)
    # A reply that asks for the missing detail is complete as it stands: "Book
    # it for tomorrow." got a clarifying question, was sent back twice as "45
    # words for a deep answer" and grew to 233 words.
    # So is what was worked out, and what a request wants in a form of its own ("end with these two lines: ANSWER: ..."): "Wren Bellamy", found by a program, was sent
    # back as "15 words for a deep answer", and the whole table was typed once more, 56 seconds (sealed exam, 28 December 2026).
    if floor and (worked_out or closing_lines(question) or _asks_for_detail(body) or _checked_composite_witness(question, body)):
        floor = 0
    if _says_composite(question, body) and not _checked_composite_witness(question, body):
        result.too_shallow = True
        result.reasons.append("it says the number is not prime without factors that multiply to it")
    if floor and not program_requested and len(words) < floor:
        result.too_shallow = True
        result.reasons.append(
            f"{len(words)} words for a {depth.label} answer, which reads as a definition")

    result.complete = not result.needs_continuation
    return result


#: "... then give the final answer on the last line as 'Answer: <answer>'", "Give three numbers on the last line as
#: 'Answer: x, y, z'": the line he asked the reply to end with.
_ANSWER_LINE_ASKED = re.compile(r"(?i)\bon\s+(?:the|a)\s+(?:last|final)\s+line\b[^.?!]{0,12}?['\"“‘]\s*(?:final\s+)?"
                                r"answer\s*:")
_ANSWER_LINE = re.compile(r"(?i)^\W*(?:final\s+)?answer\s*\**\s*[:=]\s*\**\s*\S")
#: The answer said at the end of the last sentence instead of on a line of its own: "... is negative. Answer: Infinity".
_INLINE_ANSWER = re.compile(r"(?i)(?<=[.!?)\]])\s+(\**(?:final\s+)?answer\s*\**\s*[:=]\s*\**\s*\S.*)$")


def answer_line_asked(question: str) -> bool:
    """Whether he asked for the reply to end with an "Answer: ..." line."""
    return bool(_ANSWER_LINE_ASKED.search(str(question or "")))


def _has_answer_line(body: str) -> bool:
    lines = [line for line in str(body or "").splitlines() if line.strip()]
    return any(_ANSWER_LINE.match(line.strip()) for line in lines) or bool(lines and _INLINE_ANSWER.search(lines[-1]))


def answer_line_last(answer: str, question: str) -> str:
    """The reply with the "Answer: ..." line he asked for on its own, at the end.

    A forecast gave "Q25: 133.9 / Q26: 135.8 / Q27: 137.6", then its assumptions and its evidence, and the line asked
    for came nowhere (red-team audit P01, 2026-11-29). The line in the wrong place is moved here, an answer at the end
    of the last sentence put on its own line; a reply without one is sent back by `assess`.
    """
    if not answer_line_asked(question):
        return answer
    lines = str(answer or "").rstrip().splitlines()
    marked = [index for index, line in enumerate(lines) if _ANSWER_LINE.match(line.strip())]
    if not marked:
        inline = _INLINE_ANSWER.search(lines[-1]) if lines else None
        if inline is None:
            return answer
        lines[-1] = lines[-1][:inline.start()].rstrip()
        return "\n".join(lines).rstrip() + "\n\n" + inline.group(1).strip()
    if marked[-1] == len(lines) - 1 or not "".join(lines[marked[-1] + 1:]).strip():
        return answer
    line = lines.pop(marked[-1])
    return "\n".join(lines).rstrip() + "\n\n" + line.strip()


#: "End your reply with exactly these two lines:", and the lines below it, each with a name and a colon.
_CLOSING_LEAD = (r"(?i)\b(?:end|finish|close|conclude)\s+(?:(?:your|the)\s+(?:reply|answer|response|message)\s+)?with\s+(?:exactly\s+)?(?:this|these|the\s+following)\s+"
                 r"(?:\w+\s+)?lines?\b")
_CLOSING_ASKED = re.compile(_CLOSING_LEAD + r"[^\n:]{0,40}:[ \t]*\n(?P<lines>(?:[ \t]*\w[\w /-]{0,30}:[^\n]*(?:\n|\Z)){1,5})")


def closing_lines(question: str) -> list[str]:
    """The lines a request wants at the end of the reply, as it wrote them: ["ANSWER: <your final answer>", "CONFIDENCE: <0-100>"].

    The person asks for them in their own words; the same sentence inside a mail they pasted asks for nothing."""
    from app.pasted import own_words

    found = _CLOSING_ASKED.search(str(question or ""))
    if found is None or re.search(_CLOSING_LEAD, own_words(question)) is None:
        return []
    return [line.strip() for line in found["lines"].splitlines() if line.strip()]


#: "One line for each job", "each on its own line", "one per line": the form a list is to have.
_LINE_EACH = re.compile(r"(?i)\b(?:one|a|an?\s+(?:own|new|separate)|its\s+own|single)\s+lines?\s+(?:for|per)\s+(?:each|every|\w+)\b|\bone\s+(?:\w+\s+)?(?:per|a|on\s+each)\s+line\b|"
                        r"\bon\s+(?:a|an|its|their|his|her)\s+(?:own|separate|new)\s+lines?\b|\bon\s+separate\s+lines\b|\bone\s+line\s+each\b|\bline\s+by\s+line\b")


def own_lines(answer: str, question: str) -> str:
    """The items of a reply on lines of their own, where that was asked for and they came in one paragraph.

    "Photos \u2014 Dario, Thursday. Offer \u2014 Yusuf, Tuesday." was the reply to "one line for each job: job, name, day" (office tasks, 28 December 2026)."""
    from app.pasted import own_words
    from app.research.sentences import split_sentences

    text = str(answer or "").strip()
    if "\n" in text or "```" in text or not _LINE_EACH.search(own_words(str(question or ""))):
        return answer
    parts = [part.strip() for sentence in split_sentences(text) for part in re.split(r"(?<=;)\s+", sentence) if part.strip()]
    return "\n".join(part.rstrip(";") for part in parts) if len(parts) > 1 and max(map(len, parts)) <= 200 else answer


def without_closing_lines(question: str) -> str:
    """The request without its wish for closing lines: how a reply ends is no subject it has to cover."""
    found = _CLOSING_ASKED.search(str(question or "")) if closing_lines(question) else None
    return question if found is None else _WHEN_DONE.sub("", question[:found.start()].rstrip() + "\n\n" + question[found.end():]).strip()


#: What is left of "When you are done, end your reply with ..." without its end.
_WHEN_DONE = re.compile(r"(?i)(?:^|(?<=\n))[ \t]*(?:when|once|after|as\s+soon\s+as)\s+(?:you(?:['’]re|\s+are|\s+have|['’]ve)?\s+)?(?:done|finished|ready|answered|that)\b[^\n.?!]{0,30},?[ \t]*(?=\n|$)")


def closing_line(name: str, answer: str) -> str:
    """The line of a reply that begins with this name and a colon, "" when it has none."""
    name = name.split(":", 1)[0].strip().casefold() + ":"
    return next((line.strip() for line in reversed(str(answer or "").splitlines()) if line.strip(" \t*_`>#-").casefold().replace("**:", ":").startswith(name)), "")


_IS_PRIME = re.compile(
    r"(?i)\s*(?:think\s+harder\s*:\s*)?is\s+(\d[\d,]{0,15})\s+(?:a\s+)?prime(?:\s+number)?[?.!]*(?:\s*think\b[^.?!]*)?[.!]*\s*")


def _says_composite(question: str, answer: str) -> bool:
    """He asked whether a number is prime and the reply says it is not."""
    return bool(_IS_PRIME.fullmatch(str(question or ""))
                and re.search(r"(?i)^\W*no\b|\bnot (?:a )?prime\b|\bcomposite\b", str(answer or "")))


def _checked_composite_witness(question: str, answer: str) -> bool:
    """A verified nontrivial factorization completes a primality question at any depth.

    This affects prose length only; model escalation and truncated-output checks
    still run. No amount of extra prose strengthens a witnessed counterexample.
    """
    import math
    # Models often bold each factor separately. Strip paired emphasis without
    # removing single asterisks, which are also multiplication operators.
    answer = re.sub(r"(\*\*|__)(.+?)\1", r"\2", answer)
    query = _IS_PRIME.fullmatch(question)
    if not query or not _says_composite(question, answer):
        return False
    number = int(query[1].replace(",", ""))
    if any(1 < int(divisor) < number and number % int(divisor) == 0
           for divisor in re.findall(r"(?i)\bdivi(?:sible|des)(?:\s+evenly)?\s+by\s+(\d{1,9})\b", answer)):
        return True
    for expression in re.findall(r"\b\d[\d,]*(?:\s*[×x*]\s*\d[\d,]*)+", answer):
        factors = [int(n.replace(",", "")) for n in re.split(r"\s*[×x*]\s*", expression)]
        if all(1 < factor < number for factor in factors) and math.prod(factors) == number:
            return True
    return False


_CLARIFYING = re.compile(
    r"(?i)\b(?:what|which|who|where|when|could you|can you|would you|tell me|do you mean|did you mean|"
    r"are we talking|clarify|specify|need (?:you|to know)|more detail)\b")


def _asks_for_detail(body: str) -> bool:
    """A short reply whose point is a question back to the user."""
    sentences = [part for part in re.split(r"(?<=[.!?])\s+", " ".join(str(body or "").split())) if part]
    questions = [part for part in sentences if part.rstrip(" *_)\"'’").endswith("?")]
    return len(sentences) <= 6 and any(_CLARIFYING.search(part) for part in questions)


#: A sum with what it counts, "121 - 15 = 106 biscoitos", closes a reply. Judged cut off, it was sent back, and the
#: brain added "...então você fica com 106 biscoitos" (field exam, 2026-12-21).
_RESULT_WITH_UNIT = re.compile(
    r"=\s*[-+]?(?:[$£€₹]\s*)?\d+(?:[.,]\d+)*\s*[%°]?(?:\s?(?!(?:because|so|then|which|when|where|while|if|as|by|from|in|on|at|"
    r"we|you|he|she|it|they|i|that|this|than|plus|minus|times|per|not|its|your|my|our|their)\b)[^\W\d_]{1,24}){1,2}\s*$",
    re.IGNORECASE)


def _ends_finished(body: str) -> bool:
    """Whether this text stops somewhere a sentence can stop.

    Emoji count. HAYAT ends replies with them constantly -- "It's four. 🤓" --
    and a punctuation check that did not know that flagged perfectly finished
    answers as cut off, sending every one of them back for a continuation
    that had nothing to add.
    """
    tail = body.rstrip()
    if not tail:
        return False
    # A dozen words cannot have run out of tokens. "sam@example.com
    # office@example.org" was judged cut off and came back listed twice.
    if _UNFINISHED_TAIL.search(tail):
        return False
    if len(tail.split()) <= 12:
        return True
    # A labelled final answer closes the reply whatever its last character is: "Answer: A, A, B" and "Answer: (2, -3)
    # facing east" were judged cut off, and the brain was sent back to continue an answer it had finished (red-team
    # audit, 2026-11-22: nearly every worked reasoning reply paid a second model call for it).
    if _ANSWER_LINE.match(tail.splitlines()[-1].strip()) or _INLINE_ANSWER.search(tail.splitlines()[-1]):
        return True
    # No colon here: _UNFINISHED_TAIL already rejects it, and rightly --
    # "Here is the list:" with no list after it is a sentence that stopped.
    if tail.endswith((".", "!", "?", "`", ")", "]", "}", '"', "”", "’", "।", "॥", "۔", "؟", "。", "！", "？", "…")):
        return True
    # A list item or a labelled line ends where its content ends: "Urdu: میٹنگ جمعرات دوپہر کو منتقل کر دی گئی" closed a
    # finished translation, was judged cut off, and the continuation wrote "nothing was cut off" into the answer
    # (live probe, 2026-12-15). Letters of scripts below U+2000 (Telugu, Arabic) count as words, not as closing marks.
    last_line = tail.splitlines()[-1].strip()
    if _LISTED_LINE.match(last_line) and len(last_line.split()) <= 15:
        return True
    # A letter ends with the name under its greeting: "Warmly," then "Ana". Sent back for the rest, the brain wrote "Let me know if you'd like
    # any changes to the message!" behind the name (2026-12-28).
    signed = [line.strip() for line in tail.splitlines() if line.strip()][-2:]
    if len(signed) == 2 and signed[0].endswith(",") and len(signed[0].split()) <= 5 and len(last_line.split()) <= 5:
        return True
    # The same under its label on the line above: "Urdu:" then "میٹنگ جمعرات دوپہر کو منتقل ہو گئی" (live probe, 2026-12-15).
    if len(last_line.split()) <= 15 and re.search(r"[^\W\d_]", last_line) and not re.search(r"[A-Za-z]", last_line):
        return True
    if re.search(r"(?:^|[\s=])[-+]?(?:[$£€₹]\s*)?\d+(?:[.,]\d+)*(?:%)?$", tail) or _RESULT_WITH_UNIT.search(tail):
        return True
    # Anything non-ASCII at the end is an emoji or other symbol closing the
    # thought, not a word broken in half.
    last = tail[-1]
    return ord(last) > 0x2000 or not last.isalnum()


def continuation_request(assessment: Completeness, question: str, answer_so_far: str) -> str:
    """What to ask the model for next, given exactly what is missing.

    Specific rather than "continue", because a model told to continue will
    happily restate what it already said. Naming the gap is what makes the
    second attempt worth making.
    """
    parts: list[str] = []
    if assessment.artifact_issue == "open_fence":
        parts.append(
            "The code block is unfinished. Continue the exact code from its last character "
            "without reopening the fence or repeating instructions. Finish the program and close ```.")
    elif assessment.artifact_issue:
        parts.append(
            "The program failed this check: " + "; ".join(assessment.reasons[-2:]) + ". "
            "Replace it with one complete, "
            "syntactically valid program from the beginning. Do not repeat the request or offer "
            "to answer it in smaller pieces.")
    if parts:
        return f"The question was: {question}\n\n" + parts[0]
    if assessment.missing:
        parts.append(
            "You did not address: " + ", ".join(assessment.missing)
            + ". Cover each of them now, properly, without repeating what you "
              "already wrote.")
    if assessment.truncated and not assessment.missing:
        tail = " ".join(answer_so_far.split()[-25:])
        parts.append(
            f"Your answer was cut off. Continue from exactly where it stopped: "
            f"...{tail}\nDo not restate anything; carry straight on.")
    if assessment.answer_line_missing and not assessment.truncated:
        parts.append(
            "He asked for the reply to end with a line starting 'Answer:'. Write only that line now, with the final "
            "answer you reached above, in the form he asked for. Nothing before it and nothing after it.")
    if assessment.too_shallow and not assessment.missing:
        # Asked for "how it works, why, and a concrete example", the brain wrote those as labelled sections
        # ("How it works:", "Why it works:", "Concrete Example:", even a "Conclusion:"), which read like a report.
        parts.append(
            f"That was too brief for a {assessment.depth.label} answer. Carry straight on in the same friendly, "
            "conversational voice and go deeper: explain how it works and why, and walk through one concrete "
            "example. Write flowing paragraphs, not labelled sections -- no headings such as 'How it works', "
            "'Why it works', 'Example' or 'Conclusion'. Do not restate what you already said.")
    if not parts:
        parts.append("Finish the answer.")
    return f"The question was: {question}\n\n" + "\n\n".join(parts)


#: The brain, asked for more, answering that nothing is missing. It is talking to the check, not to the owner: "That
#: was the complete answer — nothing further to add" closed two finished replies (red-team dev set, 2026-12-09).
_NOTHING_MISSING = re.compile(
    r"(?i)\bnothing\s+(?:further|more|else|left)\s+to\s+(?:add|cover|say)\b|"
    r"\b(?:answer|reply|response)\s+(?:was|is)\s+(?:already\s+)?(?:the\s+)?(?:complete|finished|whole)\b|"
    r"\bthat\s+was\s+the\s+(?:complete|full|whole)\s+(?:answer|reply)\b|"
    r"\b(?:already|both|all)\b[^.?!\n]{0,60}\b(?:covered|addressed|answered)\b")
#: Short of this a reply has too few words of its own to tell a restatement from a longer answer that starts with it.
_RESTATED_MINIMUM = 25


def _answer_lines(text: str) -> list[int]:
    return [index for index, line in enumerate(text.splitlines()) if _ANSWER_LINE.match(line.strip())]


def _content(words: list[str]) -> set[str]:
    return {_stem(word) for word in re.findall(r"[^\W\d_]{4,}|\d+(?:\.\d+)?", " ".join(words).lower())}


def _restates(first: str, second: str) -> bool:
    """Whether the second text says the first one over again, whole, in much the same words and figures.

    It must start over as well: a deeper explanation uses the first answer's words too, and the direct answer it
    carries on from would be lost with it.
    """
    ours, theirs = first.split(), second.split()
    if len(ours) < _RESTATED_MINIMUM or len(theirs) < 0.6 * len(ours):
        return False
    said, opening = _content(ours), _content(ours[:_RESTATED_MINIMUM])
    return bool(opening) and len(said & _content(theirs)) / len(said) >= 0.7 and \
        len(opening & _content(theirs[:max(40, len(ours))])) / len(opening) >= 0.6


def _adds_nothing(first: str, second: str) -> bool:
    """Whether a finished answer already holds everything the second text says."""
    theirs = _content(second.split())
    return len(second.split()) >= 8 and len(theirs) >= 4 and _ends_finished(first) and \
        len(theirs - _content(first.split())) <= 0.1 * len(theirs)


def merge(previous: str, addition: str) -> str:
    """Join a continuation onto what came before, without the seam showing.

    A continuation often re-opens with a sentence the first attempt already
    ended with. Dropping the overlap is the difference between one answer and
    two answers stapled together.

    Asked for what is missing, the brain can also write its whole answer again,
    or say that nothing is missing. Then one of the two is the answer, not both.
    """
    first, second = previous.rstrip(), addition.strip()
    # Going on from where it stopped, the brain can open with the dots it stopped at: "= 106 biscoitos ...então ...".
    second = re.sub(r"^(?:\.{3,}|…)\s*", "", second)
    if not second:
        return first
    if not first:
        return second
    if len(second.split()) < 80 and _NOTHING_MISSING.search(re.split(r"(?<=[.!?])\s+|\n", second)[0]):
        return first
    if _restates(first, second):
        if bool(_answer_lines(first)) != bool(_answer_lines(second)):
            return first if _answer_lines(first) else second
        return second if len(second.split()) >= len(first.split()) else first
    if _adds_nothing(first, second) and (_answer_lines(first) or not _answer_lines(second)):
        return first
    ended = _answer_lines(first)
    if ended and ended[-1] == len(first.splitlines()) - 1:
        # The line he asked for closes the reply; what was still missing goes before it, not after it.
        lines = first.splitlines()
        closing = lines.pop()
        if _answer_lines(second):
            return merge("\n".join(lines), second)
        return merge("\n".join(lines), second) + "\n\n" + closing.strip()
    # Too short for the overlap below, a continuation that only says again how the answer ends adds nothing: "... can
    # be arbitrarily large. Answer: Infinity" became "... Answer: Infinity Answer: Infinity" (red-team audit, 2026-11-29).
    def squashed(value: str) -> str:
        return " ".join(re.sub(r"[^\w%.-]+", " ", value.lower()).split()).strip(" .")
    if squashed(second) and squashed(first).endswith(squashed(second)):
        return first
    tail_words = first.split()[-40:]
    for size in range(min(len(tail_words), 25), 4, -1):
        overlap = " ".join(tail_words[-size:])
        position = second.lower().find(overlap.lower())
        if 0 <= position <= 200:
            second = second[position + len(overlap):].lstrip(" .,\n")
            break
    # A continuation can also start the answer over: "A piano 🎹. It has keys for music" got "A piano 🎹. It uses
    # metal strings ..." appended (live riddle check, 2026-10-24). The re-stated opening is dropped, the detail kept.
    opening = re.match(r"\s*.+?[.!?](?:\s+|$)", first)
    if opening and _block_signature(opening.group(0)) and second.lower().startswith(opening.group(0).strip().lower()):
        second = second[len(opening.group(0).strip()):].lstrip(" .,\n")
    if not second:
        return first
    # A list item, a formula or a table row can end without a full stop and be finished; what follows is a new thought.
    closed = first.endswith((".", "!", "?")) or (
        "\n" in first and second[:1].isupper() and not _UNFINISHED_TAIL.search(first) and not first[-1].isalnum())
    joiner = "" if first.endswith(("\n", " ")) else ("\n\n" if closed else " ")
    if _ANSWER_LINE.match(second):
        joiner = "\n\n"         # the line he asked the reply to end with stands on its own
    return f"{first}{joiner}{second}".strip()


def _block_signature(block: str) -> str:
    """A stable fingerprint of a paragraph, for spotting it when it recurs."""
    return "".join(ch for ch in block.lower() if ch.isalnum())[:80]


def looks_degenerate(text: str) -> bool:
    """Whether a reply is a stuck record -- one sentence over and over.

    Used to keep a degenerate answer out of the 15-minute reply cache, so a bad
    "whatsup?" is not served again unchanged the next time it is asked.
    """
    return bool(text) and loop_start(text) is not None


def collapse_repeated_sentences(text: str) -> str:
    """Cut a reply where it starts saying the same thing over and over (app/repetition.loop_start).

    A model can jam on a single sentence -- asked "whatsup?", HAYAT answered
    "I miss you." several hundred times in one unbroken paragraph. The coherent
    opening is kept, the stuck record is dropped.
    """
    cut = loop_start(text) if text else None
    return text if cut is None else text[:cut].rstrip()


def drop_restated_prefix(response: str, prior: str) -> str:
    """Remove a leading block that merely reprints the previous reply.

    On a vague follow-up ("all of it, explain in detail") a model sometimes
    reprints its last answer verbatim before adding anything new -- Mohsin saw
    his whole first reply repeated, with the actual new material pushed to the
    bottom and, on a tight window, truncated off the end. The new material is
    the point. If the reply opens with a run of sentences that were already in
    the previous reply, drop that run and keep what follows.

    Conservative on purpose: it only strips a genuinely substantial reprint
    (several sentences) and only when real new content remains afterwards, so a
    legitimately similar opening line is left alone.
    """
    if not response or not prior:
        return response
    prior_keys = {
        re.sub(r"\s+", " ", match.group(0).strip().lower())
        for match in re.finditer(r"\S.*?(?:[.!?]+|\n|$)", prior)
    }
    prior_keys.discard("")
    if not prior_keys:
        return response
    cut = 0
    dropped = 0
    for match in re.finditer(r"\S.*?(?:[.!?]+|\n|$)", response):
        key = re.sub(r"\s+", " ", match.group(0).strip().lower())
        if not key:
            continue
        if key not in prior_keys:
            break
        cut = match.end()
        dropped += 1
    remainder = response[cut:].lstrip()
    # Require a real reprint (not one echoed line) and real content left over.
    if dropped >= 3 and len(remainder.split()) >= 8:
        return remainder
    return response


def collapse_word_spiral(text: str, *, window: int = 50, min_unique_ratio: float = 0.35) -> str:
    """Cut a reply where it dissolves into a punctuation-free word spiral (app/repetition.spiral_start).

    Asked to explain a business in detail, HAYAT trailed into "systematically
    organised methodologically structured logically sequenced ..." for sixty
    thousand characters, a fixed adjective phrase repeating with no full stop
    or line break anywhere in it. The real answer before it is kept.
    """
    cut = spiral_start(text, window=window, min_unique_ratio=min_unique_ratio) if text else None
    return text if cut is None else text[:cut].rstrip()


def stop_at_first_repeat(text: str) -> str:
    """Cut a runaway answer at the point it starts repeating itself.

    A model can fall into a loop -- emitting the same paragraph again and
    again, sometimes behind an incrementing header ("2. Data Collection",
    "3. Data Cleaning", ... each followed by the identical list). Asked how
    many companies Jews own, HAYAT returned the same 400-word block fifteen
    times, and the completeness contract, seeing lots of new words each round,
    kept letting it grow. merge() only drops a short seam, so it never noticed.

    Code, tables, steps and schedules repeat on purpose and are left whole
    (app/repetition.py says how the two are told apart).
    """
    return without_runaway(text)


def is_degenerate_repeat(previous: str, addition: str) -> bool:
    """Whether a continuation is mostly a repeat of what is already written.

    The continuation loop asked the model for more and got the same block back
    under a new header. It counted the words as progress and asked again. This
    lets the loop notice the repeat and stop: if most of the addition's
    paragraphs are already present above, there is nothing new to gain.
    """
    additions = [b.strip() for b in addition.split("\n\n") if len(_block_signature(b)) >= 40]
    if not additions:
        return False
    have = {_block_signature(b) for b in previous.split("\n\n")}
    repeated = sum(1 for b in additions if _block_signature(b) in have)
    return repeated >= max(1, len(additions) * 0.6)


#: With a space inside, the marks for bold are shown as asterisks. "a ** b ** c" is a sum and stays.
_LOOSE_BOLD = re.compile(r"(?<![\w*])\*\*[ \t]+([A-ZÀ-Þ][^*\n`]{1,80}?|[^\W\d_][^*\n`]{0,60}? [^*\n`]{1,60}?)[ \t]+\*\*(?![\w*])")


def tight_bold(text: str) -> str:
    """"The highest mountain is ** Triglav **" with its name in bold; code is left alone."""
    if "** " not in text:
        return text
    parts = re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.S)
    return "".join(part if place % 2 else _LOOSE_BOLD.sub(r"**\1**", part) for place, part in enumerate(parts))


_FENCED = re.compile(r"(?m)^[ \t]*```(?:text|txt|plaintext|plain)?[ \t]*\n(?P<inside>.*?)\n[ \t]*```[ \t]*$", re.S)
#: What makes the inside of a block more than sentences: code, a prompt, a drawing, a table with columns, a path.
_NO_PLAIN_TEXT = re.compile(r"(?m)[{}\[\]\\|<>`~]|\w\(|;\s*$|==|!=|\+=|^\s*(?:def|class|import|from|return|print|if|for|while|else|elif|try|SELECT|INSERT|UPDATE|CREATE|function|const|let|var|sudo|git|pip|npm|cd|curl|\$|>|#)(?:\s|$)|"
                            r"[─│┌┐└┘├┤═║]|^(?:[^,\n]*,){3,}[^,\n]*$|\S {3,}\S|\S\t+\S|^\s*[\w.-]+\s*[:=]\s*\S+\s*$\n^\s*[\w.-]+\s*[:=]\s*\S+\s*$")
_WANTS_A_BLOCK = re.compile(r"(?i)\b(?:code|block|script|program|snippet|template|file|csv|json|yaml|xml|html|sql|regex|command|ascii|diagram|poem|letter|e-?mail|message|post|table|copy|paste|format\w*|verbatim|word\s+for\s+word)\b")


def without_needless_blocks(answer: str, question: str = "") -> str:
    """Sentences and lists stand as such, not in a code block.

    "- 50 GB plan: $774 ($64.50 × 12)" and the difference below it came in a block for code, in small fixed letters (live, twice on 29 December 2026)."""
    if "```" not in str(answer or "") or _WANTS_A_BLOCK.search(question or ""):
        return answer

    def opened(match: re.Match[str]) -> str:
        inside = match["inside"].strip("\n")
        lines = [line for line in inside.split("\n") if line.strip()]
        words = sum(len(re.findall(r"[^\W\d_]{2,}", line)) >= 2 for line in lines)
        return inside if len(lines) > 1 and words * 10 >= len(lines) * 6 and not _NO_PLAIN_TEXT.search(inside) else match[0]

    return _FENCED.sub(opened, answer)


def drop_repeated_paragraphs(answer: str, previous: str, question: str = "") -> str:
    """Remove paragraphs copied from the previous reply.

    The model sometimes answers and then pastes a paragraph from its last
    reply underneath, word for word -- on 2026-09-30 three replies in a row
    ended with the same "Mohsin, I hear you clearly now..." block. A paragraph
    that already appeared (or nearly so) in the previous reply is dropped;
    the reply is kept whole if nothing would be left.

    What was asked for stays, said before or not: "how much does each one cost per GB?" lost the sentence with both
    prices, because the reply before had told them unasked (28 December 2026). ``question``: what the reply answers.

    The same sentence with other figures is a new one. "Red cards count double: the two red cards (9 and 4) add another 13, bringing the total to 51" was cut out of a hand of cards, for
    the hand before had "(6 and 2) add another 8, bringing the total to 30", and the working jumped from 38 to 66 (found on 29 December 2026). A reply that works out a second case in the
    form of the first keeps all its steps, also those that come out alike.
    """
    if not previous or not answer:
        return answer
    from rapidfuzz import fuzz

    squash = lambda value: " ".join(value.lower().split())
    earlier = [squash(part) for part in re.split(r"\n\s*\n", previous) if len(squash(part)) >= 60]
    if not earlier:
        return answer
    from app.topics import content_words

    parts = re.split(r"\n\s*\n", answer)
    figures = lambda value: re.findall(r"\d+(?:[.,:]\d+)*", value)  # noqa: E731
    if any(len(text) >= 60 and fuzz.ratio(text, old) >= 80 and figures(text) != figures(old) for text in map(squash, parts) for old in earlier):
        return answer
    again = [len(text) >= 60 and any(
        fuzz.ratio(text, old) >= 90 or (len(text) >= 120 and (text in old or old.startswith(text[:120])))
        for old in earlier) for text in map(squash, parts)]
    asked = set(content_words(question))
    said = {word for part, repeated in zip(parts, again) if not repeated for word in content_words(part)}
    for place, part in enumerate(parts):
        if again[place] and (answers := asked & set(content_words(part)) - said):
            again[place], said = False, said | answers
    result = "\n\n".join(part.strip() for part, repeated in zip(parts, again) if part.strip() and not repeated)
    return result or answer
