"""How much thought a reply needs, read from the message itself: reflex, medium or deep.

The owner's setting is how he wants HAYAT to work by default (Auto, Fast, Medium or Deep). HAYAT still reads every
message, because a setting cannot know what will be said:

* **Reflex** talk -- a feeling, an opinion, a joke, "what about you?", "kya haal hai", a quick follow-up, a one-fact
  lookup -- is answered at conversational speed in every setting. In Deep mode a "haha, what do you think about
  pineapple pizza?" went through self-questioning, a second model's opinion and a minimum length, and took a minute
  (live runs, 2026-11-11/12: 30-170 s per chat turn). People talk back and forth; that rhythm is part of understanding.
* **Deep** work -- a proof, a plan, an analysis, code, a long or many-part question, or "think harder" -- gets more
  thought than the setting gives ordinary messages: in Fast it is lifted to Medium, so a fast setting never means a
  careless proof.
* Everything else follows the setting.

Fast never means less context: the conversation, its topic and the dialogue record are given to every reply.
"""
from __future__ import annotations

import re
from typing import Any

REFLEX, MEDIUM, DEEP = "reflex", "medium", "deep"
SETTINGS = ("auto", "fast", "medium", "deep")
LABELS = {"auto": "Auto", "fast": "Fast", "medium": "Medium", "deep": "Deep"}

#: The depth used for each kind of message under each setting.
TABLE: dict[str, dict[str, str]] = {
    "auto": {REFLEX: "FAST", MEDIUM: "BALANCED", DEEP: "DEEP"},
    "fast": {REFLEX: "FAST", MEDIUM: "FAST", DEEP: "BALANCED"},
    "medium": {REFLEX: "FAST", MEDIUM: "BALANCED", DEEP: "DEEP"},
    # Ordinary questions under Deep get one careful answer. With the thinking second opinion, the skeptical review
    # and the depth repairs they took 63-107 s ("how does a fridge keep things cold?": 96 s, 520 words); answered
    # Balanced, 19-27 s with the same brain (measured 2026-11-12). The owner: "it's taking way too long to reply and
    # long halts make it feel unhuman". Deep work keeps the full path, and "think harder" gives it to any message.
    "deep": {REFLEX: "FAST", MEDIUM: "BALANCED", DEEP: "DEEP+ADVERSARIAL"},
}

_DEEP_WORK = re.compile(
    r"(?i)\b(?:prove|proof|derive|derivation|analy[sz]e|analysis|evaluate|assess|critique|compare\s+.+\s+(?:and|vs|versus|"
    r"with)\b|pros\s+and\s+cons|trade-?offs?|plan\s+(?:for|out|my)|strategy|roadmap|design\s+(?:a|an|the)|architect|"
    r"debug|refactor|optimi[sz]e|write\s+(?:a|an|the|me)\s+(?:\w+\s+){0,3}(?:script|program|function|class|essay|report|"
    r"proposal|business\s+plan|cover\s+letter)|step[- ]by[- ]step|in\s+detail|detailed|thorough(?:ly)?|"
    r"why\s+(?:does|do|did|is|are)\s+.+\s+(?:work|happen|fail|matter)|what\s+would\s+happen\s+if|"
    r"calculate\s+.+\s+(?:and|then)\b|solve\b)")
#: A question whose answer is found by counting, search or exact calculation. Without thinking the brain slips exactly
#: here: in the 2026-12-05 championship its wrong answers were counts, route costs, plan lengths and traced values
#: stated at 95-100 % confidence, and a short one ("How many arrangements of BANANAS ...?") was answered on the plain
#: medium path, which has neither thinking nor the calculation tool. The DEEP path has both.
_COMPUTE = re.compile(
    r"(?i)\b(?:in\s+)?how\s+many\s+(?:different\s+|distinct\s+|possible\s+)?(?:ways|arrangements?|combinations?|"
    r"permutations?|orderings?|paths?|routes?|subsets?|strings?|integers|numbers|outcomes?|steps|moves)\b|"
    r"\bprobability\s+(?:of|that)\b|\bexpected\s+(?:value|number)\b|\bremainder\s+when\b|"
    r"\b(?:smallest|fewest|least|minimum|maximum|largest|shortest|cheapest)\s+(?:possible\s+)?(?:number\s+of\s+)?"
    r"(?:steps|moves|operations|path|route|cost|distance|weighings)\b")
#: Counting words that make a question combinatorial even without a number in it.
_COMBINATORIAL = re.compile(r"(?i)\b(?:arrangements?|permutations?|combinations?|subsets?|orderings?|anagrams?)\b")
_QUANTITY = re.compile(r"\d|(?i:\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|dozen|"
                       r"hundred|thousand|dice|die|coins?|cards?|deck)\b)")


def computational(text: str) -> bool:
    """Whether a message asks for an exact count, probability, optimum or remainder (not, say, tomorrow's rain)."""
    value = str(text or "")
    return bool(_COMPUTE.search(value) and (_QUANTITY.search(value) or _COMBINATORIAL.search(value)))


_REFLEX = re.compile(
    r"(?i)^(?:(?:ok(?:ay)?|haha+|lol|lmao|hmm+|oh|wow|yeah|yes|no|nah|right|cool|nice|great|sure|bro|yaar|acha|accha|"
    r"theek|thik|hmm)[\s,.!?]*)*(?:"
    r"what\s+about\s+you|how\s+about\s+you|and\s+you|you\??$|what\s+do\s+you\s+think|do\s+you\s+(?:like|think|ever|"
    r"remember|know)|tell\s+me\s+(?:a\s+)?(?:joke|something\s+(?:fun|interesting|cool))|i(?:'m|\s+am)\s+(?:so\s+|really\s+|"
    r"kinda\s+|very\s+)?(?:tired|bored|happy|sad|excited|stressed|hungry|sleepy|done|back|here|fine|good|ok(?:ay)?)|"
    r"i\s+(?:feel|felt|think|guess|love|like|hate|miss|wish)\b|that(?:'s|\s+is|\s+was)\s+\w+|"
    r"(?:and\s+)?then\s+what|what\s+happened|really\??|seriously\??|no\s+way|kya\b|kaise\b|kaisa\b|kaisi\b|"
    # Casual picks: "any good songs 2 listen 2?" took 53 s in Deep (live, 2026-11-12).
    r"(?:same\W+)?any\s+good\s+\w+|recommend\s+(?:me\s+)?(?:a|an|some|one)\b|suggest\s+(?:me\s+)?(?:a|an|some|one)\b|"
    r"what\s+(?:should|can|do)\s+i\s+(?:watch|listen\s+to|eat|read|play|cook|order)\b|"
    r"what'?s\s+your\s+fav(?:ou?rite)?\b|wat\b|wht\b|r\s+u\b|"
    r"aap\b|tum\b|mai(?:n)?\b|mera\b|meri\b|haal\b|chal\b|bhai\b|yaar\b|shukriya|dhanyavaad|ennadi|emiti|ela\s+unnav)")
_CONSIDERED = re.compile(
    r"(?i)^(?:(?:so|ok(?:ay)?|and|but|hey|hayat|jarvis)[,\s]+)*(?:explain|describe|teach\s+me|"
    r"(?:give|write)\s+(?:me\s+)?(?:a|an)\s+(?:\w+\s+)?(?:explanation|summary|overview|breakdown|comparison)|"
    r"summari[sz]e|outline|how\s+(?:does|do|did|can|could|"
    r"should|would|to)\b|why\b|what\s+(?:causes|makes|happens\s+when)|"
    r"should\s+(?:i|we)\b|which\s+(?:one\s+)?(?:should|is\s+better)|is\s+it\s+(?:worth|better|wise|safe|a\s+good\s+idea)|"
    r"would\s+you\s+recommend|help\s+me\s+(?:decide|choose|understand))")
_LOOKUP = re.compile(
    r"(?i)^(?:what(?:'s|\s+is|\s+was)\s+(?:the\s+)?(?:capital|currency|language|meaning|opposite|plural|spelling)\b|"
    r"who\s+(?:is|was|wrote|painted|invented|discovered)\b|when\s+(?:is|was|did)\b|where\s+is\b|how\s+do\s+you\s+say\b|"
    r"translate\b|what\s+time\b|what\s+day\b|what's\s+\d|what\s+is\s+\d)")
_CASUAL_PLAN = re.compile(
    r"(?i)^(?:(?:bro|brother|hey|so)[,\s]+)?what(?:'s|\s+is|\s+are)\s+(?:the|our|your)\s+plans?\s+for\s+"
    r"(?:today|tomorrow|tonight|(?:this|the)\s+weekend)[?.!,\s]*"
    r"(?:(?:please\s+)?(?:suggest|recommend)\s+(?:me\s+)?(?:something|some(?:\s+good)?\s+ideas)[.!?\s]*)?$")


def pace(text: str, intent: Any = None) -> str:
    """reflex, medium or deep, from the owner's own words (and the routed kind of request, when given)."""
    value = " ".join(str(text or "").split())
    words = len(value.split())
    kind = str(getattr(getattr(intent, "intent", None), "value", "") or "").upper()
    from app.modes import wants_deliberation

    if wants_deliberation(value):
        return DEEP
    if _CASUAL_PLAN.fullmatch(value):
        return REFLEX
    complexity = str(getattr(getattr(intent, "complexity", None), "value", "") or "").upper()
    if (kind in {"RESEARCH", "CODING"} or complexity in {"COMPLEX", "RESEARCH"} or _DEEP_WORK.search(value)
            or words >= 60 or value.count("?") >= 3):
        return DEEP
    if kind in {"QUESTION", "CONVERSATION", ""} and computational(value):
        return DEEP
    if kind in {"COMPUTER_CONTROL", "CONTROL", "SYSTEM_STATE"} and words <= 20:
        return REFLEX  # "open notepad", "mute", "what's my battery" act; they need no essay
    if _CONSIDERED.search(value):
        return MEDIUM  # an explanation or a decision of his own deserves a considered answer, however short
    # No routed kind means the conversation service is asking, which only ever handles talk and questions.
    if words <= 25 and (_REFLEX.search(value) or (kind in {"CONVERSATION", ""} and words <= 12)):
        return REFLEX
    if words <= 14 and _LOOKUP.search(value):
        return REFLEX
    if words <= 6 and kind in {"QUESTION", "CONVERSATION", ""}:
        return REFLEX  # "capital of france?"
    return MEDIUM


#: The owner wants it said plainly: "in simple words", "like I'm five", "for a beginner", "in one paragraph".
_PLAINLY = re.compile(
    r"(?i)\b(?:in\s+(?:very\s+)?(?:simple|plain|easy|everyday|layman'?s?)\s+(?:words|terms|english|language)|simply|briefly|"
    r"in\s+short|like\s+i(?:'|’)?\s?a?m\s+(?:five|5|ten|10|a\s+(?:child|kid|beginner))|for\s+(?:a\s+|an?\s+complete\s+)?"
    r"(?:child|children|kids?|beginners?|dummies)|in\s+(?:one|a|two|a\s+few)\s+(?:short\s+)?(?:sentences?|paragraphs?|words))\b")
#: Up to here a question carries no conditions worth questioning first.
_SHORT_QUESTION = 12


def one_careful_answer(text: str) -> bool:
    """Whether one answer does, without questioning itself first and a second opinion afterwards.

    "explain in simple words how a heat pump warms a house" got both: three calls, 30 seconds instead of 12, and the
    same answer at the end (2026-12-21). Work that needs the thought (a proof, a plan, an analysis, "think harder") and
    a longer question with conditions in it ("explain why a mutex can still deadlock when every thread locks in the
    same order") keep the examination.
    """
    value = " ".join(str(text or "").split())
    return pace(value) != DEEP and (len(value.split()) <= _SHORT_QUESTION or bool(_PLAINLY.search(value)))


def setting_of(configured: list[str]) -> str:
    """The speed setting a configured mode list stands for."""
    names = {str(item).upper() for item in configured}
    if names == {"AUTO"}:
        return "auto"
    if "DEEP" in names:
        return "deep"
    if "FAST" in names:
        return "fast"
    if "BALANCED" in names:
        return "medium"
    return "auto"


def depth_for(setting: str, kind: str) -> list[str]:
    return TABLE.get(setting, TABLE["auto"])[kind].split("+")


def explain(setting: str, kind: str) -> str:
    """One line for the reply's details: what the setting was and what this message got."""
    used = " + ".join(mode.title() for mode in depth_for(setting, kind)).replace("Balanced", "Medium")
    why = {REFLEX: "a conversational reply", MEDIUM: "an ordinary question", DEEP: "work that needs thought"}[kind]
    return f"Speed {LABELS.get(setting, setting)}: read as {why}, answered {used}."
