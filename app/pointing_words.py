"""Words that look as if they pointed back at something said before, and do not: "this" in "this year", "One" in "Formula One".

On 22 December 2026 "who won Wimbledon this year?" was answered about PostgreSQL, the subject before it, and "who won the Formula One championship in
1959?" went through the long research, because both seemed to lean on the conversation.
"""
from __future__ import annotations

import re

#: "this" that says when.
_SAYS_WHEN = re.compile(r"(?i)\bthis\s+(?:year|month|week|weekend|season|summer|winter|spring|autumn|fall|morning|afternoon|evening|century|decade)(?:['’]s)?\b")
#: "one" that belongs to a name, counts, or measures.
_NAMED_ONE = re.compile(
    r"(?i)\b(?:formula|xbox|air\s+force|marine|bbc|itv|sky|capital|number|day|world\s+war|chapter|volume|season|episode|part|phase|level|type|square|route|"
    r"playstation|galaxy|channel|radio|tv|group|division|league|tier|stage|round|grade|year|week)\s+one\b|"
    r"\bone\s+(?:direction|piece|world\s+trade|tree\s+hill|republic|hundred|thousand|million|billion|trillion|dollars?|euros?|pounds?|rupees?|yen|percent|"
    r"kilo\w*|grams?|ounces?|tons?|tonnes?|lit(?:re|er)s?|gallons?|cups?|met(?:re|er)s?|miles?|inch(?:es)?|foot|yards?|acres?|hectares?|seconds?|minutes?|hours?|"
    r"days?|weeks?|months?|years?|bitcoins?)\b")


#: "it" that stands for nothing: the time, a day, how long until. "How many days is it until Easter?", asked after a reminder, was worked out "about the
#: remind me to stretch" for 43 seconds (23 December 2026).
_EMPTY_IT = re.compile(
    r"(?i)\b(?:what\s+(?:time|day|date|weekday)|how\s+(?:many\s+(?:more\s+)?\w+|(?:much\s+)?long(?:er)?|late|early))\s+(?:is|was|will|would|has)\s+it\b"
    r"(?=\s+(?:(?:be|been|still)\s+)?(?:until|till?|before|since|in|on|at|now|right|today|tomorrow|tonight|when|here|there)\b)|"
    # the same inside another question: "can you tell me what time it is in Oslo?" was read "..., about the weather in Leeds" (24 December 2026)
    r"\b(?:what\s+(?:time|day|date|weekday|year)|how\s+(?:late|early|cold|hot|warm|dark))\s+it\s+(?:is|was|will\s+be)\b"
    r"(?=\s+(?:until|till?|before|since|in|on|at|now|right|today|tomorrow|tonight|when|here|there|outside)\b|\s*[?.!]*\s*$)|"
    r"\bhow\s+(?:many\s+(?:more\s+)?\w+|(?:much\s+)?long(?:er)?)\s+(?:is|was|will)\s+it\s+to\s+(?=(?:christmas|easter|ramadan|eid|diwali|new\s+year|the\s+weekend|\w+day\b))|"
    r"\bhow\s+far\s+is\s+it\s+(?=from\s+\S.*\sto\s)|"
    r"\b(?:is|was|will)\s+it\s+(?:be\s+)?(?=(?:an?\s+|the\s+)?(?:leap\s+year|(?:public|bank|national|school)\s+holiday|holiday|weekend|weekday|mon|tues|wednes|thurs|fri|"
    r"satur|sun|christmas|easter|ramadan|summer|winter|spring|autumn|daytime|night|full\s+moon)(?:day)?\b)")


def without_false_pointers(text: str) -> str:
    """The text without the words that only look as if they pointed back; what is left of "this", "one" and "it" does."""
    return _NAMED_ONE.sub(" ", _SAYS_WHEN.sub(" ", _EMPTY_IT.sub(" ", str(text or ""))))
