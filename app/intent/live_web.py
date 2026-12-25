"""Whether answering a request honestly needs a look at the live web.

This exists because of a specific, repeatable failure. Everything underneath
worked -- Playwright launched Chrome, the search chain returned results, the
research pipeline extracted and cited them -- and yet asking HAYAT to find
something produced "if you gave me access to a browser I could look that up".
The tools were never the problem. The request never reached them.

Two separate things went wrong on the way. `IntentRouter._is_research` only
recognised a handful of phrasings ("research X", "latest", "what's new"), so
"find me tutorials on rust async" fell through every action rule and landed on
the safe conversational fallback, which has no tools at all. And
`app.answers.detect_depth` graded "what is the weather in mumbai right now" as
QUICK, so the QUESTION branch answered it from the model's training data --
a number from a year ago, stated with confidence.

Both paths now consult the same function. It is deliberately a separate module
rather than another regex on IntentRouter: the assistant enforces it as a
capability invariant after routing as well, the way it already does for an
explicit public domain, and a shared rule with one test file is the only way
those two enforcement points can agree.

The bias is conservative in one direction only. Sending an ordinary remark to
the web wastes a few seconds and some bandwidth; answering a question about
today's world from last year's weights is a wrong answer delivered as a fact.
So the guards below are about not mistaking conversation for a research
request -- "I'm tired today" carries a time word and is not a question about
the world -- rather than about holding back when the subject really is live.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.answer_format import without_answer_form


@dataclass(frozen=True, slots=True)
class LiveWebNeed:
    """A request that cannot be answered honestly without looking."""

    #: Which rule fired, for the trace and for tests. Never shown to the user.
    reason: str
    #: The utterance with any "search the web for" wrapper removed, so the
    #: search provider gets the subject rather than the instruction.
    query: str


#: Asking to go and look, in the shapes people actually type. "look up" and
#: "google" are the two most common and were both missing.
_WEB_VERB = re.compile(
    r"(?i)(?:"
    # "google X" is a verb only where a verb can stand. Matched anywhere, it
    # read the company as an instruction: "What tools does Google provide for
    # website analytics?" became a web search instead of a question. So it has
    # to open the utterance or follow a word that introduces a command, and
    # Google's own product names are excluded either way.
    r"(?:^|\b(?:please|then|also|and|can\s+you|could\s+you|would\s+you|go)\s+)"
    r"google\s+(?!docs|drive|sheets|chrome|meet|maps|cloud|scholar|colab|photos\b)"
    r"|\bsearch\s+(?:the\s+)?(?:web|internet|online|net)\b"
    r"|\bsearch\s+(?:for|about)\b"
    r"|\b(?:web|internet|online)\s+search\b"
    r"|\b(?:look|search)\s+(?:this|that|it)?\s*up\b"
    r"|\blook\s+up\b"
    r"|\bbrowse\s+(?:for|the\s+(?:web|internet))\b"
    r"|\b(?:web\s+)?scrap(?:e|ing)\b|\bcrawl\b"
    r"|\bon\s+the\s+(?:web|internet)\b|(?<!\bis )(?<!\bare )(?<!\bwas )(?<!\bwere )(?<!\bbe )(?<!\bbeing )(?<!\bgo )(?<!\bcome )(?<!\bpeople )(?<!\bplayers )(?<!\bfriends )\bonline\b"
    r")"
)

#: Material that only exists on the web, asked for by name. "find me tutorials
#: on rust async" is an instruction to go and find them, not a request for the
#: model's impression of what tutorials might exist.
_WEB_MATERIAL = re.compile(
    r"(?i)\b(?:find|get|fetch|dig\s+up|pull\s+up|show)\s+(?:me\s+)?"
    r"(?:some\s+|a\s+few\s+|the\s+|any\s+)?"
    r"(?:\w+\s+){0,2}?"
    r"(?:tutorials?|guides?|documentation|docs|examples?|articles?|papers?|"
    r"blog\s*posts?|repos?|repositories|libraries|packages?|videos?|courses?|"
    r"benchmarks?|reviews?|comparisons?|alternatives|sources?|links?)\b"
)

#: "Find information about solar panel recycling", "find me evidence for and against homework": his own files and notes
#: are not on the web.
_INFORMATION_ASKED = re.compile(
    r"(?i)^(?:(?:please|can\s+you|could\s+you|ok(?:ay)?|hey|and|also|now)[\s,]+)*(?:find|dig\s+up|gather|collect|look\s+for)\s+"
    r"(?:me\s+)?(?:(?:some|any|more|the\s+latest|the|good|reliable|recent)\s+)*(?:information|info|evidence|facts|statistics|stats|"
    r"figures|research|studies|news)\s+(?:on|about|for|regarding|that|showing|behind)\s+(?!(?:me|myself|us|my|our|this|that|"
    r"these|those|it)\b)(?![^.?!]*\b(?:in|from|inside)\s+(?:my|our|the|this|these|those)\s+(?:\w+\s+)?(?:files?|notes?|folders?|"
    r"documents?|chats?|conversations?|emails?|inbox|memory|calendar|photos?)\b)")

#: A request for a locator of published evidence. Answered from memory on
#: 2026-10-24, "Give me the URL of the official study that proves coffee cures
#: cancer" led with a journal link and an author-year citation nobody had opened.
#: Only web-locator nouns count: "give me examples of irony" stays conversation.
_SOURCE_REQUEST = re.compile(
    r"(?i)(?:\b(?:give|send|share|provide|find|get|show|need|want)\s+(?:me\s+|us\s+)?"
    r"(?:the\s+|a\s+|an\s+|some\s+|any\s+)?(?:\w+\s+){0,2}?"
    r"|\b(?:what|where)(?:'s|\s+is|\s+are|\s+can\s+i\s+find)\s+(?:the\s+)?(?:\w+\s+)?)"
    # The noun must lead straight into what it locates: "a study plan" and
    # "sources of vitamin D" are not requests for a citation.
    r"(?:(?:urls?|links?|citations?|references?|stud(?:y|ies)|papers?|websites?|web\s*pages?)\s+"
    r"(?:of|for|to|on|about|that|showing|proving|proves|behind|from|which|where)\b"
    r"|sources?\s+(?:for|behind|that|showing|proving|of\s+(?:the|this|that|a|an)\b))"
)
#: HAYAT's own things: "send me the link to the file you just made".
_LOCAL_OBJECT = re.compile(
    r"(?i)\b(?:to|for|of)\s+(?:my|your|the|this|that)\s+"
    r"(?:file|folder|document|draft|report|artifact|chat|conversation|screenshot|image|download)s?\b"
    r"|\byou\s+(?:just\s+)?(?:made|created|saved|wrote|generated)\b"
)

# A request to verify a claim needs evidence even when the claim itself is
# timeless. Letting the conversational model "fact-check" from memory made a
# plausible answer look verified without any source having been consulted.
_FACT_CHECK = re.compile(
    r"(?i)^(?:please\s+|can\s+you\s+|could\s+you\s+|would\s+you\s+)*"
    r"(?:fact[ -]?check|verify|check\s+(?:whether|if)|is\s+it\s+true\s+that)\b"
)
# "Was the moon landing fake?" and "is climate change a hoax?" are claims to
# check against the record, not opinions for the model to recall. A request
# ("can you make a fake ...") is not a question about a claim.
_RUMOUR_QUESTION = re.compile(r"(?i)^(?:is|was|were|are|did|does|do|has|have)\b(?!\s+(?:you|u)\b)")
_RUMOUR = re.compile(
    r"(?i)\b(?:hoax(?:es)?|faked?|staged|conspirac\w*|cover[- ]?ups?|inside job|false flag|myths?|debunked|"
    r"psyop|chemtrails?|flat earth|earth (?:is |really )?flat|really (?:happen(?:ed)?|real|true))\b")
# Tax rates, brackets and deadlines change by law; a model's memory of them is
# a past year's figure. Answered from the authority's current pages instead.
_TAX_RULE = re.compile(
    r"(?i)\b(?:tax(?:es)?\s+(?:rates?|brackets?|slabs?|deadlines?|due dates?|thresholds?|exemptions?|limits?)|"
    r"(?:sales|income|property|gst|vat|capital gains|estate|franchise|payroll|state|excise)\s+tax(?:es)?|gst rates?)\b")
_REPORTED_CLAIM = re.compile(r"(?i)^i (?:heard|read|saw)\b.+\b(?:is (?:it|that|this) true|can you verify|fact[ -]?check)\b")
_INCUMBENT = re.compile(
    r"(?i)^who (?:is|are) (?:the )?(?:current )?(?:president|prime minister|chancellor|"
    r"governor|foreign minister|finance minister|secretary.general|ceo|chairperson) (?:of|in|at|for)\b")
_CURRENT_METRIC = re.compile(
    r"(?i)\b(?:federal funds (?:target (?:range|rate)|rate)|fed (?:interest |policy )?rate|"
    r"(?:us|u\.s\.|uk|india|pakistan|eurozone) (?:inflation|unemployment|policy interest) rate)\b"
    # "What are the current savings account rates?" named no metric of the list and was answered from memory. The
    # owner's own ("my current rate") is not on the web, and "current yield" alone is a term.
    r"|(?<!\bmy\s)(?<!\byour\s)(?<!\bour\s)(?:\bthe\s+(?:current|going)\s+(?:[\w'%-]+\s+){0,4}?|\bcurrent\s+(?:[\w'%-]+\s+){1,4}?)"
    r"(?:rates?|yields?|apy|apr|minimum\s+wage|tax\s+brackets?|(?:world\s+)?rankings?|fares?|tariffs?|fees?|limits?|"
    r"champions?|record(?:\s+holder)?|version\s+of)\b")

#: Subjects whose true value changes faster than any training run. A model
#: asked for one of these does not know it is out of date.
_VOLATILE_SUBJECT = re.compile(
    r"(?i)\b(?:"
    r"weather|forecast|temperature\s+(?:in|outside|today)|"
    r"price|prices|pricing|cost\s+of|"
    r"stock|share\s+price|exchange\s+rate|market\s+cap|"
    r"score|scores|standings|fixtures?|(?:who|which\s+(?:[\w'’-]+\s+){1,2}?|what\s+(?:team|country|club|side|film|movie|book|song))\s*\bwon|who\s+(?:is\s+winning|scored|beat)|"
    r"news|headlines?|"
    r"release\s+date|released\s+yet|out\s+yet|changelog|release\s+notes|"
    # "is github down?" asks about a service; "the rent is going up" (inside a story) does not (live, 2026-11-12).
    r"(?:^|[.!?]\s+)is\s+[\w.-]+\s+(?:down|offline|up\s+(?:right\s+now|now|again))\b|outage|status\s+page|"
    r"trending|top\s+stories"
    r")\b"
)

#: What something costs: "how much is a return flight to Rome?", "how much does it cost to rent a car in Paris?".
_HOW_MUCH = re.compile(r"(?i)\bhow\s+much\s+(?:is|does|are)\s+(?P<of>(?:(?:a|an|the)\s+)?\w+.*)")
#: What is asked about, whatever the verb: "how much would the cheaper one cost me?", "what do they charge?".
_ASKED_OF = re.compile(r"(?i)\b(?:how\s+much|what)(?:['’]s|\s+(?:money\s+)?(?:is|are|does|do|did|can|could|would|will|should))\s+(?P<of>\S.*)")
#: What is left of his own money or stock: his figures, on no web page.
#: "The difference" of figures at hand, never "the difference between the price of gold and silver" or "the total population".
_WHAT_IS_LEFT = re.compile(r"(?i)^(?:(?:still|actually|then|now)\s+)?(?:(?:left(?:\s*over)?|remaining)\b|(?:the\s+)?(?:rest|remainder|"
                           r"left\s*overs?|balance|difference|total|sum)\b(?=\W*$|[?.!,;:]|\s+(?:per|a|an|each|every|then|now|if|after|before|when|once|"
                           r"so\s+far|left|altogether|in\s+(?:total|all)|going\s+to|be|come|for\s+(?:each|both|all|it|them|us|me|everyone|the\s+(?:two|three|four))|"
                           r"(?:of|between)\s+(?:it|them|these|those|both|all|each|the\s+(?:two|three|four|first|last|others?)))\b))")
#: Something only the conversation names: "each one", "it", "those two", "the cheaper one". The figures are there, or
#: the topic names it (", about the PlayStation 5", app/topics.anchor). "It costs to rent ..." names what it costs.
_POINTS_BACK = re.compile(
    r"(?i)^(?:(?:each|every|both|either|neither|any|all)\b|(?:it|that|this|they|them|these|those|one|you)\b|"
    r"the\s+(?:\w+\s+){0,2}ones?\b|the\s+(?:other|others|first|second|third|last|former|latter|two|three)\b)")
#: The same words when no thing's own name follows them: "each", "each one", "both per week", "the second one".
_POINTS_ALONE = re.compile(
    r"(?i)^(?:(?:each|every|both|either|neither|any|all|it|that|this|they|them|these|those|one)(?:\s+ones?)?|the\s+(?:\w+\s+){0,2}ones?|"
    r"the\s+(?:other|others|first|second|third|last|former|latter|two|three))\b"
    r"(?=\W*$|[?.!,;:]|\s+(?:per|a|an|each|for|if|in|and|or|at|with|when|then|now|after|before|over|by|altogether|together|"
    r"of\s+(?:it|them|these|those|both|the\s+(?:two|three|four|others?)))\b)")
_COSTS_TO_DO = re.compile(r"(?i)^it\s+(?:(?:usually|normally|typically|generally|really|actually)\s+)?(?:cost\s+)?"
                          r"(?:me\s+|us\s+|you\s+)?to\s+[a-z]+")
_THE_PRICE_OF = re.compile(r"(?i)^(?:the\s+)?(?:\w+\s+){0,2}(?:prices?|costs?|pricing|rates?|fees?)\s+(?:of|for)\s+")
#: The subject a follow-up was read with through its topic.
_NAMED_BY_TOPIC = re.compile(r"(?i),\s+about\s+\S")


def asks_about_what_is_in_view(text: str) -> bool:
    """Whether the message asks the price or amount of something only the conversation names.

    "How much does each one cost per GB?" after two phone plans he had just typed out, and "how much is left for food
    per day if the trip is 7 days?", were sent to web research and came back as scraps of pages on eSIMs and travel
    formulas (field exam, 2026-12-09): the figures were in the conversation.
    """
    match = _ASKED_OF.search(text)
    if match is None:
        return False
    if _WHAT_IS_LEFT.match(match["of"]):
        return True
    if priced := _THE_PRICE_OF.match(match["of"]):                         # "what's the price of each per week?", not "of one bitcoin"
        return bool(_POINTS_ALONE.match(match["of"][priced.end():])) and not _NAMED_BY_TOPIC.search(match["of"])
    of = match["of"]
    return bool(_POINTS_BACK.match(of)) and not (_COSTS_TO_DO.match(of) or _NAMED_BY_TOPIC.search(of))


def asks_what_it_costs(text: str) -> bool:
    """Whether the message asks what something it names costs, which changes and is looked up."""
    return bool(_HOW_MUCH.search(text)) and not asks_about_what_is_in_view(text)


#: What a thing is, or how two things differ: "what is the difference between weather and climate?", "how is weather
#: different from climate?", "what does market cap mean?", "what is an exchange rate?".
_DEFINITION = re.compile(
    r"(?i)^(?:(?:so|and|but|ok(?:ay)?|hey|hayat|jarvis|then|also)[\s,]+)*(?:"
    r"(?:what(?:'s|’s|\s+is|\s+are)|explain|describe|tell\s+me)\s+(?:the\s+)?(?:main\s+|key\s+|real\s+|basic\s+)?"
    r"(?:differences?|distinctions?)\s+between\s+\S"
    r"|how\s+(?:is|are|does|do)\s+(?:an?\s+)?\w[\w' -]{0,40}?\s+(?:differ|different)\s+from\s+\S"
    r"|what\s+(?:does|do)\s+(?:the\s+)?(?:(?:word|term|phrase)\s+)?[\"'“‘]?\w[\w' -]{0,40}?[\"'”’]?\s+mean\b"
    r"|what\s+is\s+meant\s+by\s+\S"
    r"|(?:define|what(?:'s|’s|\s+is)\s+the\s+(?:definition|meaning)\s+of)\s+\S"
    # The term alone: "what is a stock?". "What is a good stock to buy?" asks for a pick, which changes.
    r"|what(?:'s|’s|\s+is|\s+are)\s+an?\s+(?!(?:good|best|better|cheap\w*|safe\w*|top|great|reliable|recommended|"
    r"popular|hot)\b)[\w'-]+(?:\s+[\w'-]+){0,2}\s*[?.!]?\s*$"
    r")")
#: A value of a changing thing names the thing in particular: "the weather in Paris", "the price of gold", "Apple's
#: stock", "tomorrow", "in 2026" (and the present-tense words of `_PRESENT_MARKER`).
_PARTICULAR = re.compile(
    r"(?i)\b(?:weather|forecasts?|temperatures?|prices?|pricing|costs?|stocks?|shares?|rates?|cap|scores?|standings|"
    r"fixtures?|news|headlines?|release\s+date|changelog|release\s+notes|outages?|status\s+page)\s+"
    r"(?:in|at|for|of|near|around|on|from|about|over|across|this|next|last|today|tonight|tomorrow|now|yesterday)\b"
    r"|\b(?:tomorrow|tonight|yesterday|this\s+(?:weekend|morning|afternoon|evening)|(?:next|last)\s+(?:week|weekend|"
    r"month|year|night|season|match|game))\b|\b(?:19|20)\d\d\b"
    # The price of something named: "gold price and silver price". "The difference between price and value" names none.
    r"|\b(?!(?:a|an|the|its|their|his|her|our|your|my|this|that|these|those|and|or|between|is|are|was|were|be|of|on|"
    r"in|for|to|by|with|about|what|why|how|does|do|did|per|at|from|as|than|vs|versus|mean|means|define)\b)[a-z][\w-]*\s+"
    r"(?:prices?|pricing|costs?)\b")
_NAMED_VALUE = re.compile(
    r"\b[A-Z][\w.&-]*(?:'s|’s)?\s+(?i:weather|forecasts?|temperatures?|prices?|stocks?|shares?|share\s+price|"
    r"scores?|news|headlines?|release\s+date|outages?)\b")
#: A second question after the first: "..., and which one is better right now?".
_SECOND_QUESTION = re.compile(
    r"(?i)[.?!;]\s+\S|,?\s+(?:and|or|but|also|then)\s+(?:what|which|who|whom|when|where|why|how|is|are|was|were|does|"
    r"do|did|can|could|will|would|should)\b")


def asks_for_a_definition(text: str) -> bool:
    """Whether the message only asks what something is or how two things differ, and names no value of either.

    What weather and climate are, and how they differ, holds for years, so the brain answers it from what it knows.
    The volatile-subject rule below looks only when a value is asked, and a value names the thing in particular:
    "the weather in Paris", "the price of gold and silver", "Bitcoin's price now", or a second, current question.
    How the answer should look ("In two sentences:") is read past.

    Real start, 2026-12-13: "In two sentences: what is the difference between weather and climate?" was sent to a
    deep research job for the word "weather" and answered about two minutes later, while "Can you explain the
    difference ...?" already went to the brain.
    """
    value = without_answer_form(" ".join(str(text or "").split()))
    if not _DEFINITION.match(value) or _SECOND_QUESTION.search(value.rstrip(" ?.!")):
        return False
    opening = value[:1].lower() + value[1:]  # the capital that opens the sentence names nothing
    return not (_PARTICULAR.search(value) or _PRESENT_MARKER.search(value) or _NAMED_VALUE.search(opening))


#: Records and counts that change as things are discovered, built or earned. Asked "which planet has the most
#: moons?", the brain answered Saturn (146) in one run and Jupiter (95) in the next; sources said Saturn, 274+
#: (live, 2026-11-07). A model cannot know such a number is out of date, so these are looked up.
_CHANGING_RECORD = re.compile(
    r"(?i)\b(?:"
    r"how\s+many\s+(?:confirmed\s+|known\s+|discovered\s+|recorded\s+|named\s+)?"
    r"(?:moons|exoplanets|planets\s+outside|satellites\s+in\s+orbit|species|subscribers|followers|users|employees|"
    r"members\s+states?|countries\s+(?:are\s+)?in)|"
    # Populations change every year, and the brain mixes cities up: "And roughly how many people live there?" after
    # "Canberra" was answered "Roughly 5 million in the metropolitan area", Sydney's figure (live, 2026-11-12).
    # "Are" only where it says where people are: "how many people are going on this trip, counting me?" counted his
    # own trip and became a web search (live, 2026-12-09).
    r"population(?:s)?\s+(?:of|in)|how\s+many\s+(?:people|residents|inhabitants|citizens)\s+"
    r"(?:live|reside|lived|are\s+(?:there\s+)?(?:in|living)\b)|"
    r"(?:the\s+)?most\s+(?:moons|satellites|followers|subscribers|downloaded|streamed|viewed|valuable|populous|"
    r"medals|titles|goals|wins|oscars|grammys)|"
    r"(?:world|all[- ]time|olympic)\s+record|record\s+(?:for|holder)|"
    r"richest|tallest\s+(?:building|skyscraper|tower)|highest[- ]grossing|best[- ]selling|"
    r"fastest\s+(?:supercomputer|computer|production\s+car|car|land\s+speed)|"
    r"largest\s+(?:company|companies|economy|economies|army|airline|bank)|oldest\s+living|"
    r"most\s+(?:valuable|popular)\s+(?:company|companies|brand|app|website|programming\s+language)"
    r")\b"
)

#: What "how much is free now?" and "how hot is it now?" may ask of this computer or this room.
_THIS_COMPUTER = re.compile(r"(?i)\b(?:storage|disk|drives?|ram|memory|battery|cpu|gpu|vram|processor|volume|brightness|screen|monitor|clipboard|downloads?|"
                            r"processes|programs|apps?|windows|tabs|files?|folders?|tasks?|reminders?|alarms?|timers?|room|camera|cameras|wi-?fi|network|devices?)\b")

#: The present tense, said explicitly. On its own this means nothing -- "I'm
#: tired today" -- so it only counts alongside a question about the world.
_PRESENT_MARKER = re.compile(
    r"(?i)\b(?:right\s+now|currently|at\s+the\s+moment|as\s+of\s+(?:today|now)|"
    r"today|tonight|this\s+(?:week|month|year)|these\s+days|"
    r"latest|newest|most\s+recent|up\s+to\s+date|nowadays)\b"
)

#: A feeling or remark about a volatile subject, not a request to look it up.
_OPINION = re.compile(
    r"(?i)^(?:i|we)\s+(?:really\s+|just\s+|kind\s+of\s+)?(?:love|like|hate|enjoy|miss|prefer|adore|dislike)\b"
    r"|^(?:the\s+|this\s+)?weather\s+(?:is|was|has\s+been|looks|feels|seems)\b")

#: The owner's own past: only memory (or the owner) can answer it.
_OWN_PAST = re.compile(
    r"(?i)\b(?:(?:what|where|when|who|how\s+much|how\s+many)\s+(?:did|have|had)\s+i\b|"
    r"^(?:so\s+|and\s+)?(?:did|have|had)\s+i\b)")

#: The owner's own accounts and devices, which no web page can show.
_OWN_ACCOUNTS = re.compile(
    r"(?i)\bmy\s+(?:latest|last|newest|new|recent|unread|current)?\s*(?:e-?mails?|inbox|messages?|texts?|dms?|"
    r"calendar|schedule|appointments?|meetings?|notifications?|voicemails?|missed\s+calls?|chats?)\b")

def about_own_accounts(text: str) -> bool:
    value = " ".join(str(text or "").split())
    from app.accounts_chat import account_request
    return (bool(_OWN_ACCOUNTS.search(value)) or account_request(value) is not None) and not _WEB_VERB.search(value)


#: "Tell me", "show me": the owner as the one asked for, not as one of the people counted.
_ASKED_FOR_ME = re.compile(r"(?i)\b(?:tell|show|give|find|get|send|let|help|remind)\s+(?:me|us)\b")


_LOOKUP_ASKED = re.compile(
    r"(?i)^(?:(?:so|but|and|ok(?:ay)?|hey|hayat|jarvis)[\s,]+)*(?:can|could|would|will)\s+(?:you|u)\s+"
    r"(?:(?:please|maybe|just|quickly|also|actually)\s+)*(?:look\s+up|look\s+into|research|find\s+out(?:\s+about)?|google|"
    r"search\s+(?:(?:the\s+)?(?:web|internet|net|online)\s+)?for|fact[ -]?check|verify|read\s+up\s+on)\s+"
    r"(?P<what>[^?]+?)(?:\s+(?:for\s+me|please|online|on\s+the\s+(?:web|internet)))*\s*\??\s*$")
#: Words that name no subject: "can you look things up?", "can you research companies?" ask what HAYAT can do.
_NO_SUBJECT = frozenset("""a an the any some all every other more new different and or on in of for to from with about online web
internet things thing stuff something anything everything topics topic subjects subject information info details facts people
person companies company businesses websites website sites pages products images pictures photos videos news prices papers
articles books words names places answers data sources""".split())


def asks_to_look_up(text: str) -> bool:
    """Whether "can you look up ...?" names something to look up, rather than asking what HAYAT is able to do.

    "Can you look up the tallest building in Dubai?" was answered with a list of the tools HAYAT has for looking things up
    (9 December 2026).
    """
    asked = _LOOKUP_ASKED.match(" ".join(str(text or "").split()))
    if asked is None:
        return False
    words = re.findall(r"[^\W_][\w'’-]*", asked["what"].lower())
    telling = [word for word in words if word not in _NO_SUBJECT]
    return len(telling) >= 2 or bool(telling) and len(words) >= 3


def counts_the_owner_in(text: str) -> bool:
    """A count that includes the owner or his own people ("counting me", "how many of us", "our team"): his own plans
    and circles are on no web page, so the conversation answers it. "Tell me how many moons..." asks for a count
    he is not part of."""
    # "Who is the US president?" was held for a question about the owner's own people.
    value = re.sub(r"\bUS\b|\bU\.S\.?", " ", " ".join(str(text or "").split())) if str(text or "") != str(text or "").upper() else str(text)
    value = _ASKED_FOR_ME.sub(" ", value)
    # "Our solar system" and "our planet" are everybody's: "Which planet in our solar system has the most moons?" is a
    # count that changes, and is looked up.
    value = re.sub(r"(?i)\bour\s+(?:own\s+)?(?:solar\s+system|galaxy|milky\s+way|planets?|world|universe|earth|sun|moon|sky|"
                   r"species|oceans?|climate|atmosphere|times?|century|era|ancestors)\b", " ", value)
    return bool(re.search(r"(?i)\b(?:me|we|us|our|ours|myself|ourselves)\b", value))


#: Asking about the world, rather than saying something about oneself. Needed
#: because the present-tense rule above is otherwise satisfied by small talk.
_WORLD_QUESTION = re.compile(
    r"(?i)^(?:so\s+|and\s+|but\s+|ok(?:ay)?\s+)?"
    r"(?:what|which|who|whom|whose|when|where|how\s+(?:much|many|old|long|far|fast)|"
    r"is|are|was|were|does|do|did|has|have|can|could|will|would|any)\b"
)

#: The subject is HAYAT or this machine, so the runtime knows and the web does
#: not. "What is your latest version" must never become a web search.
#:
#: A bare "you" cannot go in here, however tempting: "can you look up the
#: weather" is about the weather, and blocking every sentence containing "you"
#: would undo the whole point of this module. So the second group names the
#: predicates that make HAYAT itself the subject -- what it is running, using,
#: or doing -- rather than the pronoun alone.
_PRIVATE_UNKNOWABLE = re.compile(
    r"(?i)\b(?:am I thinking|I'?m thinking (?:of|about)|in my (?:coat |trouser |jacket )?(?:pocket|wallet|purse|head|mind)|"
    r"my (?:card'?s? )?(?:pin|passcode)\b|(?:did|do) I (?:eat|have for (?:breakfast|lunch|dinner)|type|wear)\b|"
    r"parked outside my|my (?:next[- ]door )?neighbou?r'?s (?:middle |first |last )?name|"
    r"(?:in|on) my (?:savings|checking|current|bank) account|"
    r"(?:downstairs|upstairs|next door) from me|(?:near|around|next to) me right now|in my (?:house|room|street) right now)")
_FUTURE_UNKNOWABLE = re.compile(
    r"(?i)\b(?:which|what) (?:number|numbers|ball|balls) will (?:come up|be drawn|win)|\blottery\b[^?]*\bwill\b|"
    r"\b(?:rain|snow|weather|sunny|temperature)\b[^?]*\b(?:a|one|two|\d+) years? from (?:today|now)\b")
_SELF_SUBJECT = re.compile(
    r"(?i)\b(?:your|yours|yourself|hayat'?s?)\b"
    r"|\byou'?re\b"
    r"|\b(?:are|were|do|did|have|has)\s+(?:you|u)\s+"
    r"(?:currently\s+|still\s+|actually\s+)?"
    r"(?:running|using|used|doing|working|loaded|listening|watching|seeing|"
    r"observing|learning|researching|able|got)\b"
    r"|\b(?:this|my)\s+(?:machine|pc|computer|laptop|system)\b"
    r"|\b(?:vram|gpu\s+usage|cpu\s+usage|disk\s+space|ollama)\b"
)
#: A question whose subject is HAYAT's own state, not something it is asked to fetch: "are you sad right now?", "how do
#: you feel now?", "which model is running right now", "what's running in the background?". Its present tense is
#: HAYAT's present, which no web page holds; "are you sad right now?" became a background search (2026-12-08). After
#: "are you" only a state counts: "how are you finding the latest jobs today?" and "are you aware of the latest news?"
#: ask about the world, with HAYAT as the one asked to look.
_STATE = (r"(?:sad|happy|ok|okay|alright|fine|good|well|upset|angry|mad|bored|lonely|tired|sleepy|awake|alive|there|"
          r"here|busy|free|ready|online|conscious|sentient|real|scared|afraid|worried|stressed|excited|hurt)")
_ITS_OWN_STATE = re.compile(
    rf"(?i)\b(?:(?:are|were)\s+(?:you|u)|is\s+hayat)\s+(?:(?:so|still|really|feeling|being)\s+)?{_STATE}\b"
    r"|\b(?:you|u)\s+(?:feel|feeling|felt|thinking|doing|running|working|busy|awake|tired|okay|ok|alright)\b"
    r"|\b(?:model|models|brain|backend|provider|processes|process|tasks|jobs)\s+(?:is|are)\s+"
    r"(?:running|loaded|active|working|in\s+use|being\s+used)\b"
    r"|\b(?:running|happening|going(?:\s+on)?)\s+in\s+the\s+background\b"
)
#: Which release or which model HAYAT is: "what version are you, and which model is answering me right now?" was answered
#: from articles about other companies' models (live audit, 2026-12-20). Only HAYAT's own settings know.
_ITS_OWN_MAKE = re.compile(
    r"(?i)\b(?:version|release|model|llm|brain|ai)\s+(?:are|r)\s+(?:you|u)\b"
    r"|\b(?:model|llm|ai|brain)\s+(?:is\s+)?(?:answering|replying\s+to|responding\s+to|talking\s+(?:to|with)|helping|"
    r"writing\s+to)\s+(?:me|us)\b"
    r"|\b(?:model|llm|ai|who|what)\s+am\s+i\s+(?:talking|speaking|chatting)\s+(?:to|with)\b"
    r"|\b(?:model|llm|ai|what|who)\s+(?:powers?|runs?|is\s+behind|made|built|trained)\s+(?:you|u|hayat)\b")


def about_hayat_itself(text: str) -> bool:
    """Whether a question is about HAYAT itself (its state, feelings, models or background work), not the world."""
    value = " ".join(str(text or "").split())
    return bool(value) and bool(_SELF_SUBJECT.search(value) or _ITS_OWN_STATE.search(value) or _ITS_OWN_MAKE.search(value))

#: Asking whether HAYAT is able to do something, which the registry answers.
#: "Can you search the web?" is a question about HAYAT; "search the web for X"
#: is an instruction. Without this the first one starts a search that answers
#: nothing that was asked.
_CAPABILITY_ASK = re.compile(
    r"(?i)^(?:so\s+|but\s+)?(?:"
    r"(?:can|could)\s+(?:you|u)\b"
    r"|are\s+(?:you|u)\s+able\b"
    r"|do\s+(?:you|u)\s+have\b"
    r"|is\s+it\s+possible\s+for\s+(?:you|u)\b"
    r")[^?]*\?\s*$"
)

# Shared with IntentRouter: routing and the assistant's live-web invariant
# must agree that a punctuation-bearing greeting is still conversation. Match
# the whole message so a question about doing work does not become small talk.
#: When small talk is set: "how are you this evening", "you okay today?",
#: "what's up today?" and "how are you feeling right now?" all became web
#: searches for those words on 2026-10-25.
_WELLBEING_WHEN = (r"(?:\s+(?:today|tonight|now|right\s+now|lately|recently|"
                   r"this\s+(?:morning|afternoon|evening|week)))?")
WELLBEING_QUESTION = re.compile(
    r"(?i)^(?:(?:hi|hey|hello|yo|good\s+(?:morning|afternoon|evening))[,\s.!]+)?"
    r"(?:(?:hayat|my\s+friend|buddy|bro|mate)[,\s]+)?"
    r"(?:how(?:'s| is| are| r)?\s+(?:you|u|ya|it going|things|everything|life)"
    r"(?:\s+(?:doing|going|feeling|holding up))?" + _WELLBEING_WHEN +
    r"|how(?:'?s| is) it going" + _WELLBEING_WHEN +
    r"|(?:are\s+)?(?:you|u)\s+(?:good|okay|ok|alright|doing\s+(?:well|ok(?:ay)?|alright))" + _WELLBEING_WHEN +
    r"|how\s+have\s+(?:you|u)\s+been(?:\s+(?:doing|feeling))?" + _WELLBEING_WHEN +
    r"|how\s+do\s+(?:you|u)\s+feel" + _WELLBEING_WHEN +
    r"|are\s+(?:you|u)\s+(?:okay|ok|alright|well|good)" + _WELLBEING_WHEN +
    r"|how(?:'?s| is| was)\s+(?:your|ur)\s+(?:day|night|morning|evening|weekend)(?:\s+(?:going|been))?(?:\s+today)?"
    r"|(?:what'?s up|whats up|wassup|wazzup|sup)" + _WELLBEING_WHEN + r")"
    r"(?:[,\s]+(?:hayat|my\s+friend|buddy|bro|mate))?"
    r"[\s,?.!]*$"
)


def is_wellbeing_question(text: str) -> bool:
    """A whole wellbeing question, with the router's address/spelling cleanup.

    The final network requirement check must read "HAYAT, hw r u today ?"
    the same way as routing. An explicit search wrapper is retained.
    """
    from app.intent.normalize import normalize

    value = normalize(str(text or "").replace("\u2019", "'")).text
    return WELLBEING_QUESTION.fullmatch(value) is not None


#: Small talk that happens to carry a time word. Matched before anything else.
_SMALL_TALK = re.compile(
    r"(?i)^(?:hi|hey|hello|yo|thanks|thank\s+you|ty|ok(?:ay)?|cool|nice|sure|"
    r"good\s+(?:morning|afternoon|evening|night)|see\s+you|bye|goodbye|"
    r"i'?m\s+\w+|im\s+\w+|i\s+am\s+\w+|"
    r"how\s+(?:are|r)\s+(?:you|u)|how'?s\s+it\s+going)"
    r"\b[^?]*$"
)

#: Wrappers to strip so the search provider receives the subject, not the
#: instruction. Ordered longest-first so "search the web for" beats "search".
_QUERY_PREFIX = re.compile(
    r"(?i)^(?:please\s+|can\s+you\s+|could\s+you\s+|would\s+you\s+|go\s+and\s+|go\s+)*"
    r"(?:google|search\s+(?:the\s+)?(?:web|internet|online|net)(?:\s+(?:for|about))?|"
    r"search\s+(?:for|about)|search|"
    r"look\s+(?:this|that|it)\s+up|look\s+up|"
    # "look all ways to make money ..." was searched with its "look", and a dictionary page for "look" came back as
    # evidence (live chat, 2026-11-11).
    r"look\s+(?:again\s+)?(?:(?:but\s+)?deeper\s+)?(?:into|at|for|around)|"
    r"look(?!\s+(?:it|this|that)\b)(?:\s+again)?(?:\s+(?:but\s+)?deeper)?|"
    r"tell\s+me(?:\s+about)?|i\s+want\s+to\s+know(?:\s+about)?|"
    r"browse\s+(?:for|the\s+(?:web|internet))|"
    r"web\s+scrape|scrape|crawl|"
    r"find(?:\s+me)?|fetch(?:\s+me)?|get(?:\s+me)?|show(?:\s+me)?|dig\s+up|pull\s+up|"
    r"research|fact[ -]?check|verify|check\s+(?:whether|if)|is\s+it\s+true\s+that|check)(?:\s*:\s*|\s+)"
)

_QUERY_SUFFIX = re.compile(
    r"(?i)\s+(?:on\s+the\s+(?:web|internet)|online|for\s+me)\s*[.?!]*$"
)


#: A question that brings its own numbers is a calculation, not a lookup. "A
#: shop buys a jacket for $80, marks it up 50%, then sells it at 20% off the
#: marked price. What is the profit?" was sent to web research because it says
#: "price", and came back with snippets about profit margins instead of $16.
_QUANTITY = re.compile(r"(?<![\w.])[$€£₹]?\d[\d,]*(?:\.\d+)?\s*%?")
_COMPUTE_CUE = re.compile(
    r"(?i)\b(?:profit|loss|total|sum|average|percent(?:age)?|interest|discount|off|mark(?:s|ed)?\s+(?:it\s+)?up|"
    r"markup|sells?|sold|buys?|bought|costs?|pays?|earns?|saves?|invests?|how\s+much|how\s+many|calculate|"
    r"compute|multipl(?:y|ied)|divided?|plus|minus|times|per\s+(?:hour|day|week|month|year|item|unit)|"
    r"after\s+\d+\s+(?:days?|weeks?|months?|years?))\b|%"
)

#: The time or date here, which this computer's clock knows. "What time is it
#: right now?" started a web search because "right now" marks a live question.
#: A time somewhere else ("what time is it in Tokyo") still goes to the web.
_LOCAL_CLOCK = re.compile(
    r"(?i)^(?:so\s+|and\s+|ok(?:ay)?\s+|hey\s+)?(?:"
    r"what(?:'s|\s+is)\s+the\s+(?:time|date|day(?:\s+of\s+the\s+week)?)(?!\s*(?:-\s*)?(?:difference|zone|gap|offset|change))|"
    r"what\s+time\s+is\s+it|"
    r"what\s+(?:day|date)\s+is\s+(?:it|today)|what(?:'s|\s+is)\s+today'?s\s+date|"
    r"what\s+day\s+of\s+the\s+week\s+is\s+it)\b"
    # Another day or place is not the clock here: "what is the date of the Battle of Hastings?" and "what time is it on the East Coast?"
    # were answered with the time on this computer (2026-12-24).
    r"(?!\s+(?:of|on|you|we|i|he|she|they|when|where|that|there|over|after|before|until|till|between|with|to|for(?!\s+(?:me|us)\b))\b)"
)
# "What's the time difference between London and Lisbon?" was answered with the time here (live stress test,
# 2026-11-15): two places, or another place, are not this computer's clock.
_ELSEWHERE = re.compile(r"(?i)\b(?:in|at)\s+(?!my\b|here\b|the\s+moment\b)[a-z]|\bbetween\s+\w+|\bvs\.?\s|\bversus\b")


#: Analysing figures the question supplies: a forecast, a trend or an outlier in a series given in full.
_ANALYSIS_CUE = re.compile(
    r"(?i)\b(?:forecast\w*|predict\w*|projection|extrapolat\w*|trend\w*|anomal\w*|outliers?|median|mean|standard\s+"
    r"deviation|variance|correlat\w*|regression|estimate|next\s+(?:\w+\s+){0,2}(?:quarters?|months?|years?|weeks?|days?|"
    r"values?|numbers?|terms?|readings?|points?)|which\s+(?:reading|value|number|point|day|month|quarter)s?)\b")


def is_self_contained_calculation(value: str) -> bool:
    """The numbers needed are in the question, so the answer is worked out, not looked up.

    A whole series counts too: "Here are 24 quarterly sales figures ... Forecast the next three quarters" was sent to
    web research for the words "sales figures" and answered about "consecutive numbers" (red-team audit,
    2026-11-22). Five or more figures and a forecast, trend or outlier question is analysis of the data given.
    """
    quantities = len(_QUANTITY.findall(value))
    return (quantities >= 2 and bool(_COMPUTE_CUE.search(value))) or (quantities >= 5 and
                                                                       bool(_ANALYSIS_CUE.search(value)))


def is_local_clock_question(value: str) -> bool:
    """A question about the time or date here, answered from this computer's clock."""
    return bool(_LOCAL_CLOCK.match(value)) and not _ELSEWHERE.search(value)


#: Words that only say "go and look": "do some research about", "look online for", "find out online", "I need you to look
#: up information for", "research this for me:". What follows is what he asked, and stays whole. A rule that kept only
#: what came after the first "for" or "about" searched "Look up the best laptop for video editing" as "video editing",
#: "what Spotify charges for a family plan" as "a family plan", and "what a solid state battery is, what it's good for
#: and what still holds it back" as "and what still holds it back", which found song lyrics (live, 9 December 2026).
_ON_THE_WEB = r"(?:\s+(?:on|from|across|over|through)\s+the\s+(?:web|internet|net)|\s+online)"
#: "Hey, can you please", "I need you to", "go and": said before telling him to look.
_ASKED_NICELY = re.compile(
    r"(?i)^(?:(?:please|kindly|ok(?:ay)?|hey|so|now|then|and|also|just|maybe|quickly|hayat|jarvis)[\s,]+|"
    r"(?:can|could|would|will)\s+(?:you|u)\s+|i(?:\s+would|['’]d)?\s+(?:need|want|like)\s+(?:you\s+)?to\s+|"
    r"let['’]?s\s+|go\s+(?:and\s+)?)+(?=(?:look|search|find|check|dig|browse|research|google|do\s|run\s|make\s|fact|verify|"
    r"fetch|get|show|tell)\b)")
_GO_AND_LOOK = re.compile(
    r"(?i)^(?:"
    r"(?:do|run|make)\s+(?:(?:some|more|a|the|quick|little|bit|of|deep|proper|thorough)\s+){0,4}(?:(?:web|online|internet)\s+)?"
    r"(?:research|search(?:es)?|digging|reading)(?:" + _ON_THE_WEB + r")?(?=\s+(?:on|about|into|for|regarding|to\s+find)\b)|"
    r"(?:look|search|find|check|dig|browse|research)(?:\s+(?:out|up|around))?(?:\s+(?:this|that|it))?(?:\s+me)?" + _ON_THE_WEB + r"|"
    r"(?:look|find|search)\s+(?:out|up)(?=\s)|research(?=\s*,)|research\s+(?:this|that|it)(?=\s+(?:for\s+me|online)\b|\s*:)|"
    r"(?:look|search)\s+(?:this|that|it)\s+up(?=\s+for\s+me\b|\s*[:,]))(?:\s*[:,]\s*|\s+)")
#: What may stand between that and the subject: "for me:", "some information about", "and tell me".
_ABOUT_IT = re.compile(
    r"(?i)^(?:(?:for\s+me|please)\s*[:,-]?\s*)?(?:and\s+(?:tell\s+me|find\s+out|see|check|let\s+me\s+know)\s+)?"
    r"(?:(?:for|about|on|into|regarding|to\s+find(?:\s+out)?)\s+(?=\S))?"
    r"(?:(?:(?:some|any|more|all(?:\s+the)?|the)\s+)?(?:information|info|details|facts|material|something|stuff|things)\s+"
    r"(?:on|about|for|regarding|concerning)\s+)?")
#: "All things about jobs in market": the subject is what follows.
_ALL_ABOUT = re.compile(r"(?i)^(?:(?:all|some|any|more)(?:\s+the)?\s+)?(?:things|stuff|information|info|something)\s+"
                        r"(?:about|on|regarding)\s+(?=\S)")
#: Left over when he named nothing to look for: "look this up online".
_NOTHING_NAMED = re.compile(r"(?i)^(?:(?:it|this|that|them|these|those|online|up|web|internet|the|on|for|me|please)\s*)*$")
_QUESTION_AFTER_COLON = re.compile(
    r"(?i)^[^:?]{2,60}:\s+(?P<question>(?:who|what|which|when|where|why|how|is|are|was|were|do|does|did|can|could|will|would|"
    r"should|has|have)\b.+\?)\s*$")
_LEANS_ON_CONTEXT = re.compile(r"(?i)\b(?:it|its|they|them|their|this|that|these|those|he|him|his|she|her|there|one|ones)\b")


def clean_query(text: str) -> str:
    """The subject of the request, with the "go and look" wrapper removed.

    Searching for the literal sentence works, but it works less well: the verb
    and the politeness are noise to every provider in the chain. Kept separate
    and tested so a bad strip shows up as a bad query rather than as a
    mysteriously poor result set.
    """
    value = " ".join(str(text or "").strip().split())
    stripped = value
    # "Search the internet and find out about the causes of ..." holds two of them.
    for _ in range(3):
        bare = _ASKED_NICELY.sub("", stripped, count=1)
        shorter = _GO_AND_LOOK.sub("", bare, count=1)
        if shorter == bare:
            shorter = _QUERY_PREFIX.sub("", bare)
        if shorter != bare:
            shorter = _ABOUT_IT.sub("", shorter, count=1)
        if shorter == stripped or len(shorter.strip(" .,;:!?")) < 3 or _NOTHING_NAMED.match(shorter.strip(" .,;:!?")):
            break
        stripped = shorter
    stripped = _ALL_ABOUT.sub("", stripped, count=1)
    asked = _QUESTION_AFTER_COLON.match(stripped)
    if asked and stripped != value and not _LEANS_ON_CONTEXT.search(asked["question"]):
        stripped = asked["question"]           # "... for my trip: is the Louvre open on Mondays?"
    stripped = _QUERY_SUFFIX.sub("", stripped).strip(" .,;:!?")
    # Never hand back an empty or near-empty query. "look it up" on its own
    # strips to nothing, and an empty search is worse than a literal one.
    return stripped if len(stripped) >= 3 else value.strip(" .,;:!?") or value


_UNNAMED_EVENT = re.compile(
    r"(?i)^\s*(?:so|and|hey|ok(?:ay)?)?[\s,]*(?:who|which\s+(?:team|side|player|fighter))\s+"
    r"(?:won|lost|scored|is\s+winning|was\s+winning|beat)\b(?P<rest>.*)$")
_EVENT_NOUN = re.compile(r"(?i)\b(?:match|game|fight|bout|race|final|derby|tie|series)\b")
_GENERIC_EVENT_WORDS = frozenset(
    "the a an that this last night nights yesterday yesterday's today today's tonight tonight's night's morning "
    "evening afternoon earlier match game fight bout race final derby tie series big s in on at of it was who won "
    "finally actually so and then".split())
CLARIFY_EVENT = ("Which match do you mean? Tell me the teams, the sport or the competition -- for example "
                 "\"who won Arsenal vs Chelsea last night\" -- and I'll look up the result for that date.")


def unnamed_event(text: str) -> str | None:
    """The question to ask back when a result is asked for without naming the event.

    "Who won the match last night?" gave a year-old Chiefs result, and after
    stale results were filtered, dictionary entries for "won": no search can
    answer it. Any naming word ("the lakers game", "the IPL final") makes it
    a search again, however it is capitalised.
    """
    match = _UNNAMED_EVENT.match(" ".join(str(text or "").split()).rstrip(" ?.!"))
    if not match or not _EVENT_NOUN.search(match["rest"]):
        return None
    words = re.findall(r"[a-z0-9][a-z0-9'-]*", match["rest"].lower())
    if any(word not in _GENERIC_EVENT_WORDS for word in words):
        return None
    return CLARIFY_EVENT


#: Whether something about the world is still so: "is Tim Cook still the CEO of Apple?", "does Google still sell the Pixel
#: tablet?", "is Blockbuster still in business?". The brain knows how it was when it was trained; the question is whether
#: that changed (2026-12-21). The owner's own people, plans and things are asked of them, never searched.
_STILL_SO = re.compile(
    r"(?i)^\s*(?:(?:and|so|but|hey|hi|ok(?:ay)?|wait|hmm+|btw|by\s+the\s+way)[,\s]+)*(?:is|are|does|do|has|have|can|was|were)\s+"
    r"(?!(?:it|this|that|these|those|he|she|they|there|you|we|i|my|your|our|his|her|their|its|hayat|"
    r"(?:any|some|every|no)(?:one|body|thing)?)\b)(?P<who>.{2,70}?)\s+still\s+(?P<what>.+?)[\s?.!]*$")
_STILL_PUBLIC = re.compile(
    r"(?i)^(?:(?:the|a|an|not)\s+)?(?:(?:acting|current|main|head|first|vice|deputy)\s+)?(?:ceo|cto|cfo|chair(?:man|woman|person)?|president|"
    r"prime\s+minister|pm|chancellor|king|queen|pope|mayor|governor|minister|secretary|senator|leader|owner|captain|coach|"
    r"manager|host|champions?|record)\b|"
    r"^(?:alive|dead|in\s+business|around|available|for\s+sale|sold|sell\w*|mak(?:e|es|ing)|made|produc\w+|manufactur\w+|"
    r"support\w*|get(?:ting)?\s+(?:\w+\s+)?(?:updates|support)|updated|maintained|legal|illegal|banned|allowed|in\s+force|valid|"
    r"operat\w+|on\s+(?:air|tv|netflix|strike)|streaming|at\s+war|in\s+(?:charge|office|power|prison|jail|orbit|production|"
    r"the\s+(?:eu|nato|g7|g20|premier\s+league|lead))|own(?:s|ed)?\b|belong\w*|offer\w*|exist\w*|"
    r"the\s+(?:world'?s\s+)?(?:biggest|largest|tallest|richest|fastest|most|best|highest|longest|oldest|number\s+one|only)|"
    r"part\s+of|a\s+(?:member|thing))\b")
#: What only makes sense of someone named in full: a first name alone is a friend of the owner's.
_STILL_OF_A_PERSON = re.compile(r"(?i)^(?:married|dating|together|with|work\w*\s+(?:at|for)|play\w*\s+for|living\s+in|liv\w*\s+in)\b")
_STILL_THERE = re.compile(
    r"(?i)^\s*(?:(?:and|so|but|hey|ok(?:ay)?)[,\s]+)*(?:is|are)\s+there\s+still\s+(?:an?\s+|any\s+|the\s+)?(?:\w+\s+){0,3}?"
    r"(?:war|conflict|fighting|strikes?|ban|restrictions?|curfew|lockdown|shortage|outbreak|wildfires?|protests?|sanctions?|"
    r"tariffs?|tickets?)\b")


def asks_if_still_so(text: str) -> bool:
    """"Is X still Y?" about something public that may have changed since the brain was trained."""
    value = " ".join(str(text or "").split())
    if _STILL_THERE.match(value):
        return True
    found = _STILL_SO.match(value)
    if found is None:
        return False
    who = found["who"].strip()
    # "The gym", "the shop": which one is not said, and a search for "the gym still open" finds a stranger's.
    from app.followup_question import is_place

    unnamed = (re.fullmatch(r"[Tt]he\s+(?!(?:pope|king|queen|president|euro|eu|un|bbc|iphone|louvre)\b)[a-z]+", who)
               and not is_place(who))
    if _STILL_PUBLIC.match(found["what"]) and not unnamed:
        return True
    return bool(_STILL_OF_A_PERSON.match(found["what"])) and len(who.split()) >= 2 and not unnamed


#: "Good news! I got the job", "bad news: my car broke down": something is told, no news is asked for. All of these went out as web searches
#: (2026-12-24). "Any good news today?" and "tell me some good news" ask.
_TELLS_NEWS = re.compile(
    r"(?i)\bno\s+news\s+is\s+good\s+news\b|\b(?:(?:i|we)(?:'ve|’ve|\s+have)?(?:\s+got|\s+have)?\s+)?(?:(?:some|a\s+bit\s+of|the|very|really|such|no)\s+)*"
    r"(?:good|bad|great|sad|happy|wonderful|amazing|awesome|terrible|awful|excellent|fantastic|exciting|lovely)\s+news\b"
    r"(?=\s*(?:[!.,:;—–-]|$|for\s+(?:you|us|me|everyone)\b|about\s+(?:my|our)\b|that\s+(?:i|we)\b))(?:\s+for\s+(?:you|us|me|everyone))?")
_ASKS_FOR_NEWS = re.compile(r"(?i)\b(?:tell|give|show|read|find|search|look|any|what|is\s+there|are\s+there)\b")
#: "Any news from my boss?", "any update from the landlord?": nobody's own people are on a web page.
_NEWS_FROM_HIS_PEOPLE = re.compile(
    r"(?i)\b(?:news|word|updates?|message|reply|answer)\s+(?:from|about|on)\s+(?:my|our)\b|\b(?:news|word|updates?|message|reply|answer)\s+from\s+the\s+"
    r"(?:boss|dentist|doctor|surgery|clinic|hospital|landlord|landlady|school|teacher|bank|lawyer|solicitor|accountant|plumber|electrician|builder|"
    r"mechanic|garage|agency|agent|office|recruiter|client|customer|supplier|neighbou?rs?|insurance|council|embassy|courier|vet|team|kids|family)\b")


def needs_live_web(text: str) -> LiveWebNeed | None:
    """Whether this request cannot be answered honestly without looking.

    Returns the rule that fired and a cleaned query, or None when the request
    is conversation, a question about HAYAT itself, or a question about
    something settled enough that stored knowledge is a fair answer.
    """
    value = " ".join(str(text or "").strip().split())
    if not value:
        return None

    # Guards first. Each of these was a real misfire during development: a
    # greeting that mentioned today, a question about HAYAT's own version, and
    # "can you browse the web?" answered by browsing the web.
    if is_wellbeing_question(value):
        return None
    if _NEWS_FROM_HIS_PEOPLE.search(value) and not _WEB_VERB.search(value):
        return None
    if (told := _TELLS_NEWS.sub("", value).strip(" ,:;.!—–-")) != value.strip(" ,:;.!—–-") and not _ASKS_FOR_NEWS.search(value):
        return needs_live_web(told) if told else None
    # Someone in danger now is answered at once from what the brain knows (call for help, then first aid), never sent
    # to a background search: "My friend collapsed and isn't breathing. What do I do right now?" was (2026-11-15).
    from app.medical_emergency import medical_emergency

    if medical_emergency(value):
        return None
    # A greeting can introduce a real request: "hi, search for today's jobs".
    # Do not let the loose personal-remark guard hide an explicit lookup.
    web_verb = _WEB_VERB.search(value)
    explicit_web_action = web_verb and web_verb.group().strip().casefold() not in {
        "online", "on the web", "on the internet",
    }
    explicit_lookup = (explicit_web_action or _WEB_MATERIAL.search(value)
                       or _SOURCE_REQUEST.search(value) or _FACT_CHECK.match(value))
    if _SMALL_TALK.match(value) and not explicit_lookup:
        return None
    if _CAPABILITY_ASK.match(value) and not _FACT_CHECK.match(value) and not asks_to_look_up(value):
        return None
    # "What version are you, and what's the weather in Oslo right now?": the part about HAYAT is answered from its own
    # facts (app/self_knowledge.py), and only the rest can need a look.
    from app.self_knowledge import without_own_questions

    rest = without_own_questions(value)
    if rest != value:
        return needs_live_web(rest) if rest else None
    if _SELF_SUBJECT.search(value) or _ITS_OWN_MAKE.search(value):
        return None
    # What the owner is thinking, carries or keeps private is on no web page; a search for
    # "what number am I thinking of right now" returned a guessing game as the answer.
    if _PRIVATE_UNKNOWABLE.search(value):
        return None
    # "The article you read earlier" is a question about HAYAT's own record (app/own_history.py);
    # a fresh search answered it with today's pages as if they were the earlier reading.
    from app.own_history import past_action_question, past_reading_topic
    if past_reading_topic(value) is not None or past_action_question(value) is not None:
        return None
    # A lottery draw or the weather a year ahead is on no page yet; searching returned draw archives
    # and today's forecast as if they answered it.
    if _FUTURE_UNKNOWABLE.search(value):
        return None
    # "What did I have for breakfast today?" is about the owner's own past,
    # which the web cannot know; it became a search for "breakfast today".
    if _OWN_PAST.search(value) and not _WEB_VERB.search(value):
        return None
    # "Read my latest email" is about the owner's own accounts, not the web.
    if about_own_accounts(value):
        return None
    from app.dates import date_answer

    if date_answer(value) is not None:  # date arithmetic is answered from the local calendar
        return None
    from app.calendar_facts import calendar_answer

    if calendar_answer(value) is not None:  # "when is Easter 2027?", "the next total solar eclipse": worked out here
        return None
    from app.exact_answers import exact_answer

    if exact_answer(value) is not None:  # "if today is Saturday, what day in 10 days?" is arithmetic
        return None

    if _WEB_VERB.search(value):
        return LiveWebNeed("explicit_web_verb", clean_query(value))
    from app.research.studies import asks_for_studies

    if asks_for_studies(value):                   # "what does the research say about X?": from the studies, not from memory
        return LiveWebNeed("studies", clean_query(value))
    if _WEB_MATERIAL.search(value) or _INFORMATION_ASKED.match(value):
        return LiveWebNeed("web_material_request", clean_query(value))
    if _SOURCE_REQUEST.search(value) and not _LOCAL_OBJECT.search(value):
        return LiveWebNeed("source_request", clean_query(value))
    if _FACT_CHECK.match(value) or _REPORTED_CLAIM.match(value):
        return LiveWebNeed("fact_check_request", clean_query(value))
    if _RUMOUR_QUESTION.match(value) and _RUMOUR.search(value):
        return LiveWebNeed("fact_check_request", clean_query(value))
    if _TAX_RULE.search(value) and not re.match(r"(?i)(?:i|i'm|my|we|our)\b", value):
        from app.research.tax_sources import authorities_for

        if authorities_for(value) or re.search(r"\b(?:20\d\d|current|this year|now)\b", value, re.I):
            return LiveWebNeed("tax_rule", clean_query(value))
    if (re.match(r"(?i)^(?:explain|what are|show me|compare)\b", value)
            and re.search(r"(?i)\b(?:current|latest|recent|eligibility|requirements?|official sources)\b", value)
            and re.search(r"(?i)\b(?:tax obligations|immigration pathways?|H-1B|STEM OPT|O-1|employment-based permanent residence)\b", value)):
        return LiveWebNeed("current_tax_or_immigration", clean_query(value))
    # A named state's business, unemployment, labor, contracting or legal rule: the
    # agency's current page, not a remembered rule from another state or year.
    from app.research.state_agencies import agencies_for as state_agencies

    if not re.match(r"(?i)(?:i|i'm|my|we|our)\b", value) and state_agencies(value):
        return LiveWebNeed("state_rule", clean_query(value))
    if is_self_contained_calculation(value) or is_local_clock_question(value) or world_time_zone(value):
        return None
    # "I love rainy weather" and "the weather is nice today" share an opinion;
    # they ask nothing, and were sent to web research for the word "weather".
    if _OPINION.match(value) and not value.endswith("?"):
        return None
    if ((_INCUMBENT.match(value) or _CURRENT_METRIC.search(value))
            and not re.search(r'\b(?:in|during|since|between)\s+(?:the\s+)?\d{4}\b', value, re.I)
            and not re.match(r'(?i)^(?:explain|define|what (?:is|does).+mean\b)', value)):
        return LiveWebNeed('current_office_or_metric', clean_query(value))
    # A changing subject is looked up when a value of it is asked; what it is, or how two differ, is not a value.
    changing = _VOLATILE_SUBJECT.search(value)
    if changing and re.fullmatch(r"(?i)prices?|pricing|cost\s+of", changing.group()) and asks_about_what_is_in_view(value):
        changing = None
    if changing and _INDOORS.search(value):       # "what's the weather like inside my fridge?" was looked up for 55 seconds (2026-12-24)
        changing = None
    if (changing or asks_what_it_costs(value)) and not asks_for_a_definition(value):
        return LiveWebNeed("volatile_subject", clean_query(value))
    if (_CHANGING_RECORD.search(value) and (_WORLD_QUESTION.match(value) or value.endswith("?"))
            and not re.search(r"(?i)\b(?:should|do|can|must|could)\s+i\b|\bmy\b", value)
            and not counts_the_owner_in(value)):
        return LiveWebNeed("changing_record", clean_query(value))
    if asks_if_still_so(value) and not about_hayat_itself(value) and not counts_the_owner_in(value):
        return LiveWebNeed("still_so", clean_query(value))
    # Advice on his own situation is not a question about the world. A long message about a landlord, a roommate and
    # rent, ending "what would you do first?", was searched because it said "right now" (live, 2026-11-12).
    if _PERSONAL_ADVICE.search(value) and len(re.findall(r"(?i)\b(?:i|i'?m|i'?ve|my|me|mine)\b", value)) >= 2:
        return None
    if _PRESENT_MARKER.search(value) and (_WORLD_QUESTION.match(value) or value.endswith("?")):
        # The weakest rule: a time word is its only evidence of the world. A question about HAYAT's own state is not
        # about the world, and one that names nothing ("was around 96% right now.") has nothing to search for; both
        # are the brain's, with the conversation in view (2026-12-08). A named metric or subject above still looks.
        from app.topics import own_subject_words

        if (about_hayat_itself(value) or _OWN_PEOPLE.search(value) or only_seen_from_there(value) or asks_for_everyday_advice(value)
                or not own_subject_words(_PRESENT_MARKER.sub(" ", value))):
            return None
        return LiveWebNeed("present_tense_world_question", clean_query(value))
    # One value that is another one next year ("what is the ECB interest rate now?", "who is the mayor of London?").
    from app.research.quick_fact import asks_what_changes

    if asks_what_changes(value) and not (_LOCAL_OBJECT.search(value) or _THIS_COMPUTER.search(value) or about_hayat_itself(value)
                                         or asks_for_a_definition(value) or counts_the_owner_in(value)):
        return LiveWebNeed("changing_fact", clean_query(value))
    return None


#: "How is my mum doing today?", "when is my brother's birthday this year?": no page knows the people around the owner (searched until 2026-12-22).
_OWN_PEOPLE = re.compile(
    r"(?i)\bmy\s+(?:(?:little|big|older|elder|younger|best|own|new|old|dear)\s+)?(?:mum|mom|mummy|mother|dad|daddy|father|parents?|wife|husband|partner|girlfriend|boyfriend|fianc[eé]e?|son|daughter|kids?|child(?:ren)?|baby|brothers?|"
    r"sisters?|siblings?|cousins?|uncle|aunt(?:ie)?|nephew|niece|grand(?:ma|pa|mother|father|parents|son|daughter)|in-laws|family|friends?|boss|colleagues?|neighbou?rs?|teacher|roommate|flatmate|dogs?|cats?|puppy|kitten)\b")


#: "What's my heart rate right now?", "is my front door locked?", "how full is the car park at the mall?": the time is the only word of the world in
#: them, and no page knows the answer. They were searched for 25 to 55 seconds, with the private words in the query (live, 2026-12-24).
_QUESTION_OF = (r"^(?:(?:so|and|ok(?:ay)?|hey|well)[,\s]+)?(?:(?:what|where|who|how)(?:['’]s|\s+(?:is|are|was|were))|is|are|was|were|has|have|does|do|did|will|which\s+of|"
             r"(?:how|what|which)\s+[\w'’-]+(?:\s+[\w'’-]+)?\s+(?:is|are|was|were|does|do|will))\s+")
_OWN_SUBJECT = re.compile(
    _QUESTION_OF + r"(?:my|our)\s+(?!(?:rights?|options|chances|odds|obligations|tax(?:es)?|visa|country|city|town|state|region|area|horoscope)\b)"
    r"|" + _QUESTION_OF + r".{0,60}\b(?:in|on|at|inside|under|behind|beside|near|outside|next\s+to|in\s+front\s+of)\s+(?:my|our)\s+(?!(?:country|city|town|state|region|area|time\s*zone|language)\b)"
    r"|^(?:how\s+(?:many|much)\s+.{1,40}?\s+)?(?:do\s+i\s+have(?!\s+to\b)|have\s+i\s+got(?!\s+to\b)|am\s+i\b(?!\s+(?:allowed|eligible|entitled|covered|required|supposed|able|permitted)\b))"
    r"|\bthe\s+[\w'’-]+(?:\s+[\w'’-]+)?\s+(?:that\s+|which\s+)?(?:i|we)\s+(?:(?:just|always|usually|normally)\s+)?(?:take|catch|use|ride|drive|own|bought|ordered|left|parked|made|cooked|planted|go\s+to|work\s+(?:in|at)|live\s+in)\b", re.I)
#: One place nearby without its name: "the concert hall", "the pharmacy on the corner". Which one, only the person knows.
_PLACE_NEARBY = (r"(?:concert\s+hall|hall|mall|gym|library|pharmacy|chemist|supermarket|shop|store|bakery|butcher|cinema|theatre|theater|(?:swimming\s+)?pool|beach|park|playground|"
                 r"car\s+park|parking\s+(?:lot|garage)|office|station|platform|bus(?:\s+stop)?|tram|train|caf[eé]|coffee\s+shop|restaurant|pub|bar|club|church|mosque|temple|bank|post\s+office|"
                 r"clinic|surgery|street|road|lift|elevator|queue|line|laundry|kitchen|bathroom|room|building|entrance|gate)")
_UNNAMED_PLACE = re.compile(
    _QUESTION_OF + rf"(?:it\s+(?:at|in|on|inside)\s+)?(?:the|this|that)\s+(?:\w+\s+)?{_PLACE_NEARBY}(?:\s+(?:at|in|on|near|by|next\s+to|down|around|behind|opposite|across)\s+(?:the|this|that)\s+\w+(?:\s+(?:hall|park|street|road|centre|center))?)?"
    r"\s+(?:(?:still|already|really|very|too|so)\s+)*(?:open|closed|full|empty|busy|crowded|packed|loud|noisy|quiet|late|delayed|running|free|working|broken|clean|warm|cold|on\s+time|right\s+now|now|today|tonight|at\s+the\s+moment|currently|this\s+\w+)\b", re.I)
#: A name, an abbreviation or a number after the first word ("my flight BA117", "the library in Leeds") is something a page can know.
_HAS_A_NAME = re.compile(r"(?<=[\w,;:'’] )(?:[A-Z][a-z'’-]\w*|[A-Z]{2,}\w*|\w*\d\w*)")
_INDOORS = re.compile(r"(?i)\b(?:inside|in)\s+(?:my|the|our|your|this)\s+(?:fridge|freezer|oven|room|bedroom|bathroom|kitchen|living\s+room|house|flat|apartment|car|garage|cellar|basement|attic|office|tent|shed|wardrobe|pocket|bag|head)\b")


def only_seen_from_there(text: str) -> bool:
    """A question about the person's own body, home or things, or about an unnamed place near them: no web page knows it."""
    value = " ".join(str(text or "").split())
    return bool((_OWN_SUBJECT.search(value) or _UNNAMED_PLACE.search(value)) and not _HAS_A_NAME.search(value))


#: "What should I cook tonight with rice, eggs and spinach?", "any ideas for dinner?", "how can I sleep better tonight?": "tonight" says when it is for. The first
#: one was searched for a minute: 43 pages of 19 sites, and "I can't confirm this is from tonight" at the end (live, 2026-12-24).
_EVERYDAY_ADVICE = re.compile(
    r"(?i)^(?:(?:so|and|but|ok(?:ay)?|hey|well|hmm|please|hayat)[,\s]+)*(?:"
    r"(?:what|which)\b[^?]{0,40}?\b(?:should|could|can|shall|might|do)\s+(?:i|we)\s+(?!(?:know|expect|pay|buy|sell|invest|vote|file|travel|fly|go|visit|see)\b)\w+"
    r"|how\s+(?:can|could|do|should|might)\s+(?:i|we)\s+(?:(?:best|better|quickly|easily|finally)\s+)?(?:sleep|fall\s+asleep|relax|unwind|rest|focus|concentrate|stay|stop|wake|calm|cook|make|bake|study|learn|tell|say|deal|cope|plan|"
    r"feel|clean|tidy|organi[sz]e|remember|use\s+up|get\s+(?:better|some|more|rid|over|up|to\s+sleep|motivated|started|through|myself))\b"
    r"|(?:should|shall)\s+(?:i|we)\s+(?!(?:buy|sell|invest|pay|vote|file|travel|fly|visit|refinance|expect)\b)\w+"
    r"|(?:is|was|would)\s+(?:it|this|that)\s+(?:be\s+)?(?:(?:still|really|too|a|an|very)\s+)*(?:(?:good|bad|smart|nice)\s+idea|ok(?:ay)?|fine|wise|better|rude|weird|silly|wrong|late|early|healthy|unhealthy)\s+(?:to|if|for)\b"
    r"|(?:(?:have\s+you\s+got|do\s+you\s+have|got|give\s+(?:me|us))\s+)?(?:any|some|a\s+few)\s+(?:[\w'’-]+\s+){0,2}(?:ideas?|suggestions?|tips?|advice|recipes?|inspiration)\b"
    r"|what(?:['’]s|\s+is)\s+for\s+(?:dinner|lunch|breakfast|tea|supper)\b"
    r"|what(?:['’]s|\s+is|\s+are|\s+would\s+be)\s+(?:a|an|some)\s+(?:[\w'’-]+\s+)?(?:good|easy|quick|nice|fun|simple|healthy|cheap|light|cosy|cozy|romantic|relaxing)\s+"
    r"(?:[\w'’-]+\s+){0,2}?(?:dinner|lunch|breakfast|meal|snack|dish|recipe|dessert|soup|salad|drink|cocktail|way|thing|activity|game\s+to\s+play|workout|exercise|routine|present|gift|surprise|hobby|habit)\b)")
#: What makes it a question about the world after all: money and markets, what is on, traffic and travel, the weather, laws, news, what is open.
_WORLD_AFTER_ALL = re.compile(
    r"(?i)\b(?:stocks?|shares?|crypto\w*|bitcoin|coins?|invest\w*|trad(?:e|es|ing)|markets?|prices?|costs?|rates?|deals?|sales?|bets?|lottery|match(?:es)?|fights?|league|scores?|games?\s+(?:is|are|on)|on\s+(?:tv|telly|television|the\s+radio|netflix|"
    r"disney\+?|hulu|prime|youtube)|channels?|cinemas?|theat(?:re|er)s?|concerts?|festivals?|events?|showing|streaming|netflix|flights?|trains?|bus(?:es)?|traffic|roads?|airports?|strikes?|visas?|borders?|rain\w*|snow\w*|storms?|umbrella|weather|"
    r"temperature|wear|sunscreen|pollen|news|elections?|vot(?:e|ing)|laws?|legal|allowed|tax(?:es)?|deadlines?|recalls?|outages?|open|closed|vaccin\w+|outbreak|virus|moon|eclipse|meteors?|aurora|stars?)\b")
_PLACE_IN_IT = re.compile(r"\b(?:in|at|to|near|around|from|for|of|on)\s+(?:the\s+)?[A-Z][a-z]")


def asks_for_everyday_advice(text: str) -> bool:
    """What to cook, watch or do tonight, how to sleep better, whether it is a good idea to call: the brain's own advice, when nothing of today's world is in it."""
    value = " ".join(str(text or "").split())
    return _EVERYDAY_ADVICE.search(value) is not None and not (_WORLD_AFTER_ALL.search(value) or _PLACE_IN_IT.search(value))


_PERSONAL_ADVICE = re.compile(
    r"(?i)\b(?:what\s+would\s+you\s+do|what\s+(?:should|do|can|shall)\s+i\s+do|should\s+i\b|any\s+advice|what\s+do\s+you\s+(?:think|suggest|"
    r"recommend)|help\s+me\s+(?:decide|figure)|what\s+(?:would|do)\s+you\s+(?:recommend|suggest)|where\s+do\s+i\s+start)")


_WORLD_TIME = re.compile(
    r"(?i)^(?:so\s+|and\s+|ok(?:ay)?\s+|hey\s+)?(?:what(?:'s|\s+is)\s+the\s+(?:current\s+)?(?:local\s+)?time|what\s+time\s+"
    r"is\s+it|(?:the\s+)?(?:(?:current|local|exact)\s+)*time)\s+(?:right\s+now\s+|now\s+)?(?:in|at)\s+"
    r"(?P<place>[^\W\d_][\w .,'’-]{1,40}?)(?:\s+(?:right\s+)?now)?\s*[?.!]*$")
#: Places with no time zone of their own name (countries, and big cities inside another city's zone).
_PLACE_ZONES = {
    "india": "Asia/Kolkata", "delhi": "Asia/Kolkata", "new delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata", "bengaluru": "Asia/Kolkata", "hyderabad": "Asia/Kolkata", "chennai": "Asia/Kolkata",
    "japan": "Asia/Tokyo", "china": "Asia/Shanghai", "beijing": "Asia/Shanghai", "uk": "Europe/London",
    "england": "Europe/London", "britain": "Europe/London", "germany": "Europe/Berlin", "france": "Europe/Paris",
    "spain": "Europe/Madrid", "italy": "Europe/Rome", "uae": "Asia/Dubai", "pakistan": "Asia/Karachi",
    "islamabad": "Asia/Karachi", "lahore": "Asia/Karachi", "san francisco": "America/Los_Angeles",
    "seattle": "America/Los_Angeles", "california": "America/Los_Angeles", "washington": "America/New_York",
    "boston": "America/New_York", "miami": "America/New_York", "dallas": "America/Chicago", "houston": "America/Chicago",
    "texas": "America/Chicago", "saudi arabia": "Asia/Riyadh", "mecca": "Asia/Riyadh", "makkah": "Asia/Riyadh",
    "medina": "Asia/Riyadh", "australia": "Australia/Sydney", "canada": "America/Toronto", "russia": "Europe/Moscow",
    "brazil": "America/Sao_Paulo", "korea": "Asia/Seoul", "south korea": "Asia/Seoul", "egypt": "Africa/Cairo",
    "turkey": "Europe/Istanbul", "kenya": "Africa/Nairobi", "nigeria": "Africa/Lagos", "mexico": "America/Mexico_City",
}


def clock_place(text: str) -> str:
    """The place of "what time is it in <place>"; "" for anything else."""
    match = _WORLD_TIME.match(" ".join(str(text or "").split()))
    return match["place"].strip(" .,?'") if match else ""


def world_time_zone(text: str) -> str | None:
    """The IANA time zone of the place a "what time is it in <place>" question names, or None."""
    from app.calendar_facts import zone_at

    return found[1] if (place := clock_place(text)) and (found := zone_at(place)) else None


def world_clock_answer(text: str, now=None) -> str | None:
    """The time somewhere else, from this computer's clock and the time-zone database, never from a search.

    "What time is it in Tokyo right now?" went to web research and came back as page titles with no time in them
    (red-team audit, 2026-11-22).
    """
    from app.calendar_facts import clock_in

    return clock_in(place, now) if (place := clock_place(text)) else None


def local_clock_answer(now=None) -> str:
    """The time and date from this computer's clock, never from a model.

    Asked "what time is it right now?", HAYAT's brain once answered "It's
    10:42 PM" at 3:40 in the morning: a model has no clock, so it guessed.
    """
    from datetime import datetime

    moment = (now or datetime.now()).astimezone()
    hour = moment.strftime("%I").lstrip("0") or "12"
    zone = moment.tzname() or ""
    return (f"It's {hour}:{moment.strftime('%M %p')} on {moment.strftime('%A')}, "
            f"{moment.day} {moment.strftime('%B %Y')}" + (f" ({zone})." if zone else "."))
