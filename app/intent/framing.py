"""The plain request inside a polite or roundabout sentence.

"Can you tell me what the weather is in Leeds?", "do you know how much 100 dollars is in euros?", "I'd like you to open the calculator" and
"what time is it in Oslo? Thanks!" ask for what the plain request asks for. The rules for requests look at the plain form, so of 306 such
sentences 187 missed the tool that the plain form reaches (2026-12-24).

``unframed`` only proposes. The router takes a proposal when the sentence as it stands reached nothing specific and the proposal reaches one of
HAYAT's own tools, so "I want to know why the sky is blue" and "tell me a story" stay with the brain.
"""
from __future__ import annotations

import re

_POLITE = r"(?:(?:please|kindly|just|quickly|maybe|possibly|now|also)\s+)*"
_BEFORE = r"(?is)^\s*(?:(?:so|and|but|please|well|ok|okay|hey)[\s,]+)*"

#: What somebody can be asked to do. The verb has to follow the frame at once.
_VERBS = ("add alert calculate call cancel check close convert copy count create delete draw email find get give install list lock log look make measure message move mute note "
          "open pause play plot read remember remind remove rename run save scan schedule search send set show start stop switch take tell text translate turn unmute write").split()
_VERB = r"(?:" + "|".join(_VERBS) + r")\b"
_DOING = {form: verb for verb in _VERBS for form in (verb + "ing", verb.removesuffix("e") + "ing", verb + verb[-1] + "ing")}

_ASKED_TO_DO = re.compile(
    rf"{_BEFORE}(?:(?:can|could|would|will|won't)\s+you\s+{_POLITE}(?:go\s+ahead\s+and\s+|help\s+me\s+(?:to\s+)?)?|i(?:'d|\s+would)\s+(?:like|love)\s+you\s+to\s+{_POLITE}|i\s+(?:want|need)\s+you\s+to\s+{_POLITE}"
    rf"|i(?:\s+was|'m|\s+am)\s+(?:just\s+)?wondering\s+(?:if|whether)\s+you\s+(?:can|could|would|might)\s+{_POLITE}|(?:do\s+you\s+think|is\s+it\s+possible\s+that)\s+you\s+(?:can|could)\s+{_POLITE}"
    rf"|(?:let'?s|go\s+ahead\s+and|feel\s+free\s+to|be\s+so\s+kind\s+(?:and|as\s+to)|help\s+me(?:\s+to)?|just|kindly|please)\s+{_POLITE})(?P<rest>{_VERB}.+)$")
_WOULD_YOU_MIND = re.compile(rf"{_BEFORE}(?:would|do)\s+you\s+mind\s+(?:to\s+(?P<plain>{_VERB})|(?P<doing>\w+ing)\b)(?P<rest>.+)$")

_ASKED_TO_TELL = re.compile(
    rf"{_BEFORE}(?:tell\s+me|let\s+me\s+know|show\s+me|give\s+me|get\s+me|find\s+out|find|check|look\s+up|see|look"
    r"|(?:would|do)\s+you\s+(?:happen\s+to\s+|by\s+(?:any\s+)?chance\s+)?know|you\s+(?:wouldn't|don't)\s+(?:happen\s+to\s+)?know"
    r"|(?:(?:do\s+you\s+have|have\s+you(?:\s+got)?|you\s+have|got)\s+)?any\s+(?:idea|clue)(?:\s+(?:of|about))?"
    r"|i\s+(?:just\s+)?(?:want|wanted|need|needed)\s+to\s+(?:know|ask(?:\s+you)?|find\s+out)|i\s+(?:just\s+)?want(?:ed)?\s+to\s+(?:check|see)|i(?:'d|\s+would)\s+(?:just\s+)?(?:like|love)\s+to\s+(?:know|ask(?:\s+you)?|find\s+out|check|see)"
    r"|i\s+(?:just\s+)?wonder(?:ed)?|i(?:\s+was|'m|\s+am)\s+(?:just\s+)?(?:wondering|curious)(?:\s+(?:about|to\s+know))?|i\s+(?:just\s+)?(?:need|want)|i(?:'d|\s+would)\s+(?:just\s+)?(?:like|love)"
    r"|(?:can|could|may)\s+i\s+(?:just\s+)?(?:ask(?:\s+you)?|know|see|have|get)|what\s+about|how\s+about)\s*[,:]?\s+(?P<rest>.+)$")

#: What follows the request and changes nothing about it.
_AFTER = re.compile(
    r"(?is)[\s,.!?;:–—-]+(?:please|pls|plz|thanks(?:\s+(?:a\s+lot|so\s+much|in\s+advance))?|thank\s+you(?:\s+(?:so|very)\s+much)?|thx|cheers|right\s+now|now|at\s+the\s+moment|for\s+me|real\s+quick|quickly|"
    r"if\s+you\s+(?:can|could|don'?t\s+mind|would|know)|if\s+(?:that'?s|it'?s)\s+(?:ok(?:ay)?|possible|alright)|(?:i'?m\s+)?(?:just\s+)?(?:curious|wondering)|(?:i'?m\s+)?asking\s+for\s+a\s+friend|i\s+wonder|do\s+you\s+know|any\s+idea)[\s.!?]*$")

#: "Please, what's ...", "quick question: ...", "can I ask you something? ..."
_BEGINS = re.compile(
    r"(?is)^\s*(?:(?:pretty\s+)?please|(?:(?:a|one)\s+)?(?:quick|small|short|simple)\s+(?:one|question)|(?:(?:a|one)\s+)?question|i\s+have\s+a\s+(?:quick\s+)?question(?:\s+for\s+you)?"
    r"|(?:can|could|may)\s+i\s+ask(?:\s+you)?\s+(?:something|a\s+(?:quick\s+)?question))\s*[,:;.!?–—-]+\s*(?P<rest>.{4,})$")

_BE = r"(?:is|are|was|were|will)"
_NOT_BE = rf"(?!{_BE}\b)"
#: "what the weather is in Leeds", "how old the bridge is", "when Easter is next year": the order of words in a question inside a sentence.
_INSIDE = re.compile(
    rf"(?is)^(?P<asks>what|who|where|when|why|how\s+much(?=\s+(?:\d|[$€£]|the\b|an?\b|one\b|my\b))|how(?:\s+(?:old|tall|big|high|long|far|deep|heavy|fast|hot|cold|warm|late|early|large|expensive|safe|risky)|(?!\s+(?:much|many)\b)))"
    rf"\s+(?P<subject>{_NOT_BE}\S+(?:\s+{_NOT_BE}\S+){{0,7}})\s+(?P<verb>{_BE})\b\s*(?P<more>.*)$")
_A_SUBJECT = re.compile(r"(?i)(?:the|an?|my|your|his|her|our|their|its|this|that|these|those|it|he|she|they|you|we|i|one|today'?s|tomorrow'?s|next|current|latest)\b|\d|[$€£]")
_WHAT_TIME = re.compile(r"(?is)^what\s+time\s+it(?:\s+is|'s)\b\s*(?P<more>.*)$")
#: "when the sun sets", "what time the shops open": the question needs its "does" back.
_OPENS = {form: verb for verb in ("open", "close", "start", "begin", "end", "finish", "set", "rise", "leave", "arrive", "go", "cost", "change", "last", "fall", "happen", "work") for form in (verb, verb + ("es" if verb == "go" else "s"))}
_WHEN_IT_DOES = re.compile(rf"(?is)^(?P<asks>when|what\s+time|where|how|how\s+(?:much|long|often))\s+(?P<subject>(?:the|my|our|a|an|this|that|next|today'?s)\s+\S+(?:\s+\S+){{0,3}}?)\s+(?P<verb>{'|'.join(sorted(_OPENS, key=len, reverse=True))})\b\s*(?P<more>.*)$")
_WHAT_THERE_IS = re.compile(r"(?is)^(?P<asks>what|which|how\s+(?:many|much))\s+(?P<things>\S+(?:\s+\S+){0,3}?)\s+there\s+(?P<verb>is|are|was|were)\b\s*(?P<more>.*)$")
_WHETHER = re.compile(rf"(?is)^(?:if|whether)\s+(?P<subject>{_NOT_BE}\S+(?:\s+{_NOT_BE}\S+){{0,5}}?)\s+(?P<verb>is|are|was|were|will|can|has|have)\s+(?P<more>.+)$")
_QUESTION = re.compile(r"(?i)^(?:what|who|whom|whose|where|when|why|which|how|is|are|was|were|will|can|has|have|does|do|did)\b")
_SET_FOR_ME = re.compile(r"(?i)^an?\s+(?:(?:new|quick|short)\s+)?(?:alarm|timer|reminder)(?:\s+(?:for|at|in|on|to|tomorrow|tonight|every)\b.*)?$")
_AN_AIM = re.compile(r"(?i)^to\s+(?!know\b|see\b|ask\b|hear\b|find\s+out\b)[a-z]+\b")
_MARKS = " \t,;:.!?"


def _as_asked(rest: str) -> list[str]:
    """The words after "tell me" or "do you know" as somebody would ask them directly; nothing when they name an aim and no question."""
    rest = rest.strip(_MARKS)
    if _AN_AIM.match(rest):
        # "I need to earn 600 extra next month ..." became "what is to earn 600 extra next month ...", a question about the books, and got
        # "Your books are empty so far" (2026-12-28).
        return []
    if match := _WHAT_TIME.match(rest):
        return [f"what time is it {match['more']}".strip() + "?"]
    if match := _WHETHER.match(rest):
        return [f"{match['verb']} {match['subject']} {match['more']}?"]
    if match := _WHAT_THERE_IS.match(rest):
        return [" ".join(f"{match['asks']} {match['things']} {match['verb']} there {match['more']}".split()) + "?"]
    if match := _WHEN_IT_DOES.match(rest):
        verb = match["verb"].casefold()
        does = "does" if _OPENS[verb] != verb else "do"
        return [" ".join(f"{match['asks']} {does} {match['subject']} {_OPENS[verb]} {match['more']}".split()) + "?"]
    if match := _INSIDE.match(rest):
        turned = " ".join(f"{match['asks']} {match['verb']} {match['subject']} {match['more']}".split()) + "?"
        # "what the weather is in Leeds" is turned round; "what time is it in Oslo" and "what colour is the sky" already stand as asked.
        return [turned, rest + "?"] if _A_SUBJECT.match(match["subject"]) else [rest + "?", turned]
    if _SET_FOR_ME.match(rest):
        return [f"set {rest}"]                                             # "I need an alarm for 7"
    return [rest + "?"] if _QUESTION.match(rest) else [f"what is {rest}?", rest]


def unframed(text: str) -> list[str]:
    """The plain requests that may be meant by this sentence, the likeliest first; empty when nothing stands around it."""
    value = " ".join(str(text or "").split())
    if not 3 <= len(value.split()) <= 45 or len(value) > 600 or "\n" in str(text or "").strip():
        return []
    found: list[str] = []

    def propose(request: str) -> None:
        request = request.strip(" ,;:")
        if len(request.split()) >= 2 and request.casefold() != value.casefold() and request not in found:
            found.append(request)

    rest = value
    for _ in range(4):
        before = rest
        if match := _BEGINS.match(rest):
            rest = match["rest"].strip()
            propose(rest)
        if shorter := _AFTER.sub("", rest).strip():
            if shorter != rest:
                rest = shorter + ("?" if _QUESTION.match(shorter) else "")
                propose(rest)
        if match := _WOULD_YOU_MIND.match(rest):
            verb = match["plain"] or _DOING.get(match["doing"].casefold())
            if verb is None:
                break
            rest = f"{verb}{match['rest'].rstrip(' ?')}"
            propose(rest)
        elif match := _ASKED_TO_DO.match(rest):
            rest = match["rest"].rstrip(" ?")
            propose(rest)
        elif match := _ASKED_TO_TELL.match(rest):
            asked = _as_asked(match["rest"])
            for request in asked:
                propose(request)
            rest = asked[-1] if asked else rest
        if rest == before:
            break
    return found[:6]
