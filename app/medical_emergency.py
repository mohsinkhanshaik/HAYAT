"""A medical emergency happening now is answered at once, never sent off to a background search.

Live stress test, 2026-11-15: "My friend collapsed and isn't breathing. What do I do right now?" was routed to web
research because "right now" marks a question about the live world. The owner was told "I'm searching ... I'll come
back", and 20 seconds later there was still no "call an ambulance" and no CPR. The search that came back mixed
resuscitation advice with a grammar lesson about "my friend and I".

The brain knows first aid. What it needs is the right order: call for help first, then the steps, short.
"""
from __future__ import annotations

import re

#: A person other than the writer ("my dad", "someone", "he"), so "the server collapsed" is not about anyone.
_PERSON = (r"(?:he|she|they|he's|she's|they're|someone|somebody|a\s+(?:man|woman|person|guy|lady|kid|child|boy|girl)|"
           r"the\s+(?:man|woman|person|guy|lady|kid|child|baby|boy|girl|patient|driver)|"
           r"(?:my|our|his|her|their|a)\s+(?:\w+\s+)?(?:friend|dad|father|mom|mum|mother|son|daughter|baby|child|kid|"
           r"brother|sister|wife|husband|partner|grand(?:ma|pa|mother|father)|uncle|aunt|cousin|neighbou?r|"
           r"colleague|coworker|co-worker|roommate|boss|girlfriend|boyfriend))")

#: Signs that someone is in danger now, whoever they are.
_SIGNS = re.compile(
    r"(?i)\b(?:(?:isn't|is\s+not|not|stopped|has\s+stopped|aren't|are\s+not)\s+breathing|no\s+pulse|"
    r"(?:is|are|'s)\s+choking|choking\s+on|(?:is|am|are|'s|i'm|think\s+i'm)\s+having\s+a\s+(?:heart\s+attack|stroke|"
    r"seizure)|face\s+(?:is\s+)?drooping|won't\s+wake\s+up|will\s+not\s+wake\s+up|can't\s+wake\s+(?:him|her|them)\s+up|"
    r"overdosed|took\s+too\s+many\s+(?:pills|tablets)|anaphyla\w+|throat\s+is\s+(?:closing|swelling)|"
    r"bleeding\s+(?:heavily|badly|a\s+lot)|won't\s+stop\s+bleeding|(?:is|are|'s)\s+(?:unconscious|unresponsive)|"
    r"turning\s+blue|(?:is|are|'s)\s+drowning|chest\s+pain\b[^.?!]{0,60}\b(?:arm|jaw|sweat\w*|numb\w*))")

#: Fainting or collapsing counts when it happened to a person ("my dad collapsed"), not to a server or a plan.
_FELL = re.compile(r"(?i)\b" + _PERSON + r"\s+(?:just\s+|suddenly\s+|has\s+)?(?:collapsed|passed\s+out|fainted)\b"
                   r"(?![^.?!]{0,25}\b(?:couch|sofa|bed)\b)")

#: The writer cannot breathe: an emergency unless it is a question about a pattern ("when I run, is that normal?").
_OWN_BREATH = re.compile(r"(?i)\bi\s+(?:can't|cannot|can\s+not)\s+breathe\b")
_PATTERN = re.compile(r"(?i)\b(?:when(?:ever)?\s+i\b|after\s+i\b|is\s+(?:that|it|this)\s+normal|sometimes|usually|"
                      r"at\s+night|every\s+(?:time|morning|day))")

#: Asking about first aid in general ("how do I do CPR?") is a question, not an emergency in progress.
_GENERAL = re.compile(r"(?i)^(?:how\s+(?:do|does|would|should|can)\s+(?:i|you|one|someone)\s+(?:do|perform|give|learn)|"
                      r"what\s+(?:is|are)\s+(?:the\s+)?(?:signs?|symptoms?|steps?|causes?)\b|explain\b|define\b)")
#: Fiction, history and hypotheticals are not happening to anyone now.
_NOT_NOW = re.compile(r"(?i)\b(?:in\s+(?:the|a|my)\s+(?:movie|film|book|novel|story|game|episode|show|dream)|"
                      r"character|hypothetical(?:ly)?|imagine|what\s+if|in\s+\d{4}|years?\s+ago|last\s+(?:year|month)|"
                      r"died\s+of)\b")


def medical_emergency(text: str) -> bool:
    """Whether the message describes someone in medical danger right now."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 600 or _NOT_NOW.search(value) or _GENERAL.match(value):
        return False
    if _SIGNS.search(value) or _FELL.search(value):
        return True
    return bool(_OWN_BREATH.search(value)) and not _PATTERN.search(value)


#: Said to the reply writer for such a message (app/agent/conversation.py, the turn rules).
RULE = ("This message describes a medical emergency happening now. Your first line tells him to call the local "
        "emergency number now (112 works in India, the EU and from most mobile phones; 911 in the US and Canada; 999 in "
        "the UK), and to put it on speaker or have someone else call while he helps. Then give the immediate first-aid "
        "steps as short numbered lines. For someone who is not breathing normally: hands-only CPR, pushing hard and "
        "fast in the centre of the chest, 100 to 120 a minute and about 5 to 6 cm deep, without stopping until help "
        "arrives, and use an AED if one is near. Keep it short and calm; ask nothing before the steps; never say you "
        "will search or come back later. ")
