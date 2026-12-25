"""What is asked about the screen ("what does the error on my screen say?"), as the question for its picture (app/tools/vision.py).

Only "what's on my screen", "look at my screen" and "describe my screen" reached the picture, and none of them took a question
along; "can you see my screen?" switched the camera on (found 22 December 2026).
"""
from __future__ import annotations

import re

_SCREEN = r"(?:(?:my|the|this)\s+(?:computer\s+|pc\s+|laptop\s+|whole\s+|current\s+)?(?:screen|display|monitor))"
_ON_IT = re.compile(rf"(?i)\b(?:on|at|in|from|off)\s+{_SCREEN}\b|\bon[\s-]screen\b")
_POLITE = r"^\W*(?:(?:hey|hi|ok|okay|so|now|and|please|hayat|(?:can|could|would|will)\s+you|i\s+want\s+you\s+to|i\s+need\s+you\s+to)\b[\s,]*)*"
#: How it is to look, before what is asked: "look at my screen and tell me ...", "take a screenshot and tell me ...".
_LEAD = re.compile(rf"(?i){_POLITE}(?:(?:look|have\s+a\s+look|take\s+a\s+look|check|see|view|watch|glance)\s+(?:at\s+)?{_SCREEN}|take\s+a\s+screen\s?shot(?:\s+of\s+{_SCREEN})?|(?:do\s+you|can\s+you)\s+see\s+{_SCREEN}|describe\s+{_SCREEN})"
                   r"(?:\s+(?:again|now|right\s+now|please|for\s+me|for\s+a\s+(?:second|moment)))*\s*(?P<rest>.*)$")
#: The screen of something else, the screen as a thing, or what stood there before: nothing a picture taken now shows.
_ELSEWHERE = re.compile(r"(?i)\b(?:phone|tv|television|car|tablet|i?pad|watch|kindle|camera|cinema|movie|big|lock|home|splash|start|touch|green|silver|second|other|external)(?:['’]s)?\s+screen\b|\bscreen\s+(?:of|in|on)\s+(?:my|the|a|an|his|her|our|your)\b|"
                        r"\b(?:earlier|yesterday|ago|last\s+(?:time|night|week|month)|this\s+morning)\b|\bwhat\s+was\s+on\b|\bscreen\s?(?:time|saver|protector|resolution|size|brightness|recording|reader|sharing|mirroring|cleaner)\b")
_NOT_LOOKING = re.compile(r"(?i)^\W*(?:why|how\s+(?:do|can|could|would|should|did|to)\b(?!\s+(?:you\s+see|it\s+look|this\s+look))|when|should|could\s+i|can\s+i|may\s+i|what\s+(?:happens|should|do\s+you\s+(?:think|recommend))|"
                          r"(?:do|does)\s+(?:i|people|we|you\s+(?:know|think|remember))|is\s+it\s+(?:bad|safe|ok|okay|good|normal|possible|legal))\b")
_ASKS = re.compile(r"(?i)^\W*(?:what|which|who|whose|where|how|is|are|does|do|can\s+you|count|read|describe|tell|find|check|look|see|show\s+me|say|explain|identify|translate|compare|summari[sz]e|help\s+me|copy\s+(?:the|all)|extract|transcribe|analy[sz]e|spot|locate|point|fix|solve|answer)\b")
_AFTER = r"(?:\s*(?:right\s+now|now|at\s+the\s+moment|currently|today|please|for\s+me|just\s+now))*\s*[.?!]*$"


def asked_of_screen(text: str) -> str | None:
    """The question for the picture of the screen ("" to describe it), or None when nothing is asked about what it shows."""
    from app.perception.looking import way

    asked = " ".join(str(text or "").split())
    if _ELSEWHERE.search(asked) or len(asked) > 600 or re.search(r"(?i)\b(?:don['’]?t|do\s+not|never|stop)\b[^.!?]{0,30}\b(?:look|read|watch|capture|screen)", asked):
        return None
    if led := _LEAD.match(asked):
        rest = re.sub(r"(?i)^[\s,.;:?!-]*(?:(?:and|then|to|but)\b[\s,]*)*", "", led["rest"]).strip()
        if not rest or re.fullmatch(r"(?i)(?:tell\s+me\s+|say\s+|describe\s+)?(?:what\s+(?:do\s+|can\s+)?you\s+(?:can\s+)?see|what(?:['’]s|\s+is)\s+(?:there|on\s+it|shown|happening|open)|it)" + _AFTER, rest):
            return "" if rest or not re.match(rf"(?i){_POLITE}take\s+a\s+screen", asked) else None      # a screenshot alone is another tool's
        question = rest
    elif _ON_IT.search(asked):
        question = re.sub(rf"(?i){_POLITE}", "", asked)
    else:
        return None
    if not _ASKS.match(question) or _NOT_LOOKING.match(question):
        return None
    plain = re.sub(r"(?i)" + _AFTER, "", question)
    return "" if way(plain)[0] == "describe" or re.fullmatch(rf"(?i)(?:tell\s+me\s+|show\s+me\s+|read\s+(?:me\s+)?|see\s+|check\s+)?what(?:['’]s|\s+is|\s+do\s+(?:you|i)\s+(?:see|have))(?:\s+(?:open|visible|shown|written))?\s+(?:on|at)\s+{_SCREEN}", plain) else question
