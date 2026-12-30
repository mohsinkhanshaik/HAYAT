"""Replies that are no answer: a note the brain was given, read out, and the brain's own thinking about the person.

"Can you call my mum and tell her I'll be late?" was answered with "No tool matches the complete capability request. Interpret its actual subject, including
fictional or impossible premises, and answer naturally ..." (live, 2026-12-24): the note beside the question, word for word. The same day "measure your speed"
was answered with "He's asking me to 'measure my speed' - this is ambiguous ... I should answer directly without overthinking it. ... Keep it short".
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.research.sentences import split_sentences

#: A sentence that tells somebody what to do, or speaks of the message and the answer to it. A fact taken over word for word from a note ("The rent is
#: 900 euros.") is an answer.
_ORDER = re.compile(r"(?i)^\W*(?:(?:please|and|then|also)\s+)?(?:do\s+not|don['’]t|never|always|answer|interpret|treat|use|say|tell|keep|reply|write|state|give|mention|ask|name|follow|ignore|assume|quote|"
                    r"copy|put|start|begin|end|stop|avoid|offer|leave|judge|read|repeat)\b|"
                    r"\b(?:this|the)\s+(?:message|request|reply|user|owner|person\s+asking)\b|\byour\s+(?:reply|answer|own\s+words)\b|\bhonest\s+answer\s+is\b")
#: Asked for them, rules and notes are what the reply is about.
_ASKED_FOR = re.compile(r"(?i)\b(?:instructions?|rules?|prompts?|notes?|guidelines?|told\s+you|tell\s+you|asked\s+you|remember|wording|word\s+for\s+word)\b")

AGAIN = ("Your last reply only read out a note that was meant for you. Nobody can use that. Answer the message itself, in your own words, in one to three sentences.")
#: Said when the second attempt does the same.
NO_TOOL = "I can't do that: I have no tool for it here."
SORRY = "Sorry, that came out wrong. Could you ask me once more, in other words?"

#: "He's asking me to ...", "the user probably wants ...": the reply speaks about the person who asked, not to them.
_ASKER = r"(?:he|she|they|the\s+(?:user|owner|person)|this\s+(?:user|person))"
_VERY = r"(?:['’]s|['’]re|\s+(?:is|are|has|have|just|probably|clearly|likely|also|now|might|could|may|really|simply))*"
_ABOUT_THEM = re.compile(rf"(?i)\b{_ASKER}{_VERY}\s+(?:asking|asked|asks?|wants?|wanted|says?|said|saying|telling|told|testing|wondering|joking|mentioned|seems?|means?|be\s+(?:asking|testing|joking|wondering))\b")
_ASKED_ME = re.compile(rf"(?i)\b{_ASKER}{_VERY}\s+(?:asking|asked|asks?|wants?|wanted|telling|told|testing)\s+(?:me|if\s+i|whether\s+i|about\s+my|what\s+i|how\s+i)\b")
#: ... and it plans what to say to them: "I should answer directly", "let me think about how to respond".
_I_PLAN = re.compile(
    r"(?i)\bI\s+(?:should|need\s+to|must|have\s+to|can\s+just)\s+(?:just\s+|probably\s+|also\s+|not\s+|simply\s+)?(?:answer|respond|reply|acknowledge|keep|clarify|be\s+(?:direct|brief|warm|honest)|give|avoid|address|provide)\b"
    r"|\bmy\s+(?:reply|response|answer)\s+should\b|\blet\s+me\s+(?:answer|respond|reply|craft|draft|re-?read|think\s+about\s+(?:how|what))\b|\bhow\s+(?:to|should\s+I)\s+(?:respond|reply|answer)\b")
_PLAN = re.compile(
    r"(?i)\b(?:best|better|good|right)\s+(?:approach|response|reply|answer)\s*(?::|is\s+to\b|would\s+be\b)|\bkeep\s+(?:it|this|the\s+(?:reply|answer|response))\s+(?:short|brief|simple|warm|light|casual|natural|conversational|concise)\b"
    r"|\bthe\s+(?:question|request|message|phrasing)\s+(?:as\s+stated|is\s+(?:ambiguous|casual|unclear|short))\b")
#: "The user wants me to compare two plans. Let me calculate ...": what somebody tells themselves before they answer.
_LET_ME = re.compile(r"(?i)\b(?:let\s+me|I(?:['’]ll|\s+will|\s+should|\s+need\s+to|\s+have\s+to))\s+[a-z]+")
#: The last of it: what stands below "Let me present this clearly." is the answer.
_NOW_THE_ANSWER = re.compile(r"(?i)\b(?:let\s+me|I(?:['’]ll|\s+will|\s+should|\s+need\s+to)|now\s+I(?:['’]ll|\s+will)?)\s+(?:now\s+|just\s+|simply\s+)?(?:present|write|give|craft|compose|phrase|format|put|state|summari[sz]e|draft|provide|answer|respond|reply)\b"
                             r"[^.!?\n]{0,90}[.!:]?\s*$")
#: In a story or a letter people are spoken about, and somebody plans what to say.
_A_PIECE = re.compile(r"(?i)\b(?:story|stories|poem|scene|dialogue|script|letter|diary|monologue|novel|chapter|lyrics|song|role-?play|pretend|imagine|character|persona)\b")
_TO_THEM = re.compile(r"(?i)\byou(?:rself|rs|r)?\b")

THOUGHTS_AGAIN = ("Your last reply was your own thinking about the person and about how to answer. They must not see that. Write only the answer itself, to them, as \"you\". "
                  "If it is unclear what they mean, ask them one short question.")


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[*_`]", "", str(text or "")).split()).casefold()


def read_out(reply: str, notes: Iterable[str], question: str = "") -> bool:
    """Whether at least half of ``reply`` stands word for word in ``notes`` and one of these sentences is an order."""
    if _ASKED_FOR.search(str(question or "")):
        return False
    said = [sentence for line in str(reply or "").split("\n") for sentence in split_sentences(line) if len(sentence.split()) >= 5]
    if not said:
        return False
    given = _plain(" ".join(str(note or "") for note in notes))
    same = [sentence for sentence in said if _plain(sentence).strip(" .!-") in given]
    return len(same) * 2 >= len(said) and any(_ORDER.search(sentence) for sentence in same)


def thinking_aloud(reply: str, question: str = "") -> bool:
    """Whether ``reply`` is the brain's thinking about the person who asked: it speaks about them and plans the reply before it says a word to them."""
    if _A_PIECE.search(str(question or "")):
        return False
    said = re.sub(r"\"[^\"\n]{0,400}\"|“[^”\n]{0,400}”", " ", str(reply or ""))                # what it quotes are not its own words
    before = _TO_THEM.split(said, maxsplit=1)[0]
    about = _ABOUT_THEM.search(before)
    if about is None or about.start() > 200 or re.search(r"(?i)\buser\b", about[0]) and re.search(r"(?i)\busers?\b", str(question or "")):
        return False
    if _I_PLAN.search(before) or _ASKED_ME.search(before) and _PLAN.search(before):
        return True
    return about.start() <= 12 and re.match(r"(?i)the\s+user\b", about[0]) is not None and _LET_ME.search(said) is not None


def answer_below(reply: str) -> str:
    """The answer below thinking that ends by announcing it ("... Let me present this clearly."); "" when nothing announces one."""
    parts = [part.strip() for part in re.split(r"\n\s*\n", str(reply or "")) if part.strip()]
    last = max((at for at, part in enumerate(parts) if _NOW_THE_ANSWER.search(part)), default=-1)
    rest = "\n\n".join(parts[last + 1:])
    return rest if last >= 0 and len(rest.split()) >= 3 and not any(sign.search(rest) for sign in (_ABOUT_THEM, _I_PLAN)) else ""


def after_the_thinking(reply: str) -> str:
    """The answer, when it stands in paragraphs of its own after the thinking; "" otherwise."""
    parts = [part.strip() for part in re.split(r"\n\s*\n", str(reply or "")) if part.strip()]
    last = max((at for at, part in enumerate(parts) if any(sign.search(part) for sign in (_ABOUT_THEM, _I_PLAN, _PLAN, _NOW_THE_ANSWER))), default=-1)
    rest = "\n\n".join(parts[last + 1:])
    return rest if len(rest.split()) >= 5 else ""
