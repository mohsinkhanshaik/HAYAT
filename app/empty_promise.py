"""A reply that ends by promising work that nobody will do ("Let me pull out the monthly totals. Give me one moment.").

Nothing runs once a reply is said: a tool, a search or a calculation comes before it or not at all. Such an ending leaves the
owner waiting for an answer that never comes. The brain is asked once more, and told so; when it promises again, the promise
goes and what is left is said plainly (AssistantService → ConversationService.reply).

Found on 23 December 2026: "what did I spend per month on average in 2026?" got "I need to actually run a query on that
spreadsheet to get you the real numbers. Give me one moment."
"""
from __future__ import annotations

import re

#: Said to the brain with its own reply above.
AGAIN = ("Your reply ends with a promise to check, look, open or work something out, but nothing runs after a reply: there is no moment to wait for. "
         "Answer now, from what stands above and from what you know. Where that isn't enough, say in one sentence what is missing and what the user can say to get it, "
         "for example “search the web for …” or the name of the file. Promise nothing.")
#: When nothing but the promise was said, twice.
NOTHING_DONE = "I haven't looked at that yet, and I can't do it from this reply alone. Tell me where to look: “search the web for …”, or the name of the file it is in."

_MOMENT = re.compile(
    r"(?i)\b(?:(?:give|allow)\s+me\s+(?:just\s+)?(?:a|one)\s+(?:quick\s+|short\s+)?(?:moment|second|sec|minute)|bear\s+with\s+me|(?:hold|hang)\s+on\b(?!\s+to)|stand\s+by\b(?!\s+(?:you|your|my|me|him|her|them|it|what))|"
    r"i(?:'ll|\s+will)\s+(?:be\s+right\s+back|get\s+(?:right\s+)?back\s+to\s+you|report\s+back))"
    r"|^\W*(?:just\s+)?(?:one|a)\s+(?:moment|second|sec|minute)\b[\s,]*(?:please|while\b.*)?\W*$")
_WORK = (r"(?:check|look(?!\s+(?:forward|after|like|out))|pull|run|open|read|search|find\s+(?:out|that|this|it|the)|fetch|get\s+(?:that|this|those|these|the|your)|grab|query|verify|scan|dig|retrieve|load|access|review|analy[sz]e|"
         r"calculate|compute|count|go\s+(?:check|look|through|and\s+(?:check|look))|work\s+(?:it|that|this|those|them)\s+out|do\s+(?:that|this|it)|take\s+(?:a|another)\s+(?:quick\s+|closer\s+)?look)\b")
_LET = re.compile(rf"(?i)^\W*(?:(?:okay|ok|sure(?:\s+thing)?|right|alright|great|good|got\s+it|of\s+course|absolutely|certainly|first|now|so|then)\W+)*(?:let\s+me|i(?:'ll|\s+will|'m\s+going\s+to|\s+am\s+going\s+to|\s+(?:just\s+)?need\s+to)|allow\s+me\s+to)\s+"
                  rf"(?:(?:just|quickly|now|go\s+ahead\s+and|first|also|actually|then)\s+)*{_WORK}")
#: Work that waits for the owner is no empty promise ("I'll check it once you've pasted it"), and neither is one that brings its result along ("Let me calculate: 5 × 3 = 15.").
_AFTER_THE_OWNER = re.compile(r"(?i)\b(?:once|when|whenever|if|after|as\s+soon\s+as|until)\s+(?:you|the\s+file|it)\b|\byou(?:'ve|\s+have)?\s+(?:paste|send|share|attach|give|tell|upload|say|want)\w*\b|=|:\s*\S+\s+\S")
#: Words put into someone else's mouth are the draft, not a promise of HAYAT's.
_SOMEONE_ELSES_WORDS = re.compile(
    r"(?i)\b(?:write|draft|compose|word|phrase|rewrite|rephrase|translate|role-?\s?play|pretend|act\s+as|imagine|continue\s+the|finish\s+the)\b|\b(?:story|poem|song|lyrics|dialogue|dialog|script|scene|joke|e-?mail|message|reply\s+to|caption|quote)\b")


#: Said to the brain when its reply only offers what was asked for.
DO_IT = ("You were asked to do this, and your reply only offers to. Do it now, completely, in this reply, from what stands above and from what you know. "
         "Ask nothing and offer nothing back.")
_OFFERS = re.compile(r"(?i)\b(?:want\s+me\s+to|(?:shall|should|can|may)\s+i|would\s+you\s+like\s+(?:me\s+to|an?\b|the\b|that|this)|do\s+you\s+want\s+(?:me\s+to|an?\b|that|this)|say\s+(?:yes|the\s+word))\b")
_COULD = re.compile(r"(?i)\bi(?:\s+can|\s+could|'d|\s+would|'ll|\s+will)\b")
#: What words can do at once. "Send it" or "install it" may well need a question first.
_WORDS_DO_IT = re.compile(r"(?i)\b(?:prepare|write|plan|draft|design|compare|explain|summari[sz]e|list|teach|calculate|work\s+out|translate|advise|suggest|recommend|"
                          r"help\s+me|tell\s+me|give\s+me|show\s+me\s+how|make\s+(?:me\s+)?(?:an?\s+)?(?:\w+\s+){0,2}(?:list|plan|schedule|table|menu|summary))\b")


def only_offered(text: str, request: str) -> bool:
    """Whether a reply hands the request back as an offer: "prepare me for the interview" got "I can build you a full interview pack ... Want me to
    build that pack now?" (2026-12-28). A long reply that ends with a further offer has done its work."""
    said = _sentences(text)
    if len(said) < 2 or len(str(text).split()) > 110 or not _WORDS_DO_IT.search(str(request or "")):
        return False
    return said[-1].endswith("?") and bool(_OFFERS.search(said[-1])) and any(_COULD.search(sentence) for sentence in said[:-1])


#: Said to the brain when its reply to a piece of work is a thought on the way.
GO_ON = ("That was a thought on the way, not an answer, and nobody sees anything else. Go on now: if something in the program looked wrong, correct it and run it. "
         "Then write the whole reply, with the result first and without a word about the way there.")
_ON_THE_WAY = re.compile(
    r"(?i)^\W*(?:(?:okay|ok|so|now|first|wait|hmm|actually|but|then)\W+)*(?:let\s+me|let's|i(?:'ll|\s+will|\s+(?:just\s+)?need\s+to|\s+should|\s+have\s+to))\s+(?:(?:just|now|quickly|first|manually|also|go\s+ahead\s+and)\s+)*"
    r"(?:trace|re-?trace|check|verify|look|re-?check|recalculate|re-?calculate|re-?run|re-?do|run|fix|correct|debug|try|go\s+(?:through|back|over)|walk|work|compute|calculate|count|see|think|investigate|step|figure)\b")


def on_the_way(text: str) -> bool:
    """Whether a reply stops in the middle of its own work: "The late hours are 0 for all shifts, which seems wrong. Let me trace through the first shift manually: 15:00 to 23:00 should have 1 hour of late time."
    stood there as the answer to how much somebody is paid for the week (on the screen, 30 December 2026)."""
    said = _sentences(text)
    return bool(said) and not said[-1].endswith("?") and len(str(text).split()) < 160 and _ON_THE_WAY.search(said[-1]) is not None


def _sentences(text: str) -> list[str]:
    """The sentences outside code blocks, quotes and lists, in their order."""
    plain = re.sub(r"```.*?(?:```|$)", "\n¤\n", str(text or "").replace("’", "'"), flags=re.S)
    return [part.strip() for part in re.split(r"(?<=[.!?…])[\"”']?\s+|\n+", plain) if part.strip()]


def _promises(sentence: str) -> bool:
    bare = re.sub(r"“[^”]*”|\"[^\"]*\"", " ", sentence).strip(" *_>")
    return bool(bare) and not bare.endswith("?") and not _AFTER_THE_OWNER.search(bare) and bool(_MOMENT.search(bare) or _LET.search(bare))


def promised(text: str, request: str = "") -> str:
    """The promise a reply ends with, or "". Only its last two sentences count: "Let me check the units first." may be followed by the check."""
    if _SOMEONE_ELSES_WORDS.search(str(request or "")):
        return ""
    ending = _sentences(text)[-2:]
    if not ending or not _promises(ending[-1]):
        # "Give me a moment. I'll be quick!"
        return ending[0] if len(ending) == 2 and len(ending[1].split()) <= 5 and not re.search(r"\d", ending[1]) and _MOMENT.search(ending[0]) and _promises(ending[0]) else ""
    return " ".join(sentence for sentence in ending if _promises(sentence))


def without(text: str) -> str:
    """The reply without the promises at its end, "" when nothing worth saying is left."""
    said = str(text or "").rstrip()
    while (ending := _sentences(said)) and (_promises(ending[-1]) or len(ending) > 1 and len(ending[-1].split()) <= 5 and _MOMENT.search(ending[-2]) and _promises(ending[-2])):
        last = ending[-1]
        at = said.replace("’", "'").rfind(last)
        if at < 0:
            break
        said = said[:at].rstrip(" \t\n*_>-")
    return said if len(re.findall(r"[^\W_]+", said)) >= 6 else ""
